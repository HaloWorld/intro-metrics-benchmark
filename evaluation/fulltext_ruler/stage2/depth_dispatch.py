"""Exact-input budget gate and idempotent Batch transport for the frozen depth study."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal as D
import fcntl
import json
import time
from urllib.error import URLError
from urllib.parse import urlencode
import uuid

from ..data import bound_file
from ..stage1 import protocol as original
from .batch import actual, http
from .common import digest, digest_bytes, read, wire
from .depth_files import CAP, LIMIT, MAX_BYTES, OLD, choose, load_wire, path, put, roster, save
from .review_dispatch import fetch_get
from .review_files import original_text
from .review_protocol import parse_output


def upper(count):
    if type(count) is not int or not 0 < count <= 272000:
        raise ValueError("missing input count or unauthorized long-context price")
    return (D(count) * D("1.25") + CAP * D(5)) / 1000000


def guard(charges):
    vals = list(charges)
    if len(vals) != 157 or any(x <= 0 for x in vals) or sum(vals) >= LIMIT:
        raise ValueError("157 official counts and a total strictly below $18 required")
    return sum(vals)


def bindings():
    p = roster()
    dry = read(path("dry-run.json"))
    ms = read(path("request-manifest.json"))
    tests = read(path("tests.json"))
    if not tests["passed"] or tests["log_sha256"] != digest(path("tests.log")):
        raise ValueError("Stage 2C unit tests must pass")
    if dry["manifest_sha256"] != digest(path("request-manifest.json")) or dry[
        "claims_sha256"
    ] != digest(path("claims-bindings.json")):
        raise ValueError("modified frozen manifest or claims")
    from .review_files import groups

    if (
        dry["groups"] != groups(ms, choose(p))
        or len(ms) != 157
        or len({x for ids in dry["groups"].values() for x in ids}) != 157
    ):
        raise ValueError("overlap or wrong grouping")
    return dry, ms


def one_count(item, network):
    cid, m = item
    target = "counts/" + m["sha256"] + ".json"
    if not path(target).is_file():
        if not network:
            raise ValueError("missing official count")
        row = json.loads(load_wire(m))["body"]
        body = wire({k: row[k] for k in ("model", "reasoning", "input", "text")}).encode()
        for i in range(6):
            try:
                resp = http("POST", "responses/input_tokens", body)
                break
            except (URLError, TimeoutError, OSError, RuntimeError) as ex:
                if (
                    i == 5
                    or isinstance(ex, RuntimeError)
                    and not any(str(t) in str(ex) for t in (408, 429, 500, 502, 503, 504))
                ):
                    raise
                time.sleep(2**i)
        if resp.get("object") != "response.input_tokens":
            raise ValueError("invalid count response")
        upper(resp.get("input_tokens"))
        save(target, {"request_sha256": m["sha256"], "id": cid, "response": resp})
    rec = read(path(target))
    if (
        rec["request_sha256"] != m["sha256"]
        or rec["id"] != cid
        or rec["response"]["object"] != "response.input_tokens"
    ):
        raise ValueError("unbound count")
    n = rec["response"]["input_tokens"]
    return cid, {
        "input_tokens": n,
        "max_output_tokens": CAP,
        "reserved": str(upper(n)),
        "sha256": m["sha256"],
    }


def preflight(network=False):
    dry, ms = bindings()
    with ThreadPoolExecutor(5) as pool:
        counts = dict(pool.map(lambda it: one_count(it, network), ms.items()))
    charges = [D(x["reserved"]) for x in counts.values()]
    total = sum(charges)
    result = {
        "requests": len(counts),
        "input_tokens": sum(x["input_tokens"] for x in counts.values()),
        "capped_output_tokens": len(counts) * CAP,
        "ceiling_usd": str(total),
        "limit_usd": str(LIMIT),
        "pass": total < LIMIT,
        "manifest_sha256": dry["manifest_sha256"],
        "counts": counts,
    }
    dest = path("preflight.json")
    if dest.exists() and read(dest) != result:
        raise ValueError("changed official count ledger")
    if network:
        save("preflight.json", result)
    elif not dest.is_file():
        raise ValueError("free preflight not complete")
    guard(charges)
    return result


@contextmanager
def lock():
    with path("dispatch.lock").open("a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def recover(digest_):
    args = {"limit": 100}
    while True:
        page = fetch_get("batches?" + urlencode(args))
        matches = [
            b for b in page["data"] if (b.get("metadata") or {}).get("stage2c_digest") == digest_
        ]
        if len(matches) > 1:
            raise ValueError("duplicate remote batch")
        if matches:
            return matches[0]["id"]
        if not page["has_more"]:
            return None
        args["after"] = page["data"][-1]["id"]


def job(group, ids, ms):
    name = "jobs/" + group + "/state.json"
    binary = b"".join(load_wire(ms[k]) for k in ids)
    if len(binary) > MAX_BYTES or len(set(ids)) != len(ids):
        raise ValueError("invalid upload")
    fp = digest_bytes(binary)
    state = (
        read(path(name))
        if path(name).is_file()
        else {"group": group, "ids": ids, "sha256": fp, "bytes": len(binary)}
    )
    if state["ids"] != ids or state["sha256"] != fp:
        raise ValueError("job contents changed")
    if state.get("id"):
        return state
    if state.get("creating"):
        state["id"] = recover(fp)
        if not state["id"]:
            raise RuntimeError("ambiguous outstanding create; reconcile before any resubmission")
    else:
        if not state.get("file_id"):
            boundary = uuid.uuid4().hex
            header = (
                f'--{boundary}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nbatch\r\n--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fulltext2c-{group}.jsonl"\r\nContent-Type: application/jsonl\r\n\r\n'
            ).encode()
            state["file_id"] = http(
                "POST",
                "files",
                header + binary + ("\r\n--" + boundary + "--\r\n").encode(),
                ctype="multipart/form-data; boundary=" + boundary,
            )["id"]
            save(name, state)
        state["creating"] = True
        save(name, state)
        reply = http(
            "POST",
            "batches",
            wire(
                {
                    "input_file_id": state["file_id"],
                    "endpoint": "/v1/responses",
                    "completion_window": "24h",
                    "metadata": {"stage2c_digest": fp, "group": group},
                }
            ).encode(),
            extra={"Idempotency-Key": "stage2c-" + fp},
        )
        state["id"] = reply["id"]
    state["creating"] = False
    save(name, state)
    print("submitted", group, len(ids), state["id"], flush=True)
    return state


def collect(state, pre, ms):
    name = "jobs/" + state["group"] + "/"
    b = fetch_get("batches/" + state["id"])
    if (
        b["id"] != state["id"]
        or b["input_file_id"] != state["file_id"]
        or b["metadata"]["stage2c_digest"] != state["sha256"]
    ):
        raise ValueError("provider binding")
    save(name + "provider.json", b)
    if b["status"] not in {"completed", "failed", "expired", "cancelled"}:
        return False
    raw = {}
    for f in ("output_file_id", "error_file_id"):
        if not b.get(f):
            continue
        file = name + f + ".jsonl"
        if not path(file).exists():
            put(file, fetch_get("files/" + b[f] + "/content", raw=True))
        for line in path(file).read_bytes().splitlines():
            r = json.loads(line)
            cid = r["custom_id"]
            if cid not in state["ids"] or cid in raw:
                raise ValueError("unexpected or duplicate receipt")
            raw[cid] = r
    for cid in state["ids"]:
        m = ms[cid]
        r = raw.get(cid, {})
        resp = r.get("response") or {}
        body = resp.get("body") or {}
        u = body.get("usage")
        cost = actual(u) if u is not None else None
        count = pre["counts"][cid]
        if u and (
            u["output_tokens"] > CAP
            or u["input_tokens"] > 272000
            or cost > D(count["reserved"])
            or body["model"] != original.MODEL
            or body.get("reasoning", {}).get("effort") != "high"
            or body.get("max_output_tokens") != CAP
            or body.get("prompt_cache_key") != "fulltext2c-" + cid
        ):
            raise ValueError("unexpected billed configuration or uncovered charge")
        save(
            "receipts/" + cid + ".json",
            {
                "custom_id": cid,
                "sha256": m["sha256"],
                "job_id": state["id"],
                "response_id": body.get("id"),
                "transport": body.get("status", "failed_or_missing"),
                "http_status": resp.get("status_code"),
                "error": (body.get("error") or r.get("error") or {}).get("code"),
                "incomplete": body.get("incomplete_details"),
                "usd": str(cost) if cost is not None else None,
                "usage": u,
                "created_at": body.get("created_at"),
                "completed_at": body.get("completed_at"),
                "original_text": original_text(body),
            },
        )
    save(
        name + "settled.json",
        {"id": b["id"], "status": b["status"], "received": len(raw), "expected": len(state["ids"])},
    )
    print("collected", state["group"], b["status"], b["request_counts"], flush=True)
    return True


def assessment(rec, pkt):
    if rec["transport"] != "completed" or rec["http_status"] != 200:
        return rec["transport"], None, None
    try:
        answer = parse_output(rec["original_text"])
    except (ValueError, TypeError):
        return "invalid_json", None, None
    state = original.check_answer("B", answer, pkt, [])
    diag = original.citation_diagnostics("B", answer, pkt, []) if state == "scored" else None
    return state, answer.get("result") if state == "scored" else None, diag


def gate(rows):
    quotes = sum(r["quotes"] for r in rows)
    exact = sum(r["exact"] for r in rows)
    peak = max((r["output_tokens"] for r in rows if r["output_tokens"] is not None), default=None)
    clean = all(
        r["transport"] == "completed"
        and r["state"] in ("scored", "recognized", "insufficient", "unreadable")
        and r["output_tokens"] is not None
        for r in rows
    )
    return {
        "pass": bool(
            len(rows) == 5
            and clean
            and peak is not None
            and peak <= 8500
            and quotes
            and exact * 100 >= 95 * quotes
        ),
        "max_output_tokens": peak,
        "truncated": sum(r["transport"] == "incomplete" for r in rows),
        "valid_transport_schema": clean,
        "block_exact": exact,
        "quotes": quotes,
        "quote_rate": exact / quotes if quotes else None,
        "rows": rows,
    }


def canary_check(ids, ms):
    rows = []
    for cid in ids:
        m = ms[cid]
        rec = read(path("receipts/" + cid + ".json"))
        if rec["custom_id"] != cid or rec["sha256"] != m["sha256"]:
            raise ValueError("canary receipt mismatch")
        pkt = read(bound_file(OLD, "packets/" + m["blind_id"] + ".json", m["packet_sha256"]))
        state, _, diag = assessment(rec, pkt)
        q = diag["quotes"] if diag else []
        rows.append(
            {
                "id": cid,
                "state": state,
                "transport": rec["transport"],
                "output_tokens": (rec["usage"] or {}).get("output_tokens"),
                "quotes": len(q),
                "exact": sum(x["block_exact"] for x in q),
            }
        )
    result = gate(rows)
    save("canary.json", result)
    return result


def execute(mode):
    with lock():
        pre = preflight()
        dry, ms = bindings()
        groups = dry["groups"]
        if mode == "main" and (
            not path("jobs/canary/settled.json").exists()
            or not canary_check(groups["canary"], ms)["pass"]
        ):
            raise ValueError("canary failed: bulk submission blocked")

        def run(group):
            if path("jobs/" + group + "/settled.json").is_file():
                return
            state = job(group, groups[group], ms)
            while not collect(state, pre, ms):
                time.sleep(25)

        if mode == "canary":
            run(mode)
            g = canary_check(groups[mode], ms)
            print(
                "gate",
                g["pass"],
                "max",
                g["max_output_tokens"],
                "quotes",
                g["block_exact"],
                g["quotes"],
                flush=True,
            )
            return g["pass"]
        if mode != "main":
            raise ValueError("unknown paid action")
        # One immutable partition of the 157 reserved rows. No paid retries of terminal rows.
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(run, [k for k in groups if k != "canary"]))
        return True
