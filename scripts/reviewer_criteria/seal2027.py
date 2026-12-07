"""Deterministically package both pre-decision readers and verify an independent RFC 3161 receipt."""

import argparse
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from evaluation import forecasts
from verify_transport import attempt_ledger
from files import DATA, LOCAL, ROOT, checked, dump, file_hash, jsonl, write_bytes
from formal import DEADLINE, FROZEN, OUT, folder

EDITION = "iclr-2027"
BASE = folder(EDITION)
CERTIFICATE = "timestamp.tsr"
# DigiCert publishes its RFC 3161 service at this HTTP endpoint. Authenticity comes from the signed reply and an independent trusted CA.
TSA = "http://timestamp.digicert.com"


def command(*args, data=None):
    return subprocess.run(
        ["openssl", *map(str, args)], input=data, capture_output=True, check=True
    ).stdout


def package(dest):
    names = set(FROZEN) | {
        OUT / "freeze.json",
        BASE / "lock.json",
        BASE / "predictions.jsonl.gz",
        BASE / "reader_attempts.jsonl.gz",
        BASE / "structured.jsonl.gz",
        BASE / "direct.jsonl.gz",
        ROOT / "scripts/reviewer_criteria/prospective.py",
        ROOT / "scripts/reviewer_criteria/evaluation.py",
        ROOT / "scripts/reviewer_criteria/verify_transport.py",
        ROOT / "scripts/reviewer_criteria/pilot3_sources.py",
        ROOT / "scripts/reviewer_criteria/editions.py",
        ROOT / "scripts/reviewer_criteria/fetch.py",
        ROOT / "scripts/peer_tier/originals.py",
        ROOT / "scripts/peer_tier/compare.py",
        ROOT / "scripts/peer_tier/score.py",
        ROOT / "scripts/reviewer_criteria/seal2027.py",
        ROOT / "schema/peer_edition.schema.json",
        DATA / EDITION / "manifest.json",
    }
    names.update(
        DATA / EDITION / f
        for f in (
            "inputs.jsonl.gz",
            "roster.jsonl.gz",
            "outcomes.jsonl.gz",
            "early_scores.jsonl.gz",
        )
    )
    index = {}
    with tarfile.open(dest, "w", format=tarfile.USTAR_FORMAT) as tar:
        for p in sorted(names, key=lambda x: x.relative_to(ROOT).as_posix()):
            rel = p.relative_to(ROOT).as_posix()
            index[rel] = file_hash(p)
            info = tarfile.TarInfo(rel)
            info.size = p.stat().st_size
            info.mode = 0o644
            info.mtime = 0
            with p.open("rb") as src:
                tar.addfile(info, src)
    return dict(
        algorithm="sha256",
        format="USTAR sorted relative paths; uid/gid/mtime zero; files 0644",
        members=index,
        bytes=dest.stat().st_size,
        sha256=file_hash(dest),
    )


def manifest():
    paper = forecasts(EDITION)
    if len(paper) != 128:
        raise ValueError("expected exactly the first 128 registered positions")
    dest = BASE / "predictions.jsonl.gz"
    with tempfile.TemporaryDirectory() as temp:
        prospective = Path(temp) / dest.name
        jsonl(prospective, paper)
        if dest.exists():
            checked(dest, file_hash(prospective))
        else:
            write_bytes(dest, prospective.read_bytes())
        tar = Path(temp) / "introduction-predictions.tar"
        index = package(tar)
    index.update(
        positions=len(paper),
        statuses={
            k: sum(p[k] is not None for p in paper) for k in ("structured", "direct")
        },
    )
    index_file = BASE / "sealed-package.json"
    if index_file.exists():
        if json.loads(index_file.read_bytes()) != index:
            raise ValueError("sealed package changed")
    else:
        dump(index_file, index)
    return index


def verify_receipt(fp, receipt, ca=None):
    decoded = command("ts", "-reply", "-in", receipt, "-text").decode()
    if not re.search(r"^Status: Granted", decoded, re.M):
        raise ValueError("timestamp authority did not grant request")
    match = re.search(r"^Time stamp: (.+ GMT)$", decoded, re.M)
    if not match:
        raise ValueError("RFC 3161 signing time missing")
    # Some authorities include fractional seconds in the signed generation time.
    stamp = re.sub(r"(\.\d{6})\d+", r"\1", match[1])
    fmt = "%b %d %H:%M:%S.%f %Y GMT" if "." in stamp else "%b %d %H:%M:%S %Y GMT"
    ts = datetime.strptime(stamp, fmt).replace(tzinfo=timezone.utc)
    if ts >= DEADLINE or ts < datetime(2026, 12, 7, tzinfo=timezone.utc):
        raise ValueError("timestamp outside prospective window")
    root = (
        ca or os.environ.get("SSL_CERT_FILE") or ssl.get_default_verify_paths().cafile
    )
    check = command(
        "ts",
        "-verify",
        "-digest",
        fp,
        "-in",
        receipt,
        "-attime",
        str(int(ts.timestamp())),
        "-CAfile",
        root,
    )
    if b"Verification: OK" not in check:
        raise ValueError("unverified authority signature or wrong digest")
    return ts.isoformat()


def seal(issue=False):
    attempt_ledger(EDITION, capture=issue)
    fp = manifest()["sha256"]
    receipt = BASE / CERTIFICATE
    if not receipt.exists():
        if not issue:
            raise ValueError("no independent timestamp receipt")
        if datetime.now(timezone.utc) >= DEADLINE:
            raise ValueError("deadline has passed")
        # No tar member, ID, path, name, length, or prediction is sent. The ASN.1 request carries only the hash and protocol fields.
        req = command("ts", "-query", "-sha256", "-digest", fp, "-no_nonce", "-cert")
        with urlopen(
            Request(
                TSA,
                data=req,
                headers={
                    "Content-Type": "application/timestamp-query",
                    "Accept": "application/timestamp-reply",
                },
            ),
            timeout=40,
        ) as res:
            if res.headers.get_content_type() != "application/timestamp-reply":
                raise ValueError("unexpected timestamp reply")
            raw = res.read(100001)
        if len(raw) > 100000:
            raise ValueError("oversized timestamp reply")
        pending = LOCAL / "formal" / "timestamp-pending.tsr"
        write_bytes(pending, raw)
        verify_receipt(fp, pending)
        write_bytes(receipt, raw)
    time = verify_receipt(fp, receipt)
    info = dict(
        sha256=fp,
        tsa=TSA,
        standard="RFC 3161 / SHA-256",
        signed_at=time,
        receipt_sha256=file_hash(receipt),
    )
    dest = BASE / "timestamp.json"
    if dest.exists() and json.loads(dest.read_bytes()) != info:
        raise ValueError("timestamp record differs")
    if not dest.exists():
        dump(dest, info)
    print(time, fp)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["manifest", "issue", "verify", "tar"])
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    if args.action == "tar":
        if not args.output:
            ap.error("--output is required")
        if args.output.exists():
            ap.error("choose a new tar path")
        expected = manifest()
        actual = package(args.output)
        if expected["sha256"] != actual["sha256"]:
            raise ValueError("rebuilt tar differs")
    elif args.action == "manifest":
        print(manifest()["sha256"])
    else:
        seal(args.action == "issue")
