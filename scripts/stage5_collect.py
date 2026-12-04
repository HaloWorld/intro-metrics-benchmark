"""Collect two manuscript-only calls per registered paper. Run one collector at a time."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from getpass import getpass
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import fullpaper as fp, fullpaper_protocol as spec, fulltext, sources

CACHE = sources.LOCAL / "stage5-llm-cache.jsonl"


def encoded(req):
    return json.dumps(req, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def call_api(key, body):
    conn = HTTPSConnection("api.openai.com", timeout=240)
    try:
        conn.request(
            "POST",
            "/v1/responses",
            body,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"HTTP_{response.status}")
        reply = json.load(response)
        if reply.get("model") != spec.MODEL or reply.get("status") != "completed":
            raise RuntimeError("API_RESPONSE_INCOMPLETE")
        output = "".join(
            b["text"]
            for m in reply["output"]
            if m["type"] == "message"
            for b in m["content"]
            if b["type"] == "output_text"
        )
        return json.loads(output), {
            k: int(reply["usage"][k]) for k in ("input_tokens", "output_tokens")
        }
    except (OSError, HTTPException):
        raise RuntimeError("API_TRANSPORT_ERROR") from None
    except (ValueError, TypeError, KeyError):
        raise RuntimeError("API_RESPONSE_INVALID") from None
    finally:
        conn.close()


class Cache:
    def __init__(self, path=CACHE, limit=spec.MAX_CALLS):
        self.path = path
        self.limit = limit
        entries = sources.rows(path) if path.exists() else []
        self.rows = {(r["cohort"], r["doc_id"], r["arm"]): r for r in entries}
        if len(self.rows) != len(entries):
            raise ValueError("DUPLICATE_CACHE_KEY")
        self.attempts = sum(r["attempts"] for r in entries)

    def save(self):
        tmp = self.path.with_suffix(".partial")
        with tmp.open("w") as f:
            for r in self.rows.values():
                f.write(
                    json.dumps(r, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
                )
        tmp.replace(self.path)

    def batch(self, cohort, arm, requests, key=None, remote=call_api):
        answers, missing = {}, []
        for doc_id, req in requests.items():
            body = encoded(req)
            digest = hashlib.sha256(body).hexdigest()
            entry = self.rows.get((cohort, doc_id, arm))
            if entry and entry["input_sha256"] != digest:
                # The two failed first-format verification calls consumed budget.
                if not (
                    arm == "verify"
                    and "result" not in entry
                    and entry.get("format_version", 1) == 1
                    and next(iter(req["text"]["format"]["schema"]["properties"].values())).get(
                        "anyOf"
                    )
                ):
                    raise ValueError("STALE_CACHE_INPUT")
            if entry and "result" in entry:
                fp.validate(arm, req, entry["result"])
                answers[doc_id] = entry["result"]
            else:
                if fp.has_metadata(json.loads(req["input"])):
                    raise ValueError("MANUSCRIPT_METADATA")
                missing.append((doc_id, body, digest))
        if not missing:
            return answers
        if not key:
            raise RuntimeError("CREDENTIAL_REQUIRED")
        if self.attempts + len(missing) > self.limit:
            raise RuntimeError("CALL_BUDGET_REACHED")
        # Record attempts before dispatch, including a response lost to interruption.
        for doc_id, _, digest in missing:
            entry = self.rows.setdefault(
                (cohort, doc_id, arm),
                dict(cohort=cohort, doc_id=doc_id, arm=arm, input_sha256=digest, attempts=0),
            )
            if entry["input_sha256"] != digest:
                entry["prior_format_input_sha256"] = entry["input_sha256"]
                entry["input_sha256"] = digest
            entry["format_version"] = 2 if arm == "verify" else 1
            entry["metadata_scrubbed"] = True
            if arm == "intro":
                entry["caption_scope"] = "intro"
            entry["attempts"] += 1
        self.attempts += len(missing)
        self.save()
        errors = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(remote, key, body): doc_id for doc_id, body, _ in missing}
            for future in as_completed(futures):
                doc_id = futures[future]
                entry = self.rows[cohort, doc_id, arm]
                try:
                    result, usage = future.result()
                    entry.update(result=result, usage=usage)
                    self.save()  # Preserve the actual reply even if semantic validation fails.
                    fp.validate(arm, requests[doc_id], result)
                except (ValueError, RuntimeError) as exc:
                    entry["error_code"] = str(exc)
                    self.save()
                    errors.append(exc)
                    continue
                answers[doc_id] = result
        if errors:
            raise errors[0]
        return answers


def pilot_ids():
    src = fulltext.roster("historical400")
    return [min(k for k, v in src.items() if v.kind == kind) for kind in ("md", "pdf")]


def located_verdicts(result, packet):
    located = {}
    for sid, v in fp.verdicts(result).items():
        cid = v["body_evidence_ref"]
        ref = None
        if cid != spec.NO_EVIDENCE:
            section, location, excerpt_text = packet["body"][cid]
            ref = dict(chunk_id=cid, section=section, page_or_lines=location, excerpt=excerpt_text)
        located[sid] = {**v, "body_evidence_ref": ref}
    return located


def collect(cohort, keys, rows, cache, key=None, progress=False):
    permitted = set(fulltext.roster(cohort))
    if cohort == "dev":
        permitted = set(spec.draw_dev(permitted - fp.SEEN))
    if len(keys) != len(set(keys)) or not set(keys) <= permitted:
        raise ValueError("unregistered scoring scope")
    predictions = {}
    for pos in range(0, len(keys), 4):
        group = keys[pos : pos + 4]
        src, archive_metadata = {}, {k: [] for k in group}
        for k in group:
            # Replay completed requests byte for byte across the caption-placement correction.
            entry = cache.rows.get((cohort, k, "intro"))
            page_only = entry is not None and entry.get("caption_scope") is None
            intro, query = fp.manuscript(cohort, rows[k], page_only_captions=page_only)
            if entry and "result" in entry and not entry.get("metadata_scrubbed"):
                if fp.has_metadata(intro):
                    archive_metadata[k].append("intro")
            else:
                intro = fp.safe_intro(intro)
            src[k] = intro, query
        intros = cache.batch(
            cohort, "intro", {k: fp.request("intro", src[k][0]) for k in group}, key
        )
        packets, verify_requests = {}, {}
        for k in group:
            cached = cache.rows.get((cohort, k, "verify"), {})
            intro, query = src[k]
            chunks = fulltext.read_body(cohort, k)
            archive = "result" in cached and not cached.get("metadata_scrubbed")
            if not archive:
                intro, chunks = fp.safe_intro(intro), fulltext.safe_chunks(chunks)
            packets[k] = fp.verify_packet(rows[k], intro, query, intros[k]["ranking"], chunks)
            if archive and fp.has_metadata(packets[k]):
                archive_metadata[k].append("verify")
            original_format = "result" in cached and cached.get("format_version", 1) == 1
            verify_requests[k] = fp.request("verify", packets[k], original_format=original_format)
        verified = cache.batch(cohort, "verify", verify_requests, key)
        for k in group:
            # Preserve the highest actual score for a repeated ID. Every other sentence stays at zero.
            unique = {}
            for item in sorted(intros[k]["ranking"], key=lambda r: -r["risk_score"]):
                unique.setdefault(item["sid"], item)
            ranking = list(unique.values())
            predictions[k] = dict(
                ranking=ranking,
                verified=located_verdicts(verified[k], packets[k]),
                archived_metadata_inputs=archive_metadata[k],
            )
        if progress:
            print(
                f"{cohort}: {pos + len(group)}/{len(keys)} papers validated; {cache.attempts} calls reserved",
                flush=True,
            )
    return predictions


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["pilot", "historical", "dev", "all"])
    p.add_argument(
        "--max-calls",
        type=int,
        choices=(324, 326),
        default=spec.MAX_CALLS,
        help="use 326 only for the authorized recovery of two discarded responses",
    )
    args = p.parse_args()
    cache = Cache(limit=args.max_calls)
    key = os.getenv("OPENAI_API_KEY")
    if not key and sys.stdin.isatty():
        key = getpass("OpenAI project API key (hidden): ").strip()
    if args.phase != "dev":
        rows = fp.ir_rows("historical400")
        pilot = pilot_ids()
        collect("historical400", pilot, rows, cache, key, True)
        print("Two manuscripts passed both fixed schemas.", flush=True)
        if args.phase == "pilot":
            return
        collect("historical400", sorted(set(rows) - set(pilot)), rows, cache, key, True)
    if args.phase in ("dev", "all"):
        from scripts import backtest_fullpaper as evaluation

        # Select the full-paper variant on history before touching dev predictions.
        evaluation.historical()
        dev = fp.ir_rows("dev")
        collect("dev", spec.draw_dev(dev), dev, cache, key, True)
        evaluation.blind()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
