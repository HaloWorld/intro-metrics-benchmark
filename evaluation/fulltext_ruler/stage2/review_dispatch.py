"""Strictly budgeted, restart-safe delivery of the 314 ordered multimodal requests."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from decimal import Decimal as D
import fcntl
import json
import time
from urllib.error import URLError
from urllib.parse import urlencode
import uuid
from .common import digest, digest_bytes, read, wire
from .batch import http, actual
from .review_files import (
    output,
    save,
    save_bytes,
    load_wire,
    MAX_BYTES,
    roster,
    OLD,
    bound_file,
    original_text,
)
from .review_protocol import ARMS, CAPS, assess, parse_output

LIMIT = D("32.0")


def upper(n, cap):
    if type(n) is not int or not 0 < n <= 272000 or cap not in CAPS.values():
        raise ValueError("missing count or long-context rate outside authorized tariff")
    return (D(n) * D("1.25") + D(cap) * 5) / 1000000


def guard(charges):
    vals = list(charges)
    if len(vals) != 314 or any(v <= 0 for v in vals) or sum(vals) >= LIMIT:
        raise ValueError("314-count / strict $32 budget fuse")
    return sum(vals)


@contextmanager
def lock():
    with output("dispatch.lock").open("a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def bindings():
    roster()
    dry = read(output("dry-run.json"))
    tests = read(output("tests.json"))
    if not tests.get("passed") or tests["log_sha256"] != digest(output("tests.log")):
        raise ValueError("passing Stage 2 suite required")
    if dry["manifest_sha256"] != digest(output("request-manifest.json")) or dry[
        "claims_sha256"
    ] != digest(output("claims-bindings.json")):
        raise ValueError("changed frozen experiment plan")
    manifest = read(output("request-manifest.json"))
    flat = [cid for g in dry["groups"].values() for cid in g]
    if (
        len(flat) != 314
        or len(set(flat)) != 314
        or set(flat) != set(manifest)
        or len(dry["groups"]["canary"]) != 10
    ):
        raise ValueError("overlapping or incomplete batches")
    return dry, manifest


def count_record(pair, network):
    cid, m = pair
    f = output("counts/" + m["sha256"] + ".json")
    if not f.exists():
        if not network:
            raise ValueError("incomplete server counts")
        body = json.loads(load_wire(m))["body"]
        payload = {k: body[k] for k in ("model", "input", "reasoning", "text")}
        for attempt in range(6):
            try:
                reply = http("POST", "responses/input_tokens", wire(payload).encode())
                break
            except (RuntimeError, URLError, TimeoutError, OSError) as exc:
                if (
                    attempt == 5
                    or isinstance(exc, RuntimeError)
                    and not any(x in str(exc) for x in ("408", "429", "500", "502", "503", "504"))
                ):
                    raise
                time.sleep(2**attempt)
        if (
            reply.get("object") != "response.input_tokens"
            or type(reply.get("input_tokens")) != int
            or reply["input_tokens"] <= 0
        ):
            raise ValueError("invalid official input count")
        save(
            f,
            {
                "custom_id": cid,
                "request_sha256": m["sha256"],
                "endpoint": "responses/input_tokens",
                "response": reply,
            },
        )
    r = read(f)
    if (
        r["custom_id"] != cid
        or r["request_sha256"] != m["sha256"]
        or r["response"]["object"] != "response.input_tokens"
    ):
        raise ValueError("input count binding")
    n = r["response"]["input_tokens"]
    return cid, {
        "input_tokens": n,
        "max_output_tokens": m["output_cap"],
        "sha256": m["sha256"],
        "reserved": str(upper(n, m["output_cap"])),
    }


def budget(network=False):
    dry, manifest = bindings()
    with ThreadPoolExecutor(5) as pool:
        counts = dict(pool.map(lambda p: count_record(p, network), manifest.items()))
    total = guard(D(x["reserved"]) for x in counts.values())
    report = {
        "input_tokens": sum(x["input_tokens"] for x in counts.values()),
        "full_output_tokens": sum(x["max_output_tokens"] for x in counts.values()),
        "total_ceiling": str(total),
        "limit": str(LIMIT),
        "requests": len(counts),
        "manifest_sha256": dry["manifest_sha256"],
        "counts": counts,
    }
    p = output("preflight.json")
    if p.exists() and read(p) != report:
        raise ValueError("preflight changed")
    if network:
        save(p, report)
    elif not p.is_file():
        raise ValueError("all requests must pass preflight before upload")
    return report


def fetch_get(path, raw=False):
    for i in range(5):
        try:
            return http("GET", path, raw=raw)
        except (URLError, TimeoutError, OSError, RuntimeError) as ex:
            if (
                i == 4
                or isinstance(ex, RuntimeError)
                and not any(x in str(ex) for x in ("408", "429", "500", "502", "503", "504"))
            ):
                raise
            time.sleep(2**i)


def recover(fp):
    cursor = None
    while True:
        args = {"limit": 100}
        if cursor:
            args["after"] = cursor
        page = fetch_get("batches?" + urlencode(args))
        matches = [j for j in page["data"] if (j.get("metadata") or {}).get("stage2b_digest") == fp]
        if len(matches) > 1:
            raise ValueError("duplicate Stage 2B job")
        if matches:
            return matches[0]["id"]
        if not page["has_more"]:
            return None
        cursor = page["data"][-1]["id"]


def create_job(name, ids, manifest):
    path = output("jobs/" + name + "/state.json")
    binary = b"".join(load_wire(manifest[c]) for c in ids)
    if len(binary) > MAX_BYTES:
        raise ValueError("chunk over 140 MB")
    fp = digest_bytes(binary)
    state = (
        read(path) if path.exists() else {"group": name, "sha256": fp, "ids": ids, "bytes": len(binary)}
    )
    if state["sha256"] != fp or state["ids"] != ids:
        raise ValueError("changed job payload")
    if state.get("id"):
        return state
    if state.get("creating"):
        state["id"] = recover(fp)
        if not state["id"]:
            raise RuntimeError("prior Batch create intent not yet reconciled")
    else:
        if not state.get("file_id"):
            boundary = uuid.uuid4().hex
            header = (
                f'--{boundary}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nbatch\r\n--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fulltext2b-{name}.jsonl"\r\nContent-Type: application/jsonl\r\n\r\n'
            ).encode()
            state["file_id"] = http(
                "POST",
                "files",
                header + binary + ("\r\n--" + boundary + "--\r\n").encode(),
                ctype="multipart/form-data; boundary=" + boundary,
            )["id"]
            save(path, state)
        state["creating"] = True
        save(path, state)
        job = http(
            "POST",
            "batches",
            wire(
                {
                    "input_file_id": state["file_id"],
                    "endpoint": "/v1/responses",
                    "completion_window": "24h",
                    "metadata": {"stage2b_digest": fp, "group": name},
                }
            ).encode(),
            extra={"Idempotency-Key": "stage2b-" + fp},
        )
        state["id"] = job["id"]
    state["creating"] = False
    save(path, state)
    print("submitted", name, len(ids), state["id"], flush=True)
    return state


def collect_group(state, counts, manifest):
    name = state["group"]
    job = fetch_get("batches/" + state["id"])
    if (
        job.get("input_file_id") != state["file_id"]
        or (job.get("metadata") or {}).get("stage2b_digest") != state["sha256"]
    ):
        raise ValueError("provider job binding")
    save("jobs/" + name + "/provider.json", job)
    if job["status"] not in {"completed", "expired", "failed", "cancelled"}:
        return False
    rows = {}
    for field in ("output_file_id", "error_file_id"):
        if not job.get(field):
            continue
        path = output("jobs/" + name + "/" + field + ".jsonl")
        if not path.is_file():
            save_bytes(path, fetch_get("files/" + job[field] + "/content", raw=True))
        for line in path.read_bytes().splitlines():
            rec = json.loads(line)
            cid = rec["custom_id"]
            if cid in rows or cid not in state["ids"]:
                raise ValueError("unregistered provider result")
            rows[cid] = rec
    for cid in state["ids"]:
        r = rows.get(cid, {})
        response = r.get("response") or {}
        b = response.get("body") or {}
        u = b.get("usage")
        count = counts[cid]
        state_name = b.get("status", "service_error_or_missing")
        cost = actual(u) if u else None
        if u and (
            b["model"] != "gpt-6.2-sol"
            or cost > D(count["reserved"])
            or u["output_tokens"] > count["max_output_tokens"]
        ):
            raise ValueError("unbound or excess provider usage")
        text = original_text(b)
        rec = {
            "custom_id": cid,
            "sha256": manifest[cid]["sha256"],
            "job_id": job["id"],
            "response_id": b.get("id"),
            "http_status": response.get("status_code"),
            "transport": state_name,
            "incomplete": b.get("incomplete_details"),
            "error_code": (b.get("error") or r.get("error") or {}).get("code"),
            "usage": u,
            "usd": str(cost) if cost is not None else None,
            "original_text": text,
        }
        save("receipts/" + cid + ".json", rec)
    save(
        "jobs/" + name + "/settled.json",
        {"state": job["status"], "received": len(rows), "expected": len(state["ids"]), "id": job["id"]},
    )
    print("collected", name, job["status"], job["request_counts"], flush=True)
    return True


def canary_gate(checks, papers_per_arm=5):
    if papers_per_arm not in (5, 6):
        raise ValueError("unapproved canary size")
    results = {}
    for arm in ARMS:
        group = [r for r in checks if r["arm"] == arm]
        scored = [r for r in group if r["state"] == "scored"]
        quotes = [q for r in scored for q in r["diag"]["quotes"]]
        major = sum(any(z["level"] == "major" for z in r["result"]["risks"].values()) for r in scored)
        exact = sum(q["block_exact"] for q in quotes)
        clean = all(
            r["transport"] == "completed"
            and r["order_ok"]
            and r["state"] in ("scored", "recognized", "unreadable", "insufficient")
            for r in group
        )
        zero = arm != "D2" or any(not r["n_cards"] and r["state"] == "scored" for r in group)
        ok = bool(
            len(group) == papers_per_arm
            and scored
            and quotes
            and clean
            and zero
            and 5 * major < 4 * len(scored)
            and 100 * exact >= 95 * len(quotes)
        )
        results[arm] = {
            "pass": ok,
            "total": len(group),
            "scored": len(scored),
            "any_major": major,
            "major_rate": major / len(scored) if scored else None,
            "quotes": len(quotes),
            "exact": exact,
            "quote_rate": exact / len(quotes) if quotes else None,
            "clean_format_order_transport_and_ids": clean,
            "zero_card_requirement_met": zero,
        }
    return {
        "pass": all(x["pass"] for x in results.values()),
        "by_arm": results,
        "states": {r["id"]: r["state"] for r in checks},
    }


def checked(cid, m, p, cards):
    r = read(output("receipts/" + cid + ".json"))
    diag = None
    answer = {}
    order = False
    if r["custom_id"] != cid or r["sha256"] != m["sha256"]:
        raise ValueError("unbound receipt")
    state = r["transport"]
    if state == "completed" and r["http_status"] == 200:
        try:
            answer = parse_output(r["original_text"])
        except (ValueError, TypeError):
            state = "invalid_json"
        else:
            state, order, diag = assess(m["arm"], answer, p, cards)
    return {
        "id": cid,
        "arm": m["arm"],
        "transport": r["transport"],
        "state": state,
        "order_ok": order,
        "n_cards": len(cards),
        "diag": diag,
        "result": answer.get("result") if isinstance(answer, dict) and state == "scored" else None,
    }


def check_canary(manifest, ids, papers_per_arm=5):
    papers, cards = roster()
    by = {p["blind_id"]: p for p in papers}
    checks = []
    for cid in ids:
        m = manifest[cid]
        k = m["blind_id"]
        pkt = read(bound_file(OLD, "packets/" + k + ".json", by[k]["packet_sha256"]))
        checks.append(checked(cid, m, pkt, cards[k]))
    gate = canary_gate(checks, papers_per_arm)
    save("canary.json", gate)
    save(
        "audit/canary-reads.json",
        [
            {
                "id": r["id"],
                "arm": r["arm"],
                "state": r["state"],
                "cards": r["n_cards"] if r["arm"] == "D2" else None,
                "raw_order_valid": r["order_ok"],
                "major_axes": [k for k, v in r["result"]["risks"].items() if v["level"] == "major"]
                if r["result"]
                else None,
                "quotes": len(r["diag"]["quotes"]) if r["diag"] else 0,
                "exact": sum(q["block_exact"] for q in r["diag"]["quotes"]) if r["diag"] else 0,
                "illegal_external_ids": sum(not p["legal"] for p in r["diag"]["prior_ids"])
                if r["diag"]
                else 0,
            }
            for r in checks
        ],
    )
    return gate


def augmented_groups(dry, papers, cards):
    from .review_files import canary_order

    original = dry["groups"]
    initial = {cid.split("-")[0] for cid in original["canary"]}
    eligible = sorted(
        (
            p
            for p in papers
            if p["cohort"] == "main" and p["blind_id"] not in initial and not cards[p["blind_id"]]
        ),
        key=canary_order,
    )
    if not eligible:
        raise ValueError("no unsubmitted zero-card main paper")
    k = eligible[0]["blind_id"]
    extra = [k + "-" + a + "-r1" for a in ARMS]
    result = {"canary": original["canary"], "canary-extra": extra}
    for n, ids in original.items():
        if n != "canary":
            result[n] = [i for i in ids if i not in extra]
    flat = [i for ids in result.values() for i in ids]
    if (
        len(flat) != 314
        or len(set(flat)) != 314
        or set(flat) != {i for ids in original.values() for i in ids}
    ):
        raise ValueError("supplement changes request population")
    return result


def effective_groups(dry, authorize_extension=False):
    path = output("canary-extension.json")
    if not authorize_extension and not path.is_file():
        return dry["groups"]
    papers, cards = roster()
    groups = augmented_groups(dry, papers, cards)
    if not path.is_file():
        first = read(output("canary.json"))
        if (
            first["pass"]
            or first["by_arm"]["D2"]["zero_card_requirement_met"]
            or not first["by_arm"]["B2"]["pass"]
            or len(first["states"]) != 10
            or any(
                not r["clean_format_order_transport_and_ids"]
                or r["major_rate"] >= 0.80
                or r["quote_rate"] < 0.95
                for r in first["by_arm"].values()
            )
            or any(output("jobs/" + n + "/state.json").exists() for n in dry["groups"] if n != "canary")
        ):
            raise ValueError("extension requires the recorded isolated zero-card coverage gap")
        save("audit/canary-first.json", first)
        save("audit/canary-first-reads.json", read(output("audit/canary-reads.json")))
    record = {
        "manifest_sha256": dry["manifest_sha256"],
        "first_gate_sha256": digest(output("audit/canary-first.json")),
        "authorization": "one additional zero-card pair from existing 304; same seed, same per-arm thresholds over all 12; 314 total",
        "groups": groups,
    }
    if path.exists() and read(path) != record:
        raise ValueError("extension binding changed")
    if not path.exists():
        save(path, record)
    return groups


def execute(mode):
    with lock():
        pre = budget()
        dry, manifest = bindings()
        groups = effective_groups(dry, mode == "extend-canary")
        extra = groups.get("canary-extra", [])
        all_canary = groups["canary"] + extra
        if mode == "main":
            if (
                not output("jobs/canary/settled.json").exists()
                or (extra and not output("jobs/canary-extra/settled.json").exists())
                or not check_canary(manifest, all_canary, len(all_canary) // 2)["pass"]
            ):
                raise ValueError("canary has not passed; no further paid submissions")
        if mode == "canary" and extra:
            raise ValueError("use the registered extension")
        names = (
            ["canary"]
            if mode == "canary"
            else ["canary-extra"]
            if mode == "extend-canary"
            else [n for n in groups if n.startswith("main-")]
        )

        def run(n):
            if output("jobs/" + n + "/settled.json").is_file():
                return
            state = create_job(n, groups[n], manifest)
            while not collect_group(state, pre["counts"], manifest):
                time.sleep(25)

        todo = iter(names)
        with ThreadPoolExecutor(3) as pool:
            active = {pool.submit(run, n) for n in [next(todo, None) for _ in range(3)] if n}
            while active:
                done, active = wait(active, return_when=FIRST_COMPLETED)
                for task in done:
                    task.result()
                for _ in done:
                    n = next(todo, None)
                    if n:
                        active.add(pool.submit(run, n))
        if mode in ("canary", "extend-canary"):
            gate = check_canary(manifest, all_canary, len(all_canary) // 2)
            print("canary", wire(gate), flush=True)
            return gate["pass"]
        return True
