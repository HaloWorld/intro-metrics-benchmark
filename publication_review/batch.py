"""Resumable OpenAI Batch transport used by the single-manuscript author reader."""

import fcntl
import json
import re
import time
from dataclasses import dataclass
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from jsonschema import Draft202012Validator
from scripts.reviewer_criteria.files import ROOT, digest, dump

DOTENV = ROOT / ".env"
ORIGIN = "https://api.openai.com/v1/"


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _project_key():
    values = []
    if DOTENV.is_file():
        for line in DOTENV.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "OPENAI_API_KEY":
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values.append(value)
    if len(values) != 1 or not values[0] or not all("!" <= c <= "~" for c in values[0]):
        raise RuntimeError("Set one OPENAI_API_KEY in the repository's .env")
    return values[0]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class ModelRates:
    """Standard text prices in USD per million tokens, including default-TTL writes."""

    model: str
    input: Decimal
    cached_input: Decimal
    cache_write: Decimal
    output: Decimal

    def __post_init__(self):
        for name in ("input", "cached_input", "cache_write", "output"):
            value = Decimal(str(getattr(self, name)))
            if not value.is_finite() or value < 0:
                raise ValueError("Expected a finite, nonnegative model rate")
            object.__setattr__(self, name, value)

    def cost(self, usage):
        cached = usage["cached_input_tokens"]
        writes = usage["cache_write_tokens"]
        ordinary = usage["input_tokens"] - cached - writes
        amount = (
            ordinary * self.input
            + cached * self.cached_input
            + writes * self.cache_write
        )
        return (amount + usage["output_tokens"] * self.output) / 1_000_000


def _usage(response):
    try:
        usage = response["usage"]
        details = usage["input_tokens_details"]
        counts = dict(
            input_tokens=usage["input_tokens"],
            cached_input_tokens=details["cached_tokens"],
            cache_write_tokens=details.get("cache_write_tokens", 0),
            output_tokens=usage["output_tokens"],
        )
    except (KeyError, TypeError, AttributeError):
        raise ValueError("Missing token usage") from None
    if any(type(n) is not int or n < 0 for n in counts.values()):
        raise ValueError("Invalid token usage")
    if (
        counts["cached_input_tokens"] + counts["cache_write_tokens"]
        > counts["input_tokens"]
    ):
        raise ValueError("Inconsistent input token counts")
    return counts


def _answer(response, validator):
    if response.get("status") != "completed":
        raise ValueError("Incomplete OpenAI answer")
    try:
        parts = []
        for item in response["output"]:
            if item["type"] == "reasoning":
                continue
            if item["type"] != "message" or item["role"] != "assistant":
                raise ValueError
            for block in item["content"]:
                if block["type"] != "output_text":
                    raise ValueError
                parts.append(block["text"])
        result = json.loads("".join(parts))
        if not validator.is_valid(result):
            raise ValueError
        _json(result)  # Reject non-JSON numeric constants accepted by Python's decoder.
        return result
    except (KeyError, TypeError, ValueError):
        raise ValueError("Refused or invalid structured answer") from None


MODEL = "gpt-6.2-sol"
BATCH = ModelRates(MODEL, "1", ".05", "1.25", "5")
TERMINAL = {"completed", "failed", "expired", "cancelled"}


def request(
    method,
    path,
    data=None,
    content_type="application/json",
    idempotency=None,
    raw=False,
):
    key = _project_key()
    if data and key.encode() in data:
        raise ValueError("Credential present in upload")
    req = Request(
        ORIGIN + path, data=data, method=method, headers={"Content-Type": content_type}
    )
    req.add_unredirected_header("Authorization", "Bearer " + key)
    if idempotency:
        req.add_header("Idempotency-Key", idempotency)
    try:
        with build_opener(_NoRedirect).open(req, timeout=150) as response:
            body = response.read()
    except HTTPError as exc:
        code = exc.code
        try:
            message = json.loads(exc.read()).get("error", {}).get("code")
        except (ValueError, AttributeError):
            message = None
        exc.close()
        label = (
            message
            if isinstance(message, str) and re.fullmatch(r"[a-z_]{1,45}", message)
            else "request"
        )
        raise RuntimeError(f"OpenAI HTTP {code} ({label})") from None
    except OSError:
        raise RuntimeError("OpenAI connection interrupted") from None
    if key.encode() in body:
        raise ValueError("Invalid provider response")
    return body if raw else json.loads(body)


def reconcile(tag):
    cursor = ""
    while True:
        page = request(
            "GET", "batches?limit=100" + ("&after=" + cursor if cursor else "")
        )
        found = [
            b for b in page["data"] if (b.get("metadata") or {}).get("input_sha") == tag
        ]
        if len(found) > 1:
            raise ValueError("Multiple jobs for the same immutable input")
        if found:
            return found[0]["id"]
        if not page.get("has_more"):
            return None
        cursor = page["last_id"]


def run(rows, cache):
    if not rows:
        return {}
    by_id = {r["custom_id"]: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate request fingerprint")
    encoded = b"".join(_json(by_id[k]).encode() + b"\n" for k in sorted(by_id))
    tag = digest(encoded)
    directory = cache / tag
    directory.mkdir(parents=True, exist_ok=True)
    state_path = directory / "state.json"
    with (directory / "lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = (
            json.loads(state_path.read_bytes())
            if state_path.exists()
            else {"input_sha": tag}
        )
        if state["input_sha"] != tag:
            raise ValueError("Changed batch input")
        if "file_id" not in state:
            boundary = uuid4().hex
            parts = (
                f'--{boundary}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nbatch\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{tag}.jsonl"\r\nContent-Type: application/jsonl\r\n\r\n'
            ).encode()
            result = request(
                "POST",
                "files",
                parts + encoded + f"\r\n--{boundary}--\r\n".encode(),
                "multipart/form-data; boundary=" + boundary,
                idempotency="upload-" + tag,
            )
            state["file_id"] = result["id"]
            dump(state_path, state)
        if "job_id" not in state:
            if state.get("creating"):
                existing = reconcile(tag)
                if existing:
                    state["job_id"] = existing
            if not state.get("job_id"):
                state["creating"] = True
                dump(state_path, state)
                result = request(
                    "POST",
                    "batches",
                    _json(
                        dict(
                            input_file_id=state["file_id"],
                            endpoint="/v1/responses",
                            completion_window="24h",
                            metadata={"input_sha": tag},
                        )
                    ).encode(),
                    idempotency="create-" + tag,
                )
                state["job_id"] = result["id"]
            dump(state_path, state)
        while state.get("status") not in TERMINAL:
            status = request("GET", "batches/" + state["job_id"])
            new_status = status["status"]
            counts = status.get("request_counts")
            if (new_status, counts) != (state.get("status"), state.get("counts")):
                print("OpenAI Batch", new_status, counts, flush=True)
            state.update(
                status=new_status,
                counts=counts,
                output=status.get("output_file_id"),
                errors=status.get("error_file_id"),
                validation_codes=[
                    e.get("code") for e in (status.get("errors") or {}).get("data", [])
                ],
            )
            dump(state_path, state)
            if new_status not in TERMINAL:
                time.sleep(30)
        records = {}
        for kind in ("output", "errors"):
            if not state.get(kind):
                continue
            local = directory / (kind + ".json")
            if local.exists():
                items = json.loads(local.read_bytes())
            else:
                content = request("GET", "files/" + state[kind] + "/content", raw=True)
                items = [
                    json.loads(line) for line in content.splitlines() if line.strip()
                ]
                dump(local, items)
            for item in items:
                k = item["custom_id"]
                if k not in by_id or k in records:
                    raise ValueError("Unmatched or duplicated batch response")
                wire = item.get("response") or {}
                body = wire.get("body") or {}
                receipt = dict(
                    fingerprint=k,
                    route="Batch",
                    model=body.get("model"),
                    response_id=body.get("id"),
                    usage=None,
                    cost_usd=None,
                    status="provider_failure",
                    answer=None,
                )
                if body.get("usage") is not None:
                    if body.get("model") != MODEL:
                        raise ValueError("Unexpected billed model")
                    usage = _usage(body)
                    receipt.update(usage=usage, cost_usd=str(BATCH.cost(usage)))
                if (
                    wire.get("status_code") == 200
                    and body.get("model") == MODEL
                    and receipt["usage"]
                ):
                    try:
                        receipt["answer"] = _answer(
                            body,
                            Draft202012Validator(
                                by_id[k]["body"]["text"]["format"]["schema"]
                            ),
                        )
                        receipt["status"] = "completed"
                    except ValueError:
                        receipt["status"] = "invalid_answer"
                records[k] = receipt
        if state["status"] != "completed" and not records:
            raise RuntimeError(
                "Batch "
                + state["status"]
                + " before results: "
                + str(state["validation_codes"])
            )
        for k in by_id.keys() - records.keys():
            records[k] = dict(
                fingerprint=k,
                route="Batch",
                model=None,
                response_id=None,
                usage=None,
                cost_usd=None,
                status="missing",
                answer=None,
            )
        return records
