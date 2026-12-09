"""Rebuild the 512-position forecast from both waves, then check or request its independent seal."""

import argparse
import fcntl
import gzip
import re
import sys
import tarfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

from expand2027 import (
    BASE,
    CACHE,
    CALL,
    EX,
    OLD_N,
    ORIGINAL,
    N,
    answers,
    load,
    packets,
    save_or_check,
    source_roster,
    verify_original,
)
from files import ROOT, checked, digest, file_hash, jsonl, read_rows, write_bytes
from formal import DEADLINE, SCHEMAS, judgment, request
from seal2027 import TSA, command, verify_receipt

ATTEMPT_FIELDS = (
    "paper",
    "call",
    "request_sha256",
    "started_utc",
    "status",
    "model",
    "effort",
    "client_item_types",
)


def immutable_rows(path, rows):
    with TemporaryDirectory() as td:
        fresh = Path(td) / path.name
        jsonl(fresh, rows)
        if path.exists():
            checked(path, file_hash(fresh))
        else:
            write_bytes(path, fresh.read_bytes())


def verify_client_sources(blind):
    """Before signing, independently rebuild both first-answer archives from the original CLI cache."""
    sys.path.insert(0, str(ROOT / "scripts/introir_study"))
    from client import FLAGS
    from design import hashed

    for line, schema in SCHEMAS.items():
        rows = []
        for paper in blind:
            key = paper["blind_id"]
            meta = load(CACHE / "calls" / key / (CALL + line + ".json"))
            prompt = request(line, paper)
            fp = hashed(
                [meta["model"], FLAGS, prompt, schema, [], [], "codex-cli 0.172.0"]
            )
            if (
                meta["request_sha256"] != fp
                or meta["paper"] != key
                or meta["call"] != CALL + line
            ):
                raise ValueError("original CLI request fingerprint or identity differs")
            rows.append(
                {
                    "blind_id": key,
                    "prompt_sha256": digest(prompt.encode()),
                    "response": meta["output"],
                    "transport": {
                        k: meta[k]
                        for k in (
                            "request_sha256",
                            "started_utc",
                            "effort",
                            "model",
                            "usage",
                            "client_item_types",
                        )
                    },
                }
            )
        immutable_rows(EX / (line + ".jsonl.gz"), rows)


def audit_attempts(readings, capture, original_time):
    path = EX / "reader_attempts.jsonl.gz"
    if capture and not path.exists():
        evidence = [
            {k: raw.get(k) for k in ATTEMPT_FIELDS}
            for f in sorted((CACHE / "attempts").glob("*/" + CALL + "*.json"))
            for raw in (load(f),)
        ]
    else:
        evidence = read_rows(path)
    transports = {
        (key, CALL + line): r["transport"]
        for line, by in readings.items()
        for key, r in by.items()
    }
    completed = Counter()
    events = Counter()
    times = []
    for a in evidence:
        key = (a["paper"], a["call"])
        t = transports.get(key)
        if not t or any(a[k] != t[k] for k in ("request_sha256", "model", "effort")):
            raise ValueError("unregistered attempt or different transport request")
        ts = datetime.fromisoformat(a["started_utc"])
        if not original_time < ts < DEADLINE:
            raise ValueError("incremental attempt outside the prospective window")
        times.append(ts)
        if a["status"] == "failed":
            continue
        if a["status"] != "completed" or any(
            a[k] != t[k] for k in ("started_utc", "client_item_types")
        ):
            raise ValueError("unfinished attempt or receipt mismatch")
        types = t["client_item_types"]
        if (
            "agent_message" not in types
            or set(types) - {"agent_message", "reasoning", "plan_update"}
            or t["usage"].get("output_tokens", 0) <= 0
            or not re.fullmatch("[0-9a-f]{64}", t["request_sha256"])
        ):
            raise ValueError("invalid or non-blind completed session")
        completed[key] += 1
        events.update(types)
    if completed != Counter({key: 1 for key in transports}):
        raise ValueError("missing or duplicate successful first answer")
    if len({t["request_sha256"] for t in transports.values()}) != len(transports):
        raise ValueError("duplicate transport fingerprint")
    if capture and not path.exists():
        immutable_rows(path, evidence)
    audit = {
        "completed_by_reader": {k: len(v) for k, v in readings.items()},
        "attempts": dict(Counter(a["status"] for a in evidence)),
        "events": dict(events),
        "started_first": min(times).isoformat(),
        "started_last": max(times).isoformat(),
    }
    save_or_check(EX / "transport_audit.json", audit)


def coverage(rows):
    return {
        "positions": len(rows),
        "readable": sum(r["source_status"] == "ready" for r in rows),
        "structured": sum(r["structured"] is not None for r in rows),
        "direct": sum(r["direct"] is not None for r in rows),
        "both": sum(
            r["structured"] is not None and r["direct"] is not None for r in rows
        ),
    }


def predictions(capture=False):
    verify_original()
    parent_stamp = load(BASE / "timestamp.json")
    if parent_stamp["sha256"] != ORIGINAL:
        raise ValueError("unexpected 128-position parent")
    roster = source_roster()
    if read_rows(EX / "roster-512.jsonl.gz") != [
        dict(position=i, **r) for i, r in enumerate(roster, 1)
    ]:
        raise ValueError("full roster or source fingerprint differs")
    if load(EX / "lock.json")["roster"] != [r["blind_id"] for r in roster[OLD_N:]]:
        raise ValueError("incremental order differs")
    blind = packets()
    by = {r["blind_id"]: r for r in blind}
    readings = {line: answers(line, blind) for line in SCHEMAS}
    if any(set(a) != set(by) for a in readings.values()):
        raise ValueError("one or both incremental readers have not finished")
    if capture:
        verify_client_sources(blind)
    audit_attempts(readings, capture, datetime.fromisoformat(parent_stamp["signed_at"]))
    oldfile = BASE / "predictions.jsonl.gz"
    out = read_rows(oldfile)
    if [r["blind_id"] for r in out] != [r["blind_id"] for r in roster[:OLD_N]]:
        raise ValueError("original forecasts and roster differ")
    for paper in roster[OLD_N:]:
        key = paper["blind_id"]
        if (paper["status"] == "ready") != (key in by):
            raise ValueError("missing prediction or read an excluded input")
        r = {
            "id": paper["id"],
            "blind_id": key,
            "content_sha256": paper["content_sha256"],
            "source_status": paper["status"],
        }
        for line, ans in readings.items():
            detail = (
                judgment(line, by[key], ans[key]["response"]) if key in by else None
            )
            r[line] = detail["score"] if detail else None
            r[line + "_check"] = detail
        out.append(r)
    path = EX / "predictions.jsonl.gz"
    immutable_rows(path, out)
    if not gzip.decompress(path.read_bytes()).startswith(
        gzip.decompress(oldfile.read_bytes())
    ):
        raise ValueError("the original 128 JSON lines changed")
    return {
        "first_128": coverage(out[:OLD_N]),
        "increment": coverage(out[OLD_N:]),
        "full": coverage(out),
    }


def package(dest):
    old = load(BASE / "sealed-package.json")
    paths = {checked(ROOT / name, fp) for name, fp in old["members"].items()}
    paths.update(
        BASE / name
        for name in ("sealed-package.json", "timestamp.tsr", "timestamp.json")
    )
    paths.update(
        EX / name
        for name in (
            "protocol.md",
            "lock.json",
            "roster-512.jsonl.gz",
            "predictions.jsonl.gz",
            "structured.jsonl.gz",
            "direct.jsonl.gz",
            "reader_attempts.jsonl.gz",
            "transport_audit.json",
        )
    )
    paths.update((Path(__file__), Path(__file__).with_name("expand2027.py")))
    members = {}
    with tarfile.open(dest, "w", format=tarfile.USTAR_FORMAT) as tar:
        for p in sorted(paths, key=lambda f: f.relative_to(ROOT).as_posix()):
            name = p.relative_to(ROOT).as_posix()
            members[name] = file_hash(p)
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = p.stat().st_size, 0o644, 0
            with p.open("rb") as src:
                tar.addfile(info, src)
    return {
        "algorithm": "sha256",
        "format": old["format"],
        "members": members,
        "bytes": dest.stat().st_size,
        "sha256": file_hash(dest),
    }


def prepare(capture=False, output=None):
    groups = predictions(capture)
    with TemporaryDirectory() as td:
        tar = Path(td) / "predictions.tar"
        idx = package(tar)
        idx.update(parent_sha256=ORIGINAL, positions=N, coverage=groups)
        save_or_check(EX / "sealed-package.json", idx)
        if output is not None:
            with output.open("xb") as f:
                f.write(tar.read_bytes())
    return idx


def timestamp_query(fp):
    query = command("ts", "-query", "-sha256", "-digest", fp, "-no_nonce", "-cert")
    # The entire request must be RFC 3161's fixed SHA-256 header, 32 digest bytes, and certReq TRUE.
    if query != bytes.fromhex(
        "30390201013031300d060960864801650304020105000420" + fp + "0101ff"
    ):
        raise ValueError("unexpected data in hash-only timestamp request")
    return query


def digicert_signer(receipt):
    token = command("ts", "-reply", "-in", receipt, "-token_out")
    with TemporaryDirectory() as td:
        leaf = Path(td) / "signer.pem"
        # Identify the actual CMS signer. The system CA and timestamp use are checked by verify_receipt.
        command(
            "cms",
            "-verify",
            "-binary",
            "-inform",
            "DER",
            "-noverify",
            "-signer",
            leaf,
            data=token,
        )
        subject = command(
            "x509",
            "-in",
            leaf,
            "-noout",
            "-subject",
            "-nameopt",
            "sep_multiline,sname,utf8",
        ).decode()
    parts = dict(
        line.strip().split("=", 1) for line in subject.splitlines() if "=" in line
    )
    if parts.get("O") != "DigiCert, Inc." or not parts.get("CN", "").startswith(
        "DigiCert "
    ):
        raise ValueError("DigiCert timestamp signer required")
    return parts["CN"]


def receipt_info(fp, receipt):
    signed = verify_receipt(fp, receipt)
    t = datetime.fromisoformat(signed)
    parent = datetime.fromisoformat(load(BASE / "timestamp.json")["signed_at"])
    started = datetime.fromisoformat(load(EX / "transport_audit.json")["started_last"])
    if t <= max(parent, started):
        raise ValueError(
            "expanded timestamp predates the original seal or incremental readings"
        )
    return {
        "sha256": fp,
        "tsa": TSA,
        "standard": "RFC 3161 / SHA-256",
        "signed_at": signed,
        "signer": digicert_signer(receipt),
        "receipt_sha256": file_hash(receipt),
        "parent_sha256": ORIGINAL,
    }


def issue_once(fp, receipt):
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / "v1-512-tsa.lock").open("a+") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if receipt.exists():
            return
        pending = CACHE / ("v1-512-" + fp + ".tsr")
        if not pending.exists():
            if datetime.now(UTC) >= DEADLINE:
                raise ValueError("pre-notification deadline reached")
            req = Request(
                TSA,
                data=timestamp_query(fp),
                headers={
                    "Content-Type": "application/timestamp-query",
                    "Accept": "application/timestamp-reply",
                },
            )
            with urlopen(req, timeout=45) as res:
                if res.headers.get_content_type() != "application/timestamp-reply":
                    raise ValueError("unexpected timestamp response")
                blob = res.read(100001)
            if len(blob) > 100000:
                raise ValueError("oversized timestamp response")
            write_bytes(pending, blob)
        receipt_info(fp, pending)
        write_bytes(receipt, pending.read_bytes())


def seal(issue=False):
    idx = prepare()
    dest = EX / "timestamp.tsr"
    if issue:
        issue_once(idx["sha256"], dest)
    info = receipt_info(idx["sha256"], dest)
    save_or_check(EX / "timestamp.json", info)
    print(info["signed_at"], info["sha256"], idx["coverage"], flush=True)
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["prepare", "issue", "verify", "tar"])
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    if args.action == "tar":
        if args.output is None:
            ap.error("tar needs a new --output path")
        print(prepare(output=args.output)["sha256"])
    elif args.action == "prepare":
        print(prepare(capture=True)["coverage"])
    else:
        seal(issue=args.action == "issue")
