"""Audit the frozen V1's order-sensitive generation rule using original provider text."""

from collections import Counter
import json
from .common import RUN, read, write
from .protocol import MODEL


def schema_order(v, s):
    if isinstance(v, dict):
        props = s["properties"]
        if set(v) != set(props):
            raise ValueError("incorrect V1 object keys")
        return {k: schema_order(v[k], props[k]) for k in s["required"]}
    if isinstance(v, list):
        return [schema_order(x, s["items"]) for x in v]
    return v


def v1_outputs(directory, ids):
    """Normalized JSON files sort keys. Verify generation order from the raw output_text string."""
    out = {}
    expected = set(ids)
    for state in (directory / "transport").glob("*/state.json"):
        job = read(state)
        if not job.get("output") or not state.with_name("output.json").is_file():
            continue
        for rec in read(state.with_name("output.json")):
            cid = rec["custom_id"]
            if cid not in expected:
                continue
            body = (rec.get("response") or {}).get("body") or {}
            if body.get("status") != "completed" or body.get("model") != MODEL:
                continue
            lines = [
                s["text"]
                for m in body["output"]
                if m["type"] == "message"
                for s in m["content"]
                if s["type"] == "output_text"
            ]
            if not lines:
                continue
            if cid in out:
                raise ValueError("duplicate V1 provider output")
            out[cid] = {
                "answer": json.loads("".join(lines)),
                "response_id": body["id"],
                "job_id": job["job_id"],
            }
    return out


def judge(row, record, sent):
    from scripts.reviewer_criteria import strong_gate
    from .evaluation import v1_source
    from jsonschema import Draft202012Validator

    answer = sent["answer"]
    if (
        sent["response_id"] != record["response_id"]
        or sent["job_id"] != record["job_id"]
        or answer != record["answer"]
    ):
        raise ValueError("V1 provider text differs from bound response")
    contract = row["body"]["text"]["format"]["schema"]
    Draft202012Validator(contract).validate(answer)
    wanted = strong_gate.numbered_schema()
    if contract != wanted:
        raise ValueError("V1 scoring contract changed")
    intro = v1_source(row)
    converted, strict = strong_gate.numbered_judgment(intro, answer)
    _, normalized = strong_gate.numbered_judgment(intro, schema_order(answer, wanted))
    detail = strong_gate.formal.assess({"body": intro}, converted)
    prior_first = list(answer).index("reservations_zh") < list(answer).index("judgments")
    item_fields = tuple(wanted["properties"]["judgments"]["properties"]["advance"]["required"])
    items_ordered = all(tuple(v) == item_fields for v in answer["judgments"].values())
    result = {
        "schema_valid": True,
        "reservations_before_judgments": prior_first,
        "item_order_valid": items_ordered,
        "strict_valid": strict["valid"],
        "order_normalized_valid": normalized["valid"],
        "quote_ok": strict["quote_ok"],
        "indices_ok": strict["indices_ok"],
        "format_ok": strict["format_ok"],
        "role_indices_ok": detail["role_indices_ok"],
        "half_note_ok": all(detail["half_note_ok"].values()),
        "recognized": answer["recognized"],
        "unusable": answer["unusable"],
        "strict_score": strict["score"],
        "order_normalized_score": normalized["score"],
    }
    if answer["recognized"]:
        state = "recognized"
    elif answer["unusable"]:
        state = "unreadable"
    elif strict["valid"]:
        state = "scored"
    elif not (prior_first and items_ordered):
        state = "invalid_v1_generation_order"
    elif not (strict["quote_ok"] and strict["indices_ok"]):
        state = "invalid_v1_citations"
    else:
        state = "invalid_v1_format"
    return state, result


def audit(directory=None):
    from .dispatch import payload

    manifest = read(RUN / "request-manifest.json")
    ids = [k for k, m in manifest.items() if m["arm"] == "V1"]
    directory = RUN / "receipts" if directory is None else directory
    original = v1_outputs(directory, [k for k in ids if (directory / (k + ".json")).is_file()])
    det = {}
    for cid, source in original.items():
        state, row = judge(payload(manifest[cid]), read(directory / (cid + ".json")), source)
        det[cid] = row | {"state": state}
    fields = (
        "schema_valid",
        "reservations_before_judgments",
        "item_order_valid",
        "strict_valid",
        "order_normalized_valid",
        "quote_ok",
        "indices_ok",
        "format_ok",
        "role_indices_ok",
        "half_note_ok",
        "recognized",
        "unusable",
    )
    result = {
        "expected": len(ids),
        "available": len(det),
        "original_states": dict(Counter(v["state"] for v in det.values())),
        "checks": {f: sum(bool(v[f]) for v in det.values()) for f in fields},
        "originals": det,
        "interpretation": "Parsing or reordering a saved answer cannot restore the original generation order. Order-normalized scores are a separately labelled sensitivity.",
    }
    write(RUN / "audit/v1-original-order.json", result)
    return result
