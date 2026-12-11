"""Frozen requests, source/evidence validation and a conservative Batch reservation."""

import os
from decimal import Decimal
from functools import lru_cache
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from evaluation.revision_pilot.run_regrade import evidence_pack, frozen_request
from publication_review import batch
from publication_review.model import Evidence, canonical, sha
from publication_review.reader import BATCH_LONG, Unavailable, receipt, request_for
from publication_review.review import intro_result
from publication_review.storage import digest

from .cohorts import CCF_TYPES, HERE, ROOT, WORK

CAP = Decimal(50)
RUNS = {"screen": ("r1", "r2", "r3"), "ccf_dev": ("r1", "r2")}
JUDGES = ("e1_j1", "e2_j1", "e1_j2", "e2_j2")
DIMS = ("advance", "mechanism", "support", "leverage")
REASONS = ("recognized", "unusable", "citation_or_schema_fail", "api_error")
VOCAB_FILE = "fb374d419588a4632f3f557e76b4b70aebbca790"
VOCAB_SHA = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"


def code_hashes():
    files = list(HERE.glob("*.py")) + [CCF_TYPES, HERE / "README.md"]
    files += [
        ROOT / "evaluation/revision_pilot" / n for n in ("run_regrade.py", "methods.py")
    ]
    files += [
        ROOT / "publication_review" / n
        for n in (
            "source.py",
            "model.py",
            "rubric.py",
            "review.py",
            "reader.py",
            "batch.py",
            "standards/v1/rubric.md",
            "standards/v1/scoring.json",
            "standards/v1/reference_profiles.json",
        )
    ]
    files += [ROOT / "evaluation/calibration/study.py"]
    return {
        p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
        for p in files
        if not p.name.startswith("test_")
    }


@lru_cache(maxsize=2)
def encoder(directory):
    # Verify before asking tiktoken for its encoding, so it cannot download a vocabulary.
    import tiktoken

    if digest((directory / VOCAB_FILE).read_bytes()) != VOCAB_SHA:
        raise ValueError("离线计费词表指纹不符")
    os.environ["TIKTOKEN_CACHE_DIR"] = str(directory.resolve())
    return tiktoken.get_encoding("o200k_base")


def price(body, directory, pending_evidence=False):
    wire = batch._json(body)
    approximate = len(encoder(directory).encode(wire, disallowed_special=())) + 32
    # Pending packages come from a bounded first response. The provisional allowance
    # is replaced by the byte bound of each actual serialized body before judge submission.
    expected_in = approximate + (280 if pending_evidence else 0)
    hard_in = (
        len(wire.encode())
        + 512
        + (body["max_output_tokens"] + 512 if pending_evidence else 0)
    )
    typical = batch.BATCH if expected_in <= 272000 else BATCH_LONG
    worst = batch.BATCH if hard_in <= 272000 else BATCH_LONG
    expected = (expected_in * typical.input + 1200 * typical.output) / 1_000_000
    reserve = (
        hard_in * max(worst.input, worst.cached_input, worst.cache_write)
        + body["max_output_tokens"] * worst.output
    ) / 1_000_000
    return {
        "estimated_usd": str(expected),
        "reserve_usd": str(reserve),
        "estimated_input_tokens": expected_in,
        "reserve_input_tokens": hard_in,
        "max_output_tokens": body["max_output_tokens"],
    }


def custom(study, p, slot):
    return f"ra-{study[:16]}-{p['corpus']}-{sha(p['id'])[:16]}-{slot}"


def group(p, slot):
    return p["corpus"] + "-" + slot if slot.startswith("r") else "regrade-" + slot[-2:]


def make_row(study, p, slot, pack=None):
    if slot.startswith("r"):
        req = request_for("v1", {"introduction": p["blocks"]})
    else:
        req = frozen_request(p, pack if pack is not None else {})
    return {**req, "custom_id": custom(study, p, slot)}


def registration(papers, subset, directory=None):
    directory = directory or WORK / "tokenizer"
    hashes = code_hashes()
    roster = [
        {k: v for k, v in p.items() if k not in ("blocks", "text", "joined_tails")}
        for p in papers
    ]
    study = sha(canonical([roster, subset, hashes, str(CAP)]))
    slots = []
    for p in papers:
        for slot in (
            *RUNS[p["corpus"]],
            *(JUDGES if p["corpus"] == "screen" and p["id"] in subset else ()),
        ):
            pending = slot in JUDGES
            req = make_row(study, p, slot)
            slots.append(
                {
                    "corpus": p["corpus"],
                    "paper_id": p["id"],
                    "slot": slot,
                    "custom_id": req["custom_id"],
                    "batch": group(p, slot),
                    "pending_evidence": pending,
                    "body_sha256": None if pending else sha(canonical(req["body"])),
                    **price(req["body"], directory, pending),
                }
            )
    if len({s["custom_id"] for s in slots}) != len(slots):
        raise ValueError("重复请求槽位")
    return {
        "study_id": study,
        "cap_usd": str(CAP),
        "model": batch.MODEL,
        "effort": "medium",
        "channel": "Batch",
        "protocol_sha256": hashes,
        "roster": roster,
        "subset": subset,
        "slots": slots,
    }


def check_single(p, answer):
    source = SimpleNamespace(
        intro=p["blocks"],
        intro_text=p["text"],
        joined_tails=p["joined_tails"],
        paper_type="unknown",
    )
    result = intro_result(source, source.intro, answer, Evidence())
    return {
        "total": result["total"],
        "dims": [result["items"][d]["score"] for d in DIMS],
        "pack": evidence_pack(answer),
        "paper_type": answer["paper_type"],
        "listed_order_tiebreak": answer["listed_order_tiebreak"],
    }


def validate(p, slot, row, record, selection=None):
    output = {
        "corpus": p["corpus"],
        "paper_id": p["id"],
        "slot": slot,
        "custom_id": row["custom_id"],
        "response_id": record.get("response_id"),
        "billing": receipt("reliability", record, "batch"),
    }

    def fail(reason, detail, redaction=False):
        return {**output, "status": reason, "detail": detail, "redaction": redaction}

    if (
        record["fingerprint"] != row["custom_id"]
        or record["status"] == "provider_failure"
        or not isinstance(record.get("response_id"), str)
        or not record["response_id"].strip()
        or record.get("model") != batch.MODEL
        or record.get("usage") is None
    ):
        return fail("api_error", record["status"])
    if record["status"] != "completed":
        return fail(
            "citation_or_schema_fail"
            if record["status"] == "invalid_answer"
            else "api_error",
            record["status"],
        )
    answer = record["answer"]
    if not Draft202012Validator(row["body"]["text"]["format"]["schema"]).is_valid(
        answer
    ):
        return fail("citation_or_schema_fail", "输出未通过严格 Schema")
    if answer["recognized"] or answer["unusable"]:
        return fail(
            "recognized" if answer["recognized"] else "unusable",
            answer["exclusion_reason_zh"],
        )
    if selection is not None:
        pack = selection["pack"]
        answer = {
            **answer,
            "main_claim_zh": pack["main_claim_zh"],
            "support_roles": pack["support_roles"],
            "paper_type": selection["paper_type"],
            "listed_order_tiebreak": selection["listed_order_tiebreak"],
            "judgments": {
                d: {**answer["judgments"][d], "excerpt_ids": pack["excerpt_ids"][d]}
                for d in DIMS
            },
        }
    try:
        return {**output, "status": "valid", **check_single(p, answer)}
    except (ValueError, Unavailable, KeyError, IndexError, TypeError) as exc:
        return fail("citation_or_schema_fail", str(exc), "脱敏替换符" in str(exc))


def reject_duplicate_responses(results):
    groups = {}
    for rec in results.values():
        if isinstance(rec.get("response_id"), str) and rec["response_id"].strip():
            groups.setdefault(
                (rec["corpus"], rec["paper_id"], rec["response_id"]), []
            ).append(rec)
    for records in groups.values():
        if len(records) > 1:
            for rec in records:
                for k in (
                    "total",
                    "dims",
                    "pack",
                    "listed_order_tiebreak",
                    "paper_type",
                ):
                    rec.pop(k, None)
                rec.update(
                    status="api_error",
                    detail="同篇不同槽位复用 response_id",
                    redaction=False,
                )
    by_paper = {
        (r["corpus"], r["paper_id"], r["slot"]): r
        for r in results.values()
        if "slot" in r
    }
    for rec in by_paper.values():
        slot = rec["slot"]
        if slot in JUDGES and rec["status"] == "valid":
            parent = by_paper.get((rec["corpus"], rec["paper_id"], "r" + slot[1]))
            if parent is None or parent["status"] != "valid":
                for k in (
                    "total",
                    "dims",
                    "pack",
                    "listed_order_tiebreak",
                    "paper_type",
                ):
                    rec.pop(k, None)
                rec.update(
                    status="dependency_missing",
                    detail="原取证回执验证失败",
                    redaction=False,
                )
