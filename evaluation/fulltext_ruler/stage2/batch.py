"""Separate, locked Stage 2A ledger. Only the two frozen Batch uploads can incur spend."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal as D
import fcntl
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import uuid

from .common import MODEL, ROOT, digest_bytes, output, papers, read, save, save_bytes, wire
from .protocol import QUERY_CAP, SELECT_CAP, SECOND_INPUT_CAP

LIMIT = D("4.0")
MILLION = D(1000000)
API = "https://api.openai.com/v1/"


def upper(i, o):
    if type(i) is not int or type(o) is not int or min(i, o) < 0:
        raise ValueError("invalid token accounting")
    return (
        D(i) * (D("2.50") if i > 272000 else D("1.25")) + o * (D("7.50") if i > 272000 else D("5"))
    ) / MILLION


def guard(q, s=None, n=117):
    if len(q) != n or (s is not None and len(s) != n):
        raise ValueError("incomplete exact counts")
    if any(type(v) is not int or v <= 0 for v in q + (s or [])):
        raise ValueError("missing verified input count")
    if s is not None and any(v > SECOND_INPUT_CAP for v in s):
        raise ValueError("second batch exceeded reserved input ceiling")
    cost = sum(upper(i, QUERY_CAP) for i in q) + sum(
        upper(i, SELECT_CAP) for i in (s if s is not None else [SECOND_INPUT_CAP] * n)
    )
    if cost >= LIMIT:
        raise ValueError("strict $4 budget fuse")
    return cost


def actual(usage):
    i, o = usage["input_tokens"], usage["output_tokens"]
    details = usage["input_tokens_details"]
    c, w = details["cached_tokens"], details.get("cache_write_tokens", 0)
    if not all(type(v) is int and v >= 0 for v in (i, o, c, w)) or c + w > i:
        raise ValueError("unreconciled usage")
    base, hit, write, out = map(
        D, ("2", ".10", "2.50", "7.50") if i > 272000 else ("1", ".05", "1.25", "5")
    )
    return ((i - c - w) * base + c * hit + w * write + o * out) / MILLION


def credential():
    val = os.environ.get("OPENAI_API_KEY")
    if not val:
        for line in (ROOT / ".env").read_text().splitlines():
            if line.startswith("OPENAI_API_KEY="):
                val = line.split("=", 1)[1].strip().strip("'\"")
                break
    if not val:
        raise ValueError("official OpenAI credential unavailable")
    return val


def http(method, path, data=None, *, ctype="application/json", extra=None, raw=False):
    allowed = ("responses/input_tokens", "files", "batches")
    if not (
        path in allowed
        or (
            method == "GET"
            and (
                path.startswith("files/") or path.startswith("batches/") or path.startswith("batches?")
            )
        )
    ):
        raise ValueError("unregistered service endpoint")
    hdr = {"Authorization": "Bearer " + credential(), "Content-Type": ctype, **(extra or {})}
    req = Request(API + path, data, headers=hdr, method=method)
    try:
        with urlopen(req, timeout=90) as r:
            b = r.read()
    except HTTPError as exc:
        # Do not log raw request or server echoes of anonymous manuscript material.
        try:
            err = json.loads(exc.read()).get("error", {})
            info = (err.get("type"), err.get("code"), err.get("param"))
        except (ValueError, AttributeError):
            info = ()
        raise RuntimeError(f"official HTTP {exc.code}: {info}") from None
    return b if raw else json.loads(b)


def rows(stage):
    path = output("requests/" + stage + ".jsonl")
    data = [json.loads(line) for line in path.read_bytes().splitlines()]
    expected = {p["blind_id"] + "-" + stage for p in papers()}
    if (
        len(data) != 117
        or {r["custom_id"] for r in data} != expected
        or any(
            r["url"] != "/v1/responses"
            or r["method"] != "POST"
            or set(r["body"]) != {"model", "store", "reasoning", "input", "text", "max_output_tokens"}
            or r["body"]["store"] is not False
            or r["body"]["model"] != MODEL
            or r["body"]["reasoning"] != {"effort": "medium"}
            or r["body"]["max_output_tokens"] != ({"query": QUERY_CAP, "select": SELECT_CAP}[stage])
            for r in data
        )
    ):
        raise ValueError("manifest mismatch")
    return data


def count_one(r, network):
    fp = digest_bytes(wire(r["body"]).encode())
    name = "billing/input-counts/" + fp + ".json"
    p = output(name)
    subset = {k: r["body"][k] for k in ("model", "input", "reasoning", "text")}
    if not p.exists():
        if not network:
            raise ValueError("server preflight missing")
        for n in range(5):
            try:
                result = http("POST", "responses/input_tokens", wire(subset).encode())
                break
            except (RuntimeError, URLError, TimeoutError) as exc:
                if (
                    n == 4
                    or isinstance(exc, RuntimeError)
                    and not any(v in str(exc) for v in ("429", "500", "502", "503", "504"))
                ):
                    raise
                time.sleep(2**n)
        if (
            result.get("object") != "response.input_tokens"
            or type(result.get("input_tokens")) is not int
            or result["input_tokens"] <= 0
        ):
            raise ValueError("invalid server count")
        save(name, {"sha256": fp, "endpoint": "responses/input_tokens", "receipt": result})
    saved = read(p)
    if saved["sha256"] != fp or saved["receipt"]["object"] != "response.input_tokens":
        raise ValueError("count not bound to request")
    return saved["receipt"]["input_tokens"]


def counts(stage, network=False):
    records = rows(stage)
    with ThreadPoolExecutor(5) as pool:
        ns = list(pool.map(lambda r: count_one(r, network), records))
    return dict(zip((r["custom_id"] for r in records), ns))


def preflight(stage):
    dry = read(output("dry-run/" + stage + ".json"))
    test = read(output("tests.json"))
    if dry["n"] != 117 or not test["passed"]:
        raise ValueError("dry run or unit test missing")
    q = counts("query", stage == "query")
    s = counts("select", True) if stage == "select" else None
    total = guard(list(q.values()), list(s.values()) if s else None)
    save(
        "billing/preflight-" + stage + ".json",
        {
            "stage": stage,
            "q": q,
            "s": s,
            "second_input_cap": SECOND_INPUT_CAP,
            "reserved_all_requests_usd": str(total),
            "strict_limit_usd": str(LIMIT),
        },
    )
    print(stage, "preflight", len(q), len(s or {}), str(total), flush=True)


@contextmanager
def lock():
    with output("billing/batch.lock").open("a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def recover_job(tag):
    after = None
    while True:
        query = {"limit": 100}
        if after:
            query["after"] = after
        res = http("GET", "batches?" + urlencode(query))
        found = [j for j in res["data"] if (j.get("metadata") or {}).get("stage2a_digest") == tag]
        if len(found) > 1:
            raise ValueError("duplicate provider job")
        if found:
            return found[0]
        if not res.get("has_more") or not res["data"]:
            return None
        after = res["data"][-1]["id"]


def submit(stage):
    with lock():
        record = read(output("billing/preflight-" + stage + ".json"))
        if not read(output("tests.json"))["passed"]:
            raise ValueError("tests required")
        if stage == "select" and not output("billing/usage-query.json").is_file():
            raise ValueError("first batch not reconciled")
        q = counts("query")
        s = counts("select") if stage == "select" else None
        total = guard(list(q.values()), list(s.values()) if s else None)
        if record["q"] != q or record["s"] != s or D(record["reserved_all_requests_usd"]) != total:
            raise ValueError("preflight binding changed")
        name = "billing/job-" + stage + ".json"
        p = output(name)
        contents = output("requests/" + stage + ".jsonl").read_bytes()
        fp = digest_bytes(contents)
        if read(output("dry-run/" + stage + ".json"))["sha256"] != fp:
            raise ValueError("changed dry-run manifest")
        state = read(p) if p.exists() else {"sha256": fp}
        if state["sha256"] != fp:
            raise ValueError("refused changed paid batch")
        if state.get("id"):
            return print("already submitted", stage, state["id"])
        if state.get("pending"):
            job = recover_job(fp)
            if job:
                state["id"] = job["id"]
                save(name, state)
                return
            raise ValueError("unresolved previous create intent; refusing duplicate paid upload")
        if not state.get("file_id"):
            boundary = uuid.uuid4().hex
            b = (
                (
                    "--"
                    + boundary
                    + '\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nbatch\r\n--'
                    + boundary
                    + '\r\nContent-Disposition: form-data; name="file"; filename="blind-'
                    + stage
                    + '.jsonl"\r\nContent-Type: application/jsonl\r\n\r\n'
                ).encode()
                + contents
                + ("\r\n--" + boundary + "--\r\n").encode()
            )
            state["file_id"] = http(
                "POST", "files", b, ctype="multipart/form-data; boundary=" + boundary
            )["id"]
            save(name, state)
        state["pending"] = True
        save(name, state)
        body = {
            "input_file_id": state["file_id"],
            "endpoint": "/v1/responses",
            "completion_window": "24h",
            "metadata": {"stage2a_digest": fp, "step": stage},
        }
        job = http("POST", "batches", wire(body).encode(), extra={"Idempotency-Key": "s2a-" + fp})
        state["id"] = job["id"]
        state["pending"] = False
        save(name, state)
        print(stage, job["id"], job["status"], flush=True)


def collect(stage):
    state = read(output("billing/job-" + stage + ".json"))
    job = http("GET", "batches/" + state["id"])
    save("billing/provider-" + stage + ".json", job)
    print(stage, job["status"], job.get("request_counts"), flush=True)
    if job["status"] not in ("completed", "failed", "expired", "cancelled"):
        return False
    lines = []
    for key in ("output_file_id", "error_file_id"):
        if job.get(key):
            path = output("billing/" + stage + "-" + key + ".jsonl")
            if not path.is_file():
                save_bytes(path, http("GET", "files/" + job[key] + "/content", raw=True))
            lines.extend(json.loads(l) for l in path.read_bytes().splitlines() if l)
    counts_by_id = counts(stage)
    if (
        len({x["custom_id"] for x in lines}) != len(lines)
        or not {x["custom_id"] for x in lines} <= counts_by_id.keys()
    ):
        raise ValueError("receipt identity mismatch")
    receipts = {}
    ledger = {}
    total = D(0)
    unknown = D(0)
    byid = {x["custom_id"]: x for x in lines}
    for k, i in counts_by_id.items():
        line = byid.get(k) or {}
        response = line.get("response") or {}
        body = response.get("body") or {}
        u = body.get("usage")
        cap = QUERY_CAP if stage == "query" else SELECT_CAP
        usd = actual(u) if u else None
        if usd is not None:
            if body.get("model") != MODEL or usd > upper(i, cap) or u["output_tokens"] > cap:
                raise ValueError("usage exceeds reserve")
            total += usd
        elif job.get("request_counts", {}).get("completed", 0) or job["status"] != "failed":
            unknown += upper(i, cap)
        status = body.get("status", "missing_or_service_error")
        ans = None
        if status == "completed":
            texts = [
                c["text"]
                for m in body.get("output", [])
                if m.get("type") == "message"
                for c in m.get("content", [])
                if c.get("type") == "output_text"
            ]
            try:
                ans = json.loads("".join(texts))
            except ValueError:
                status = "invalid_json"
        receipts[k] = {"status": status, "answer": ans}
        ledger[k] = {
            "provider_status": status,
            "input_tokens": u.get("input_tokens") if u else None,
            "output_tokens": u.get("output_tokens") if u else None,
            "usd": str(usd) if usd is not None else None,
            "reservation": str(upper(i, cap)),
        }
    save(
        "billing/usage-" + stage + ".json",
        {
            "stage": stage,
            "usd_from_usage": str(total),
            "unsettled_reservation": str(unknown),
            "per_request": ledger,
        },
    )
    save("receipts/" + stage + ".json", receipts)
    print("reconciled", len(lines), str(total), "outstanding reserve", str(unknown), flush=True)
    return True
