"""Frozen inputs, official Stage 1B claims receipts and a Stage 2B-only write boundary."""

import gzip
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
from collections import Counter
from decimal import Decimal
from .common import (
    ROOT,
    OLD,
    OUT as STAGE2A,
    ROSTER_SHA,
    digest,
    digest_bytes,
    read,
    wire,
    tokenizer,
    deps,
)
from ..data import guarded, bound_file, FORBIDDEN
from ..stage1.protocol import MODEL, catalog, resolve_slots
from .review_protocol import ARMS, CAPS, row, parse_output

OUT = ROOT / "local/fulltext-ruler-stage2b"
HISTORY = ROOT / "local/fulltext-ruler-stage1b"
CARDS_SHA = "3019202a249af9b59564afe4f4999fd4a67ee6170bcf06f8a64fddb01b24692b"
OLD_SUMMARY_SHA = "ddc785a6f9bb7dbfcbb106fd6ba95ba1087636744d0bd3040587cffb24a9fe68"
MAX_BYTES = 140_000_000


def protect():
    def hook(event, args):
        if (
            event
            not in {
                "open",
                "os.listdir",
                "os.scandir",
                "os.remove",
                "os.rename",
                "os.mkdir",
                "os.rmdir",
                "os.link",
                "os.symlink",
                "os.chmod",
                "os.utime",
            }
            or not args
        ):
            return
        write = event not in {"open", "os.listdir", "os.scandir"} or (
            event == "open"
            and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        )
        for arg in args[:2] if event in {"os.rename", "os.link", "os.symlink"} else args[:1]:
            if not isinstance(arg, (str, bytes)):
                continue
            path = Path(os.path.abspath(os.fsdecode(arg)))
            if any(path.is_relative_to(x) for x in (*FORBIDDEN, ROOT / "publication_review")) or (
                write and any(path.is_relative_to(x) for x in (OLD, HISTORY, STAGE2A))
            ):
                raise PermissionError("protected archive or sealed asset")

    sys.addaudithook(hook)


def output(name):
    p = guarded(OUT / name)
    if not p.is_relative_to(OUT) or ".." in Path(name).parts:
        raise ValueError("outside Stage 2B")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def save_bytes(name, data):
    p = output(name)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(data)
        tmp = f.name
    os.replace(tmp, p)
    return p


def save(name, v):
    return save_bytes(
        name, (json.dumps(v, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    )


def roster():
    data = read(bound_file(OLD, "cohorts.lock.json", ROSTER_SHA))["papers"]
    cards = read(bound_file(STAGE2A, "cards_v2.json", CARDS_SHA))
    if (
        set(cards) != {p["blind_id"] for p in data}
        or Counter(p["cohort"] for p in data) != {"main": 100, "pdf": 17}
        or sum(p["stability"] for p in data) != 40
        or any(p["stability"] and p["cohort"] != "main" for p in data)
        or sum(not v for v in cards.values()) != 10
        or sum(map(len, cards.values())) != 340
    ):
        raise ValueError("unbound cohort/cards")
    return data, cards


def original_text(body):
    return "".join(
        c["text"]
        for m in body.get("output", [])
        if m.get("type") == "message"
        for c in m["content"]
        if c.get("type") == "output_text"
    )


def history():
    summary = read(bound_file(HISTORY, "summary.json", OLD_SUMMARY_SHA))
    manifest = read(bound_file(HISTORY, "request-manifest.json", summary["manifest_sha256"]))
    bill = read(
        bound_file(
            HISTORY,
            "billing-reconciliation.json",
            summary["file_sha256"]["billing-reconciliation.json"],
        )
    )
    bound_file(HISTORY, "evaluation.json", summary["file_sha256"]["evaluation.json"])
    old_jobs = {v["job_id"] for k, v in bill["per_request"].items() if "-claims-" in k}
    raw = {}
    for p in (HISTORY / "receipts/transport").glob("*/state.json"):
        state = read(p)
        if state["job_id"] not in old_jobs:
            continue
        if state["input_sha"] != p.parent.name or state["status"] != "completed":
            raise ValueError("unbound historical source job")
        for rec in read(p.parent / "output.json"):
            k = rec["custom_id"]
            if "-claims-" not in k:
                continue
            if k in raw:
                raise ValueError("duplicate historical claim receipt")
            raw[k] = (state["job_id"], rec)
    if len(raw) != 157:
        raise ValueError("missing original claim replies")
    return manifest, bill, raw


def claim_proof(k, rep, packet, paper, manifest, bill, raw):
    cid = f"{k}-claims-{rep}"
    m = manifest[cid]
    path = HISTORY / "receipts" / (cid + ".json")
    rec = read(path)
    sent = gzip.decompress(guarded(HISTORY / m["path"]).read_bytes())
    fp = digest_bytes(sent)
    req = json.loads(sent)
    c = catalog(packet["intro"])
    job, record = raw[cid]
    body = record["response"]["body"]
    txt = original_text(body)
    if (
        not (fp == rec["sent_sha256"] == rec["template_sha256"] == m["sha256"])
        or req["custom_id"] != cid
        or rec["fingerprint"] != cid
        or job != rec["job_id"]
        or job != bill["per_request"][cid]["job_id"]
        or rec["response_id"] != body["id"]
        or not body["id"]
        or rec["route"] != "Batch"
        or record["response"]["status_code"] != 200
        or not (req["body"]["model"] == rec["model"] == body["model"] == MODEL)
        or not (rec["status"] == body["status"] == "completed")
        or m["source_packet_sha256"] != paper["packet_sha256"]
        or parse_output(txt) != rec["answer"]
        or json.loads(req["body"]["input"][1]["content"][1]["text"]) != c
    ):
        raise ValueError("unbound historical claims " + cid)
    slots = resolve_slots(rec["answer"], c)
    if not slots:
        raise ValueError("upstream claim abstention " + cid)
    return {
        "id": cid,
        "response_id": body["id"],
        "job_id": job,
        "request_sha256": fp,
        "receipt_sha256": digest(path),
        "original_text_sha256": digest_bytes(txt.encode()),
        "catalog_sha256": digest_bytes(wire(c).encode()),
        "slots": slots,
    }


def canary_order(p):
    return digest_bytes(("stage2b-canary-01|" + p["blind_id"]).encode())


def choose_canary(papers, cards):
    main = sorted((p for p in papers if p["cohort"] == "main"), key=canary_order)
    chosen = [next(p for p in main if not cards[p["blind_id"]])] + [
        p for p in main if cards[p["blind_id"]]
    ][:4]
    return [p["blind_id"] + "-" + arm + "-r1" for p in chosen for arm in ARMS]


def groups(manifest, canary):
    result = {"canary": list(canary)}
    rest = sorted(set(manifest) - set(canary))
    current = []
    size = 0
    for cid in rest:
        n = manifest[cid]["bytes"]
        if n > MAX_BYTES:
            raise ValueError("single request larger than chunk")
        if current and n + size > MAX_BYTES:
            result[f"main-{len(result):02}"] = current
            current = []
            size = 0
        current.append(cid)
        size += n
    if current:
        result[f"main-{len(result):02}"] = current
    if sum(manifest[k]["bytes"] for k in canary) > MAX_BYTES:
        raise ValueError("canary exceeds chunk limit")
    return result


def load_wire(m):
    raw = gzip.decompress(output(m["path"]).read_bytes())
    if len(raw) != m["bytes"] or digest_bytes(raw) != m["sha256"]:
        raise ValueError("changed request bytes")
    return raw


def text_count(body, enc):
    projection = dict(body)
    projection["input"] = [
        dict(
            msg,
            content=[{k: v for k, v in part.items() if k != "image_url"} for part in msg["content"]],
        )
        if isinstance(msg["content"], list)
        else msg
        for msg in body["input"]
    ]
    return len(enc.encode_ordinary(wire(projection)))


def historical_material(packet, m):
    raw = gzip.decompress(guarded(HISTORY / m["path"]).read_bytes())
    if digest_bytes(raw) != m["sha256"]:
        raise ValueError("unbound original multimodal request")
    parts = json.loads(raw)["body"]["input"][1]["content"][2:]
    expected = "\n\n".join("[" + b["id"] + "] " + b["text"] for b in packet["blocks"])
    figures = [(b["id"], f) for b in packet["blocks"] for f in b["figures"]]
    if parts[0] != {"type": "input_text", "text": expected} or len(parts) != 1 + 2 * len(figures):
        raise ValueError("original body or image count changed")
    for i, (bid, figure) in enumerate(figures):
        label, image = parts[1 + 2 * i : 3 + 2 * i]
        prefix = "data:image/jpeg;base64,"
        if (
            label["text"] != "Original figure/page from [" + bid + "]"
            or image["type"] != "input_image"
            or image["detail"] != "high"
            or not image["image_url"].startswith(prefix)
            or digest_bytes(base64.b64decode(image["image_url"][len(prefix) :], validate=True))
            != figure["sha256"]
        ):
            raise ValueError("unbound original image")
    return parts, [f["size"] for _, f in figures]


def plan():
    if output("preflight.json").is_file() or (OUT / "jobs").is_dir():
        raise ValueError("a counted or paid plan already exists")
    deps()
    enc = tokenizer()
    papers, cards = roster()
    hist, bill, raw_claims = history()
    proofs = {}
    out = {}
    for p in papers:
        k = p["blind_id"]
        packet = read(bound_file(OLD, "packets/" + k + ".json", p["packet_sha256"]))
        parts, sizes = historical_material(packet, hist[k + "-B-r1"])
        cat = catalog(packet["intro"])
        for rep in ("r1", "r2") if p["stability"] else ("r1",):
            proof = claim_proof(k, rep, packet, p, hist, bill, raw_claims)
            proofs[proof["id"]] = proof
            for arm in ARMS:
                r = row(k, arm, rep, cat, proof["slots"], parts, cards[k])
                cid = r["custom_id"]
                raw = (wire(r) + "\n").encode()
                name = "requests/" + cid + ".json.gz"
                save_bytes(name, gzip.compress(raw, compresslevel=1, mtime=0))
                out[cid] = {
                    "arm": arm,
                    "rep": rep,
                    "blind_id": k,
                    "claims": proof["id"],
                    "receipt_sha256": proof["receipt_sha256"],
                    "packet_sha256": p["packet_sha256"],
                    "cards": len(cards[k]) if arm == "D2" else 0,
                    "n_images": len(sizes),
                    "path": name,
                    "bytes": len(raw),
                    "sha256": digest_bytes(raw),
                    "local_text_o200k": text_count(r["body"], enc),
                    "output_cap": CAPS[arm],
                }
    if len(proofs) != 157 or len(out) != 314 or len({v["response_id"] for v in proofs.values()}) != 157:
        raise ValueError("bad plan counts")
    save("claims-bindings.json", proofs)
    save("request-manifest.json", out)
    batches = groups(out, choose_canary(papers, cards))
    # Use measured inputs and outputs of the same Stage 1B arm/rep for an offline cost estimate.
    ref = [bill["per_request"][cid.replace("-B2-", "-B-").replace("-D2-", "-D-")] for cid in out]
    dry = {
        "requests": len(out),
        "cohort_sha256": ROSTER_SHA,
        "cards_sha256": CARDS_SHA,
        "claims_sha256": digest(output("claims-bindings.json")),
        "manifest_sha256": digest(output("request-manifest.json")),
        "groups": batches,
        "group_bytes": {g: sum(out[x]["bytes"] for x in ids) for g, ids in batches.items()},
        "local_text_o200k": sum(x["local_text_o200k"] for x in out.values()),
        "image_instances": sum(x["n_images"] for x in out.values()),
        "historical_same_arm_cost_usd": str(sum(Decimal(v["usd"]) for v in ref)),
        "reserve_policy": "all 314 official counts at 1.25/M plus all capped outputs at 5/M; strict <32; >272000 input blocked",
        "canary_policy": {
            "scope": "per_arm",
            "any_major_strictly_below": 0.80,
            "block_exact_at_least": 0.95,
            "incomplete": 0,
            "raw_order_violations": 0,
            "illegal_prior_ids": 0,
            "zero_card_d2_scored": True,
        },
    }
    save("dry-run.json", dry)
    print("planned", len(out), "verified claims", len(proofs), "chunks", dry["group_bytes"], flush=True)
