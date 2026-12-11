"""Freeze high-effort inputs from the exact Stage 1B paid B requests."""

import gzip
import json
import os
import sys
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

from ..data import bound_file, guarded
from ..stage1 import protocol as original
from ..stage1.common import wire as old_wire
from .common import ROOT, OLD, ROSTER_SHA, digest, digest_bytes, read, wire
from . import review_files as archive
from .review_protocol import parse_output

OUT = ROOT / "local/fulltext-ruler-stage2c"
MEDIUM = archive.HISTORY
CAP = 10240
LIMIT = Decimal("18.0")
SEED = "fulltext2c-canary-v1"
MAX_BYTES = 140_000_000
PREFIX = "Selected introduction claim slots "


def protect():
    archive.protect()

    def deny_2b_writes(event, args):
        mutating = event in {
            "os.mkdir",
            "os.remove",
            "os.rmdir",
            "os.rename",
            "os.link",
            "os.symlink",
            "os.chmod",
            "os.utime",
        } or (
            event == "open"
            and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        )
        if not mutating:
            return
        for path in args[:2] if event in {"os.rename", "os.link", "os.symlink"} else args[:1]:
            if isinstance(path, (str, bytes)) and Path(
                os.path.abspath(os.fsdecode(path))
            ).is_relative_to(archive.OUT):
                raise PermissionError("Stage 2B archive is read-only")

    sys.addaudithook(deny_2b_writes)


def path(name):
    location = guarded(OUT / name)
    if not location.is_relative_to(OUT) or ".." in Path(name).parts:
        raise ValueError("outside Stage 2C")
    return location


def put(name, data):
    dest = path(name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        f.write(data)
        tmp = f.name
    os.replace(tmp, dest)
    return dest


def save(name, obj):
    return put(name, (json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode())


def roster():
    rows = read(bound_file(OLD, "cohorts.lock.json", ROSTER_SHA))["papers"]
    if (
        Counter(p["cohort"] for p in rows) != {"main": 100, "pdf": 17}
        or sum(p["stability"] for p in rows) != 40
        or any(p["stability"] and p["cohort"] != "main" for p in rows)
        or len({p["family"] for p in rows}) != 117
    ):
        raise ValueError("changed locked cohorts")
    return rows


def old_responses(bill):
    jobs = {v["job_id"] for k, v in bill["per_request"].items() if "-B-" in k}
    replies = {}
    for f in (MEDIUM / "receipts/transport").glob("*/state.json"):
        s = read(f)
        if s["job_id"] not in jobs:
            continue
        if s["input_sha"] != f.parent.name or s["status"] != "completed":
            raise ValueError("historical job mismatch")
        for r in read(f.parent / "output.json"):
            k = r["custom_id"]
            if "-B-" in k:
                if k in replies or bill["per_request"][k]["job_id"] != s["job_id"]:
                    raise ValueError("duplicate or unbound historical B")
                replies[k] = r
    if len(replies) != 157:
        raise ValueError("incomplete B-medium archive")
    return replies


def medium_row(p, packet, rep, hist, bill, claim, raw):
    k = p["blind_id"] + "-B-" + rep
    m = hist[k]
    rec = read(MEDIUM / "receipts" / (k + ".json"))
    entry = bill["per_request"][k]
    tpl = gzip.decompress(guarded(MEDIUM / m["path"]).read_bytes())
    if digest_bytes(tpl) != m["sha256"] or rec["template_sha256"] != m["sha256"]:
        raise ValueError("medium template hash")
    row = json.loads(tpl)
    b = row["body"]
    parts, sizes = archive.historical_material(packet, m)
    f = b["input"][1]["content"]
    expected_catalog = old_wire(original.catalog(packet["intro"]))
    if (
        row["custom_id"] != k
        or m["dependency"] != claim["id"]
        or m["source_packet_sha256"] != p["packet_sha256"]
        or b["model"] != original.MODEL
        or b["reasoning"] != {"effort": "medium"}
        or b["max_output_tokens"] != 5632
        or b["prompt_cache_key"] != "fulltext1-" + k
        or b["input"][0] != {"role": "developer", "content": original.GENERAL + "\n" + original.RISKS}
        or b["text"]["format"]["schema"] != original.schema("B")
        or f[2:] != parts
        or f[0]["text"]
        != "Catalog of exact introduction passages. Assess only the claim-bearing passages at the selected slots.\n"
        + expected_catalog
        or not f[1]["text"].startswith(PREFIX)
        or row["method"] != "POST"
        or row["url"] != "/v1/responses"
    ):
        raise ValueError("Stage 1B B protocol mismatch")
    f[1]["text"] = PREFIX + old_wire(claim["slots"])
    # The paid transport receipt contains the fingerprint of the materialized row, including key order.
    body = raw["response"]["body"]
    fp = digest_bytes((wire(row) + "\n").encode())
    if (
        fp != rec["sent_sha256"]
        or rec["fingerprint"] != k
        or rec["route"] != "Batch"
        or raw["custom_id"] != k
        or raw["response"]["status_code"] != 200
        or rec["response_id"] != body["id"]
        or entry["job_id"] != rec["job_id"]
        or not (body["status"] == rec["status"] == "completed")
        or body["model"] != original.MODEL
        or parse_output(archive.original_text(body)) != rec["answer"]
        or entry["semantic"] != original.check_answer("B", rec["answer"], packet, [])
    ):
        raise ValueError("historical paid payload/response binding mismatch " + k)
    return row, len(sizes), fp


def alter(row):
    k, arm, rep = row["custom_id"].split("-")
    if arm != "B" or rep not in ("r1", "r2") or row["body"]["reasoning"] != {"effort": "medium"}:
        raise ValueError("expected B-medium")
    cid = f"{k}-Bhigh-{rep}"
    return row | {
        "custom_id": cid,
        "body": row["body"]
        | {
            "reasoning": {"effort": "high"},
            "max_output_tokens": CAP,
            "prompt_cache_key": "fulltext2c-" + cid,
        },
    }


def original_fingerprint(high):
    k, arm, rep = high["custom_id"].split("-")
    if (
        arm != "Bhigh"
        or high["body"]["reasoning"] != {"effort": "high"}
        or high["body"]["max_output_tokens"] != CAP
        or high["body"]["prompt_cache_key"] != "fulltext2c-" + high["custom_id"]
    ):
        raise ValueError("invalid high controls")
    medium = f"{k}-B-{rep}"
    restored = high | {
        "custom_id": medium,
        "body": high["body"]
        | {
            "reasoning": {"effort": "medium"},
            "max_output_tokens": 5632,
            "prompt_cache_key": "fulltext1-" + medium,
        },
    }
    return digest_bytes((wire(restored) + "\n").encode())


def load_wire(m):
    raw = gzip.decompress(path(m["path"]).read_bytes())
    if digest_bytes(raw) != m["sha256"] or len(raw) != m["bytes"]:
        raise ValueError("changed frozen high request")
    return raw


def choose(papers):
    keys = [p["blind_id"] for p in papers if p["cohort"] == "main"]
    return [
        k + "-Bhigh-r1" for k in sorted(keys, key=lambda k: digest_bytes((SEED + "|" + k).encode()))[:5]
    ]


def plan():
    if path("preflight.json").exists() or path("jobs").exists():
        raise ValueError("counted/paid plan already frozen")
    papers = roster()
    hist, bill, raw_claims = archive.history()
    raw_med = old_responses(bill)
    ms, proofs = {}, {}
    for p in papers:
        k = p["blind_id"]
        packet = read(bound_file(OLD, "packets/" + k + ".json", p["packet_sha256"]))
        for rep in ("r1", "r2") if p["stability"] else ("r1",):
            med_id = f"{k}-B-{rep}"
            proof = archive.claim_proof(k, rep, packet, p, hist, bill, raw_claims)
            proofs[proof["id"]] = proof
            med, images, fp = medium_row(p, packet, rep, hist, bill, proof, raw_med[med_id])
            h = alter(med)
            cid = h["custom_id"]
            raw = (wire(h) + "\n").encode()
            if original_fingerprint(h) != fp:
                raise ValueError("undeclared intervention")
            name = "requests/" + cid + ".json.gz"
            put(name, gzip.compress(raw, compresslevel=1, mtime=0))
            ms[cid] = {
                "blind_id": k,
                "rep": rep,
                "arm": "Bhigh",
                "path": name,
                "bytes": len(raw),
                "sha256": digest_bytes(raw),
                "medium_id": med_id,
                "medium_sent_sha256": fp,
                "medium_template_sha256": hist[med_id]["sha256"],
                "claims": proof["id"],
                "claim_receipt_sha256": proof["receipt_sha256"],
                "n_images": images,
                "packet_sha256": p["packet_sha256"],
                "output_cap": CAP,
            }
    if (
        Counter(m["rep"] for m in ms.values()) != {"r1": 117, "r2": 40}
        or len({x["response_id"] for x in proofs.values()}) != 157
    ):
        raise ValueError("cohort/round counts")
    save("claims-bindings.json", proofs)
    save("request-manifest.json", ms)
    batches = archive.groups(ms, choose(papers))
    ref = [bill["per_request"][m["medium_id"]] for m in ms.values()]
    dry = {
        "n": 157,
        "allowed_intervention": [
            "custom_id",
            "body.prompt_cache_key",
            "body.reasoning.effort",
            "body.max_output_tokens",
        ],
        "roster_sha256": ROSTER_SHA,
        "manifest_sha256": digest(path("request-manifest.json")),
        "claims_sha256": digest(path("claims-bindings.json")),
        "n_claims": len(proofs),
        "new_claims": 0,
        "image_instances": sum(m["n_images"] for m in ms.values()),
        "output_cap": CAP,
        "groups": batches,
        "group_bytes": {g: sum(ms[k]["bytes"] for k in ids) for g, ids in batches.items()},
        "canary_seed": SEED,
        "canary_policy": {
            "incomplete": 0,
            "max_output_inclusive": 8500,
            "valid_json": True,
            "pooled_exact_min": 0.95,
        },
        "medium_actual_usd": str(sum(Decimal(v["usd"]) for v in ref)),
        "proxy_input_using_medium": sum(v["official_input_tokens"] for v in ref),
        "hard_cap_usd": "18.0",
    }
    save("dry-run.json", dry)
    print(
        "planned",
        len(ms),
        "claims",
        len(proofs),
        "images",
        dry["image_instances"],
        "chunks",
        dry["group_bytes"],
        flush=True,
    )
