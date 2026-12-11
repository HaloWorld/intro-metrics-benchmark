"""Reproducible token accounting; prices are decimal USD per million tokens."""

from decimal import Decimal
from math import ceil
from statistics import median
from .common import OUT, LOCAL, read, wire
from ..statistics import describe

LIMIT = Decimal("65")


def cost(n_in, n_out, *, cache_write=None, cached=0):
    from ..engineering import price_list

    if any(type(v) is not int or v < 0 for v in (n_in, n_out, cached)):
        raise ValueError("nonnegative token counts required")
    cache_write = n_in if cache_write is None else cache_write
    if not 0 <= cache_write <= n_in - cached:
        raise ValueError("invalid cache accounting")
    model = price_list()["Batch_long" if n_in > 272000 else "Batch"]
    rate = {k: Decimal(str(v)) for k, v in model.items()}
    return (
        (n_in - cache_write - cached) * rate["input"]
        + cache_write * rate["cache_write"]
        + cached * rate["cached_input"]
        + n_out * rate["output"]
    ) / 1_000_000


def enforce_limit(values):
    amounts = [Decimal(str(n)) for n in values]
    if any(not n.is_finite() or n < 0 for n in amounts):
        raise ValueError("invalid budget amount")
    total = sum(amounts, Decimal())
    if total >= LIMIT:
        raise ValueError("Stage 1B $65 budget fuse")
    return total


def text_projection(body):
    """Count every non-image response field, including roles and JSON schema, once."""
    projected = {**body, "input": []}
    for msg in body["input"]:
        content = msg["content"]
        if isinstance(content, list):
            content = [{k: v for k, v in part.items() if k != "image_url"} for part in content]
        projected["input"].append(dict(msg, content=content))
    return wire(projected)


def history_model(tokens):
    from scripts.reviewer_criteria.v3_screen.maintext_prompts import STAGES

    prompt, schema, limit = STAGES["black"]
    s = read(LOCAL / "fulltext-ruler-stage0/summary.json")
    ratios = []
    fits = []
    for k, usage in s["historical_scores"]["usage_per_blind_id"].items():
        pkt = read(LOCAL / "v3-maintext/packets" / (k + ".json"))
        blocks = pkt["blocks"]
        content = [
            {"type": "input_text", "text": "\n\n".join("[" + b["id"] + "] " + b["text"] for b in blocks)}
        ]
        patches = count = 0
        for b in blocks:
            for f in b["figures"]:
                w, h = f["size"]
                patches += ceil(w / 16) * ceil(h / 16)
                count += 1
                content.extend(
                    [
                        {"type": "input_text", "text": "Original figure/page from [" + b["id"] + "]"},
                        {"type": "input_image", "detail": "high"},
                    ]
                )
        body = {
            "model": "gpt-6.2-sol",
            "store": False,
            "reasoning": {"effort": "medium"},
            "input": [{"role": "developer", "content": prompt}, {"role": "user", "content": content}],
            "text": {
                "format": {"type": "json_schema", "strict": True, "name": "blind_black", "schema": schema}
            },
            "max_output_tokens": limit,
        }
        actual = usage["black"]["input_tokens"]
        txt = tokens(text_projection(body))
        if patches:
            ratios.append(max(0, actual - txt) / patches)
        fits.append((actual, txt, patches, count))
    # Twice the maximum observed positive residual, rounded UP to the next 0.05.
    # This is a planning allowance. Only a full, server-counted plan permits submission.
    reserve_rate = ceil(2 * max(ratios) * 20) / 20
    fits = [(a, t + ceil(p * reserve_rate) + 256 * n + 512) for a, t, p, n in fits]
    beyond = [a / b for a, b in fits if a > b]
    if beyond:
        raise ValueError("visual allowance below archived real inputs")
    return {
        "historical_receipts": len(fits),
        "with_images": len(ratios),
        "median_residual_per_16px_patch": median(ratios),
        "maximum_residual_per_16px_patch": max(ratios),
        "reserve_per_patch": reserve_rate,
        "reserve_per_image": 256,
        "reserve_per_request": 512,
        "residual_per_patch": describe(ratios),
        "historical_envelope_breaches": len(beyond),
        "max_historical_actual_to_envelope": max(a / b for a, b in fits),
    }


def quote_cost(body, sizes, tokens, hist, expected_output):
    exact = tokens(text_projection(body))
    content_tokens = 0
    for message in body["input"]:
        content = message["content"]
        if isinstance(content, str):
            content_tokens += tokens(content)
        else:
            content_tokens += sum(
                tokens(part["text"]) for part in content if part["type"] == "input_text"
            )
    schema_tokens = tokens(wire(body["text"]["format"]["schema"]))
    cnt = len(sizes)
    patches = sum(ceil(w / 16) * ceil(h / 16) for w, h in sizes)
    estimate = ceil(patches * hist["median_residual_per_16px_patch"])
    visual_upper = ceil(patches * hist["reserve_per_patch"]) + cnt * 256
    upper = exact + visual_upper + 512
    cap = body["max_output_tokens"]
    return {
        "text_o200k": exact,
        "literal_message_o200k": content_tokens,
        "schema_o200k": schema_tokens,
        "image_count": cnt,
        "patches_16": patches,
        "visual_expected": estimate,
        "visual_reserve": visual_upper,
        "framing_reserve": 512,
        "expected_output": expected_output,
        "max_output_tokens": cap,
        "expected_input": exact + estimate,
        "upper_input": upper,
        "expected_usd": str(cost(exact + estimate, expected_output)),
        "upper_usd": str(cost(upper, cap)),
        "one_patch_stress_usd": str(cost(exact + 512 + patches + cnt * 256, cap)),
    }
