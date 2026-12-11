import json
from collections import Counter
from pathlib import Path
from random import Random

from evaluation.reliability_audit.cohorts import read
from publication_review.model import canonical, sha
from publication_review.reader import request_for
from publication_review.storage import digest

from .checklist import HERE

ROOT = HERE.parents[1]
SOURCE = ROOT / "local/reliability-audit-v1"
WORK = ROOT / "local/rubric-v2-stage2a"
SEED = 20261210
QUOTAS = {
    "screen": {
        ("ICLR-2023", "Reject"): 16,
        ("ICLR-2023", "Accept"): 16,
        ("ICLR-2025", "Reject"): 4,
        ("ICLR-2025", "Accept"): 4,
    },
    "ccf_dev": {("CCF", tier): 5 for tier in ("A", "B", "C", "outside")},
}


def stratum(p):
    if p["corpus"] == "ccf_dev":
        return ("CCF", p["tier"])
    return (p["edition"], "Reject" if p["tier"] == "Reject" else "Accept")


def select(papers):
    rng = Random(SEED)
    chosen = []
    for corpus, quotas in QUOTAS.items():
        pools = {k: [] for k in quotas}
        for p in sorted(papers, key=lambda x: x["id"]):
            if p["corpus"] == corpus and stratum(p) in pools:
                pools[stratum(p)].append(p)
        for k, pool in pools.items():
            if len(pool) < quotas[k]:
                raise ValueError(f"{k} 样本不足")
            rng.shuffle(pool)
        type_total, carrier_total = Counter(), Counter()
        typed, carried = Counter(), Counter()
        remaining = quotas.copy()
        while any(remaining.values()):
            supply = Counter(
                p["type"] for k, pool in pools.items() if remaining[k] for p in pool
            )
            for k, pool in pools.items():
                if not remaining[k]:
                    continue
                idx = min(
                    range(len(pool)),
                    key=lambda i: (
                        type_total[pool[i]["type"]],
                        typed[k, pool[i]["type"]],
                        supply[pool[i]["type"]],
                        carried[k, pool[i]["carrier"]],
                        carrier_total[pool[i]["carrier"]],
                        i,
                    ),
                )
                p = pool.pop(idx)
                chosen.append(p)
                type_total[p["type"]] += 1
                typed[k, p["type"]] += 1
                carrier_total[p["carrier"]] += 1
                carried[k, p["carrier"]] += 1
                remaining[k] -= 1
    return sorted(chosen, key=lambda p: (p["corpus"], p["id"]))


def load_materials(source=SOURCE):
    # The audit lock authenticates the exact prepared texts and validated V1 receipts.
    # Read named Stage 1 artifacts only. Selection has no access to scores or missingness.
    lock = read(source / "results.lock.json")
    plan = read(source / "request_plan.json")
    blob = (source / "papers.json").read_bytes()
    if digest(blob) != lock["papers_sha256"] or plan["study_id"] != lock["study_id"]:
        raise ValueError("Stage 1 论文或研究指纹不符")
    population = json.loads(blob)
    chosen = select(population)
    roster = {(p["corpus"], p["id"]): p for p in plan["roster"]}
    if (
        len(population) != 320
        or len(roster) != 320
        or len(chosen) != 60
        or len({p["text_sha256"] for p in chosen}) != 60
    ):
        raise ValueError("论文数或独立引言数不符")
    fields = (
        "corpus",
        "id",
        "edition",
        "tier",
        "type",
        "carrier",
        "source_sha256",
        "text_sha256",
        "prepared_sha256",
        "blocks_sha256",
        "redaction_ids",
    )
    selected = []
    for p in chosen:
        meta = {k: p[k] for k in fields}
        original = roster[p["corpus"], p["id"]]
        if (
            any(meta[k] != original[k] for k in fields)
            or sha(p["text"]) != p["prepared_sha256"]
            or sha(canonical(list(p["blocks"].items()))) != p["blocks_sha256"]
        ):
            raise ValueError(f"{p['id']} 的编号块或原文指纹不符")
        selected.append({**meta, "blocks": p["blocks"]})
    results = read(source / "results.json")
    if sha(canonical(results)) != lock["results_sha256"]:
        raise ValueError("Stage 1 V1 回执指纹不符")
    slots = {(s["corpus"], s["paper_id"], s["slot"]): s for s in plan["slots"]}
    baseline = {}
    for p in selected:
        body = request_for("v1", {"introduction": p["blocks"]})["body"]
        body_hash = sha(canonical(body))
        for rnd in ("r1", "r2"):
            slot = slots[p["corpus"], p["id"], rnd]
            rec = results[slot["custom_id"]]
            if (
                body_hash != slot["body_sha256"]
                or any(
                    rec[k] != slot[k]
                    for k in ("custom_id", "corpus", "paper_id", "slot")
                )
                or rec.get("billing", {}).get("request_sha256") != slot["custom_id"]
            ):
                raise ValueError("Stage 1 V1 回执槽位错配")
            prior = {
                k: rec[k] for k in ("custom_id", "status", "response_id", "billing")
            }
            prior["redaction"] = rec.get("redaction", False)
            if rec["status"] == "valid":
                prior.update(total=rec["total"], dims=rec["dims"])
            baseline[f"{p['corpus']}/{p['id']}/{rnd}"] = prior
    return selected, baseline, lock


def protect_work(work):
    work = Path(work).resolve()
    if work == SOURCE or SOURCE in work.parents or work in SOURCE.parents:
        raise ValueError("输出目录与 Stage 1 资产重叠")
    return work
