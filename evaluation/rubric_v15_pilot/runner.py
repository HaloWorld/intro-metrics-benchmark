import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from filelock import FileLock

from evaluation.reliability_audit.cohorts import read, seal
from evaluation.reliability_audit.protocol import (
    VOCAB_FILE,
    VOCAB_SHA,
    price,
    reject_duplicate_responses,
    validate,
)
from evaluation.rubric_v2_pilot.runner import fetch
from publication_review import batch
from publication_review.model import canonical, sha
from publication_review.storage import digest, dump, write_bytes

from .protocol import HERE, ROOT, S2, WORK, make_request, materials, rubric_pair

CAP = Decimal(8)
ASSETS = (
    "rubric_v15.md",
    "protocol.py",
    "runner.py",
    "analysis.py",
    "models.py",
    "report.py",
    "README.md",
    "gates.json",
)
VERSIONS = ("V1", "V1.5")
SHARED = (
    "evaluation/reliability_audit/protocol.py",
    "evaluation/reliability_audit/cohorts.py",
    "evaluation/reliability_audit/statistics.py",
    "evaluation/revision_pilot/run_regrade.py",
    "evaluation/rubric_v2_pilot/analysis.py",
    "evaluation/rubric_v2_pilot/runner.py",
    "evaluation/rubric_v2_pilot/materials.py",
    "evaluation/eda_report/stats.py",
    "evaluation/eda_report/sections.py",
    "evaluation/eda_report/data.py",
    "evaluation/eda_report/__main__.py",
)


def preflight(work=WORK):
    if (
        work.resolve().is_relative_to((ROOT / "local").resolve())
        and work.resolve() != WORK.resolve()
    ):
        raise ValueError("研究产物仅能写入本批工作目录")
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    with FileLock(work / "prepare.lock"):
        papers, base, context, human, sources = materials()
        rubrics = rubric_pair()
        vocab = (S2 / "tokenizer" / VOCAB_FILE).read_bytes()
        if digest(vocab) != VOCAB_SHA:
            raise ValueError("离线词表指纹不符")
        target = work / "tokenizer" / VOCAB_FILE
        if not target.exists():
            write_bytes(target, vocab)
        if digest(target.read_bytes()) != VOCAB_SHA:
            raise ValueError("本批离线词表指纹不符")
        hashes = {a: digest((HERE / a).read_bytes()) for a in ASSETS}
        shared = {name: digest((ROOT / name).read_bytes()) for name in SHARED}
        study = sha(canonical(["Stage 2B-micro", str(CAP), sources, hashes, shared]))
        groups, slots = {}, []
        for rnd in ("r1", "r2"):
            name = "v15-" + rnd
            rows = []
            for p in papers:
                c, i = p["corpus"], p["id"]
                key = f"s2bm-{study[:16]}-{c}-{sha(i)[:16]}-{rnd}"
                row = make_request(
                    p["blocks"],
                    key,
                    rubrics,
                    context[f"{c}/{i}"]["v1_body_sha256"][rnd],
                )
                costs = price(row["body"], target.parent)
                slots.append(
                    {
                        "corpus": c,
                        "paper_id": i,
                        "round": rnd,
                        "custom_id": key,
                        "batch": name,
                        "body_sha256": sha(canonical(row["body"])),
                        **costs,
                    }
                )
                rows.append(row)
            groups[name] = rows
        if len({s["custom_id"] for s in slots}) != 120:
            raise ValueError("独立请求数不符")
        reserve = sum(Decimal(s["reserve_usd"]) for s in slots)
        plan = {
            "study_id": study,
            "model": batch.MODEL,
            "effort": "medium",
            "max_output_tokens": 4000,
            "cap_usd": str(CAP),
            "reserve_usd": str(reserve),
            "estimated_usd": str(sum(Decimal(s["estimated_usd"]) for s in slots)),
            "frozen_inputs": sources,
            "protocol_sha256": hashes,
            "shared_sha256": shared,
            "slots": slots,
            "verified_papers": len(papers),
            "human_papers": len(human),
            "rubric_original_sha256": sha(rubrics[0]),
            "rubric_v15_sha256": sha(rubrics[1]),
            "status": "ready" if reserve <= CAP else "halted_budget",
        }
        for n, obj in (
            ("papers", papers),
            ("v1", base),
            ("context", context),
            ("early_ratings", human),
            ("request_plan", plan),
        ):
            seal(work / (n + ".json"), obj)
        for n in ("papers.json", "v1.json"):
            if digest((work / n).read_bytes()) != sources["stage2a"][n]:
                raise ValueError(f"{n} 副本逐字节核对失败")
        with FileLock(work / "budget.lock"):
            lp = work / "budget.json"
            if not lp.exists():
                if (work / "batch-cache").exists() or (work / "groups").exists():
                    raise ValueError("账本缺失，已有批次须先对账")
                dump(lp, {"study_id": study, "cap_usd": str(CAP), "groups": {}})
            budget = read(lp)
            if budget["study_id"] != study or Decimal(budget["cap_usd"]) != CAP:
                raise ValueError("账本不属于本次研究")
        lines = [
            f"{s['batch']}  {s['custom_id']}  {s['body_sha256']}  预估 {s['estimated_usd']}  预留 {s['reserve_usd']}"
            for s in slots
        ]
        lines += [
            "",
            f"60 篇指纹匹配，120 个独立槽位。预计 US${plan['estimated_usd']}，保守预留 US${reserve}，上限 US${CAP}。{plan['status']}",
        ]
        write_bytes(work / "dry-run.txt", ("\n".join(lines) + "\n").encode())
        return plan, groups, papers, context


def reserve_all(work, plan, groups):
    with FileLock(work / "budget.lock"):
        ledger = read(work / "budget.json")
        if ledger["study_id"] != plan["study_id"] or Decimal(ledger["cap_usd"]) != CAP:
            raise ValueError("预留与本批身份不符")
        for name, rows in groups.items():
            tag = digest(
                b"".join(
                    batch._json(r).encode() + b"\n"
                    for r in sorted(rows, key=lambda r: r["custom_id"])
                )
            )
            amount = sum(
                Decimal(s["reserve_usd"]) for s in plan["slots"] if s["batch"] == name
            )
            e = ledger["groups"].setdefault(
                name,
                {
                    "requests": len(rows),
                    "input_sha": tag,
                    "reserve_usd": str(amount),
                    "committed_usd": str(amount),
                    "state": "reserved",
                },
            )
            if e["input_sha"] != tag or Decimal(e["reserve_usd"]) != amount:
                raise ValueError("批次或预留发生变化")
        if sum(Decimal(e["committed_usd"]) for e in ledger["groups"].values()) > CAP:
            raise ValueError("整批超出 US$8 预算")
        dump(work / "budget.json", ledger)


def retrieve(work, name, rows):
    for attempt in range(3):
        try:
            return fetch(work, name, rows)
        except RuntimeError as exc:
            entry = read(work / "budget.json")["groups"][name]
            state = work / "batch-cache" / name / entry["input_sha"] / "state.json"
            if (
                str(exc) != "OpenAI connection interrupted"
                or not state.exists()
                or not read(state).get("job_id")
                or attempt == 2
            ):
                raise
            time.sleep(5 * (attempt + 1))


def execute(work=WORK):
    plan, groups, papers, context = preflight(work)
    if plan["status"] != "ready":
        return plan
    by_paper = {(p["corpus"], p["id"]): p for p in papers}
    with FileLock(work / "submit.lock"):
        gate_path = work / "gate_registration.json"
        if not gate_path.exists():
            if read(work / "budget.json")["groups"]:
                raise ValueError("已有预留却缺少事前判线登记")
            gates = read(HERE / "gates.json")
            choice_path = work / "hotspot-choice.json"
            selected = (
                read(choice_path)["rule"]
                if choice_path.is_file()
                else gates["primary_hotspot_rule"]
            )
            if selected is not None and selected not in gates["hotspot_rules"]:
                raise ValueError("热点主口径不在预登记选项中")
            seal(
                gate_path,
                {
                    "study_id": plan["study_id"],
                    "primary": selected,
                    "rules": gates["hotspot_rules"],
                },
            )
        if read(gate_path)["study_id"] != plan["study_id"]:
            raise ValueError("热点判线与登记身份不同")
        reserve_all(work, plan, groups)
        raw = {}
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(retrieve, work, k, v) for k, v in groups.items()]
            for f in futures:
                raw.update(f.result())
        requests = {r["custom_id"]: r for rows in groups.values() for r in rows}
        results = {}
        for s in plan["slots"]:
            c, i, key = s["corpus"], s["paper_id"], s["custom_id"]
            p = {**by_paper[c, i], **context[f"{c}/{i}"]}
            results[key] = validate(p, s["round"], requests[key], raw[key])
        reject_duplicate_responses(results)
        seal(work / "results.json", results)
        files = (
            "request_plan.json",
            "gate_registration.json",
            "papers.json",
            "v1.json",
            "context.json",
            "early_ratings.json",
            "results.json",
            "budget.json",
        )
        seal(
            work / "results.lock.json",
            {n: digest((work / n).read_bytes()) for n in files},
        )
    from .analysis import analyze

    return analyze(work)
