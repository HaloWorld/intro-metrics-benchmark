"""Attach the offline reading and the reconciled receipts to a finished audit."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from publication_review.model import canonical, sha
from publication_review.storage import dump, write_bytes

from ..cohorts import WORK, read
from ..report import render


def settlement(work, plan, summary):
    results = read(work / "results.json")
    lock = read(work / "results.lock.json")
    budget = read(work / "budget.json")
    if (
        lock["study_id"] != plan["study_id"]
        or summary["study_id"] != plan["study_id"]
        or budget != summary["budget"]
        or set(results) != {slot["custom_id"] for slot in plan["slots"]}
        or sha(canonical(results)) != lock["results_sha256"]
    ):
        raise ValueError("报告、账本或回执与本次封存不符")
    by_group = defaultdict(list)
    for slot in plan["slots"]:
        by_group[slot["batch"]].append(results[slot["custom_id"]])
    groups = {}
    ids = Counter()
    for name, records in by_group.items():
        sent = {r["custom_id"]: r for r in records if r["attempted"]}
        fee, unknown = Decimal(0), 0
        if sent:
            entry = budget["groups"][name]
            raw = read(work / "groups" / name / "receipts.json")
            if (
                entry["state"] != "retrieved"
                or entry["requests"] != len(sent)
                or set(raw) != set(sent)
                or sha(canonical(raw)) != entry["receipt_sha256"]
            ):
                raise ValueError(f"{name} 的回执与登记不符")
            for key, r in sent.items():
                if r.get("response_id") != raw[key].get("response_id"):
                    raise ValueError(f"{name} 的回执编号错配")
                if r.get("response_id"):
                    ids[r["response_id"]] += 1
                usd = r["billing"]["usd"]
                if usd is None:
                    unknown += 1
                else:
                    fee += Decimal(usd)
            if fee != Decimal(entry["known_usd"]) or unknown != entry["unknown_bills"]:
                raise ValueError(f"{name} 的逐条费用与账本不符")
        groups[name] = {
            "registered": len(records),
            "submitted": len(sent),
            "status_counts": dict(Counter(r["status"] for r in records)),
            "citation_redaction": sum(bool(r.get("redaction")) for r in records),
            "known_usd": str(fee),
            "unknown_bills": unknown,
        }
    known = sum(Decimal(g["known_usd"]) for g in groups.values())
    return {
        "groups": groups,
        "submitted": sum(g["submitted"] for g in groups.values()),
        "registered": len(plan["slots"]),
        "valid": sum(g["status_counts"].get("valid", 0) for g in groups.values()),
        "known_usd": str(known),
        "unknown_bills": sum(g["unknown_bills"] for g in groups.values()),
        "distinct_response_ids": len(ids),
        "repeated_response_ids": sum(count > 1 for count in ids.values()),
        "cap_usd": budget["cap_usd"],
    }


def finish(work):
    summary = read(work / "summary.json")
    if summary["stage"] != "stage1" or summary["claim_pairs_awaiting_semantic_review"]:
        raise ValueError("主试回执或主张复核尚未齐备")
    interpretation = read(work / "interpretation.json")
    lock = read(work / "results.lock.json")
    if interpretation["results_sha256"] != lock["results_sha256"]:
        raise ValueError("结论引用了另一批回执")
    if interpretation["semantic_review"]["ballot_sha256"] != sha(
        canonical(read(work / "claim-review.json"))
    ):
        raise ValueError("主张语义复核与报告引用的版本不符")
    plan = read(work / "request_plan.json")
    s = settlement(work, plan, summary)
    summary["execution"] = s
    summary["interpretation"] = interpretation
    title, _, tables = render(summary).partition("\n")
    preflight = summary["stage0"]
    totals = preflight["plan_totals"]
    scan = preflight["scan"]["all"]
    lines = [
        title,
        "",
        "## 结论",
        "",
        interpretation["decision_zh"],
        "",
        *[f"{i}. {v}" for i, v in enumerate(interpretation["findings_zh"], 1)],
        "",
        "## 执行与费用",
        "",
        f"Stage 0 核对 {preflight['verified']} 篇原文指纹。{scan['hit_papers']} 篇引言"
        f"含脱敏占位符（{scan['rate']:.2%}），均保留在研究内。全批预计 "
        f"US${Decimal(totals['estimated_usd']):.4f}，保守预留 "
        f"US${Decimal(totals['reserve_usd']):.4f}。",
        "",
        f"预登记 {s['registered']:,} 个评分或重判槽位，实际提交 {s['submitted']:,} 个，"
        f"通过核验 {s['valid']:,} 个。取得 {s['distinct_response_ids']:,} 个不同的回执编号，"
        f"重复编号 {s['repeated_response_ids']} 个。逐条回执合计 US${Decimal(s['known_usd']):.6f}，"
        f"金额未知 {s['unknown_bills']} 条，预算上限 US${s['cap_usd']}。",
        "",
        "| 独立批次 | 登记 | 实送 | 有效 | 缺测或跳过 | 其中脱敏引文失败 | 回执费用（美元） |",
        "|---|---:|---:|---:|---|---:|---:|",
    ]
    for name, g in s["groups"].items():
        counts = g["status_counts"]
        misses = "、".join(f"{k} {v}" for k, v in counts.items() if k != "valid") or "0"
        lines.append(
            f"| {name} | {g['registered']} | {g['submitted']} | {counts.get('valid', 0)} "
            f"| {misses} | {g['citation_redaction']} | {Decimal(g['known_usd']):.6f} |"
        )
    lines.extend(["", interpretation["method_zh"], "", tables.lstrip()])
    dump(work / "summary.json", summary)
    write_bytes(work / "report.md", "\n".join(lines).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    finish(parser.parse_args().work)
