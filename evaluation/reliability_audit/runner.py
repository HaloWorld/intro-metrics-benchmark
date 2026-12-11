"""Two offline fuses and a fingerprint gate precede every Batch submission."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from filelock import FileLock

from publication_review import batch
from publication_review.model import canonical, sha
from publication_review.storage import digest, dump, write_bytes

from .cohorts import WORK, load_papers, read, scan, seal, subset
from .protocol import (
    CAP,
    JUDGES,
    code_hashes,
    make_row,
    price,
    registration,
    reject_duplicate_responses,
    validate,
)


def money(slots):
    return {
        k: str(sum((Decimal(r[k]) for r in slots), Decimal(0)))
        for k in ("estimated_usd", "reserve_usd")
    }


def fuses(redacted, total, reserved, errors):
    return (
        [f"原文或名单指纹无法核对：{e}" for e in errors]
        + (
            [f"脱敏占位符涉及 {redacted}/{total} 篇，超过 10%"]
            if total and redacted * 10 > total
            else []
        )
        + ([f"保守预留 US${reserved} 超过 US${CAP}"] if Decimal(reserved) > CAP else [])
    )


def stage0(work=WORK):
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    with FileLock(work / "prepare.lock"):
        try:
            papers = load_papers()
        except (ValueError, KeyError, OSError) as exc:
            result = {
                "status": "halted",
                "submitted": 0,
                "fingerprint_errors": [str(exc)],
                "reasons": fuses(0, 0, 0, [str(exc)]),
            }
            dump(work / "stage0.json", result)
            write_stage0(work, result)
            return result
        chosen = subset(papers)
        plan = registration(papers, chosen, work / "tokenizer")
        counts = scan(papers)
        groups = defaultdict(list)
        for r in plan["slots"]:
            groups[r["batch"]].append(r)
        steps = {
            str(i): {"requests": len(rows), **money(rows)}
            for i, rows in [
                (1, [s for s in plan["slots"] if not s["pending_evidence"]]),
                (2, [s for s in plan["slots"] if s["pending_evidence"]]),
            ]
        }
        reserve = money(plan["slots"])["reserve_usd"]
        reasons = fuses(counts["all"]["hit_papers"], len(papers), reserve, [])
        result = {
            "study_id": plan["study_id"],
            "status": "halted" if reasons else "ready",
            "reasons": reasons,
            "fingerprint_errors": [],
            "verified": len(papers),
            "scan": counts,
            "subset_counts": dict(
                Counter(
                    p["type"]
                    for p in papers
                    if p["corpus"] == "screen" and p["id"] in chosen
                )
            ),
            "groups": {g: {"requests": len(v), **money(v)} for g, v in groups.items()},
            "steps": steps,
            "cap_usd": str(CAP),
            "plan_totals": money(plan["slots"]),
            "planned": len(plan["slots"]),
        }
        seal(work / "papers.json", papers)
        seal(work / "request_plan.json", plan)
        seal(
            work / "subset.json",
            {
                "study_id": plan["study_id"],
                "papers": [
                    {k: p[k] for k in ("id", "type", "tier", "carrier")}
                    for p in papers
                    if p["corpus"] == "screen" and p["id"] in chosen
                ],
            },
        )
        with FileLock(work / "budget.lock"):
            if not (work / "budget.json").exists():
                if (work / "batch-cache").exists():
                    raise ValueError("已有 Batch 状态但账本缺失，须恢复原账本")
                dump(
                    work / "budget.json",
                    {"study_id": plan["study_id"], "cap_usd": str(CAP), "groups": {}},
                )
            ledger = load_ledger(work, plan)
        result["batch_groups_reserved"] = len(ledger["groups"])
        known_batches = []
        for name, g in ledger["groups"].items():
            state_path = work / "batch-cache" / name / g["input_sha"] / "state.json"
            if state_path.is_file() and read(state_path).get("job_id"):
                known_batches.append(g)
        result["submitted_confirmed"] = sum(g["requests"] for g in known_batches)
        result["known_billed_usd"] = str(
            sum(
                (Decimal(g.get("known_usd", "0")) for g in ledger["groups"].values()),
                Decimal(0),
            )
        )
        dump(work / "stage0.json", result)
        write_stage0(work, result, plan)
        return result


def write_stage0(work, s, plan=None):
    text = ["# 冻结 V1 引言评分可靠性体检", "", "## Stage 0 离线结果", ""]
    if s["reasons"]:
        text += [
            "**已熔断，Stage 1 暂停。**",
            "",
            *["- " + r for r in s["reasons"]],
            "",
        ]
    else:
        text += ["三项门禁通过。", ""]
    if plan:
        text += [
            f"确认已提交 {s['submitted_confirmed']} 个请求，已知实花 US${s['known_billed_usd']}。",
            "",
        ]
        text += [
            "| 人群或分层 | 论文 | 含占位符的论文 | 比例 | 命中块 | 产品输入筛查阻断 |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for k, x in s["scan"].items():
            text.append(
                f"| {k} | {x['papers']} | {x['hit_papers']} | {x['rate']:.2%} | {x['hit_blocks']} | {x['input_blocked']} |"
            )
        text += [
            "",
            "CCF 稿型由本次按引言主要贡献离线补标。原文件、匿名原文及标注定位均已核对。占位符命中表示选句有风险，实际引文缺测须由模型回执确认。",
            "",
            "| 步骤 | 计划请求 | 预计美元 | 保守预留美元 |",
            "|---|---:|---:|---:|",
        ]
        for i, x in s["steps"].items():
            text.append(
                f"| {i} | {x['requests']} | {Decimal(x['estimated_usd']):.4f} | {Decimal(x['reserve_usd']):.4f} |"
            )
        text += [
            "",
            f"总计 {s['planned']} 个槽位，常规估计 US${Decimal(s['plan_totals']['estimated_usd']):.4f}，保守预留 US${Decimal(s['plan_totals']['reserve_usd']):.4f}，上限 US${CAP}。预留与实际支出分别记录。详见 [完整请求清单](dry-run.txt)。",
            "",
            "40 篇子样本在评分前锁定，每种稿型各 10 篇。两套原始取证直接来自首两轮。第二步的正文与最终预留在首轮回执到齐后构造。",
        ]
        lines = [
            f"{r['custom_id']}  {r['batch']}  期望 {r['estimated_usd']}  预留 {r['reserve_usd']}  {'等候证据' if r['pending_evidence'] else '已构造'}"
            for r in plan["slots"]
        ]
        write_bytes(
            work / "dry-run.txt", ("\n".join(lines + ["", *text]) + "\n").encode()
        )
    if not (work / "results.json").exists():
        text += [
            "",
            "五项实证结果待独立评分回执。当前没有可据以估计 SEM、ICC、AUC、K 收益或波动来源的本次重测数据。",
        ]
        dump(work / "summary.json", {"stage": "stage0", "empirical_results": None, **s})
        write_bytes(work / "report.md", ("\n".join(text) + "\n").encode())
    write_bytes(work / "stage0.md", ("\n".join(text) + "\n").encode())


def load_ledger(work, plan):
    ledger = read(work / "budget.json")
    if ledger["study_id"] != plan["study_id"] or Decimal(ledger["cap_usd"]) != CAP:
        raise ValueError("预算账本与本批不符")
    return ledger


def reserve_groups(work, plan, groups):
    # Reserve all groups of this sub-step together. Concurrency and retries share the ledger.
    with FileLock(work / "budget.lock"):
        ledger = load_ledger(work, plan)
        for name, bundle in groups.items():
            rows, cap = bundle
            if not rows:
                continue
            tag = digest(
                b"".join(batch._json(rows[k]).encode() + b"\n" for k in sorted(rows))
            )
            existing = ledger["groups"].get(name)
            if existing and (
                existing["input_sha"] != tag or Decimal(existing["reserve_usd"]) != cap
            ):
                raise ValueError("批次输入或预留与首次登记不同")
            if not existing:
                ledger["groups"][name] = {
                    "input_sha": tag,
                    "requests": len(rows),
                    "reserve_usd": str(cap),
                    "committed_usd": str(cap),
                    "state": "reserved",
                }
        if sum(Decimal(g["committed_usd"]) for g in ledger["groups"].values()) > CAP:
            raise ValueError(f"整步预留将超过 {CAP} 美元，已在提交前停止")
        dump(work / "budget.json", ledger)


def execute_group(work, plan, name, bundle):
    rows, _ = bundle
    if not rows:
        return {}
    directory = work / "groups" / name
    directory.mkdir(parents=True, exist_ok=True)
    with FileLock(directory / "driver.lock"):
        with FileLock(work / "budget.lock"):
            entry = load_ledger(work, plan)["groups"][name]
        path = directory / "receipts.json"
        if path.is_file():
            records = read(path)
            if (
                entry.get("receipt_sha256")
                and sha(canonical(records)) != entry["receipt_sha256"]
            ):
                raise ValueError("已保存的回执发生变化")
        else:
            cache = work / "batch-cache" / name
            state_path = cache / entry["input_sha"] / "state.json"
            if state_path.is_file():
                state = read(state_path)
                if (
                    state.get("creating")
                    and not state.get("job_id")
                    and not batch.reconcile(entry["input_sha"])
                ):
                    raise RuntimeError(
                        "上次建批状态未知，在服务端查清前保留预留且不重发"
                    )
            try:
                records = batch.run(list(rows.values()), cache)
            except RuntimeError:
                state = read(state_path) if state_path.exists() else {}
                # A terminal job can still have a retrievable output/error file.
                # On a download error, keep the paid job resumable.
                if (
                    state.get("status") not in (batch.TERMINAL - {"completed"})
                    or state.get("output")
                    or state.get("errors")
                ):
                    raise
                records = {
                    k: {
                        "fingerprint": k,
                        "route": "Batch",
                        "model": None,
                        "response_id": None,
                        "usage": None,
                        "status": "provider_failure",
                        "answer": None,
                    }
                    for k in rows
                }
            seal(path, records)
        if set(rows) != set(records):
            raise ValueError("回执名单与 Batch 不同")
        from publication_review.reader import receipt

        with FileLock(work / "budget.lock"):
            ledger = load_ledger(work, plan)
            entry = ledger["groups"][name]
            prices = [receipt("audit", r, "batch")["usd"] for r in records.values()]
            known = sum(Decimal(x) for x in prices if x is not None)
            entry.update(
                state="retrieved",
                known_usd=str(known),
                unknown_bills=prices.count(None),
                committed_usd=str(
                    max(known, Decimal(entry["reserve_usd"]))
                    if None in prices
                    else known
                ),
                receipt_sha256=sha(canonical(records)),
            )
            dump(work / "budget.json", ledger)
            if known > Decimal(entry["reserve_usd"]):
                raise ValueError("服务账单超过保守预留，停止后续提交")
        return records


def execute(work=WORK):
    stage = stage0(work)
    if stage["status"] != "ready":
        return stage
    plan = read(work / "request_plan.json")
    papers = {(p["corpus"], p["id"]): p for p in read(work / "papers.json")}
    if code_hashes() != plan["protocol_sha256"]:
        raise ValueError("程序与登记指纹不同")
    results = {}
    for step in (1, 2):
        groups, contexts = {}, {}
        for s in plan["slots"]:
            p = papers[s["corpus"], s["paper_id"]]
            slot = s["slot"]
            if (slot in JUDGES) != (step == 2):
                continue
            selection = None
            if step == 2:
                parent = next(
                    t
                    for t in plan["slots"]
                    if (t["corpus"], t["paper_id"], t["slot"])
                    == (p["corpus"], p["id"], "r" + slot[1])
                )
                selection = results[parent["custom_id"]]
            blocked = (
                "dependency_missing"
                if selection and selection["status"] != "valid"
                else ("input_unusable" if p["input_blocked"] else "")
            )
            if blocked:
                results[s["custom_id"]] = {
                    **{k: s[k] for k in ("corpus", "paper_id", "slot", "custom_id")},
                    "status": "dependency_missing"
                    if blocked == "dependency_missing"
                    else "unusable",
                    "detail": blocked,
                    "attempted": False,
                }
                continue
            row = make_row(
                plan["study_id"], p, slot, selection["pack"] if selection else None
            )
            if row["custom_id"] != s["custom_id"] or (
                s["body_sha256"] and sha(canonical(row["body"])) != s["body_sha256"]
            ):
                raise ValueError("送评正文与登记指纹不同")
            cap = Decimal(price(row["body"], work / "tokenizer")["reserve_usd"])
            rows, amount = groups.get(s["batch"], ({}, Decimal(0)))
            rows[row["custom_id"]] = row
            groups[s["batch"]] = (rows, amount + cap)
            contexts[row["custom_id"]] = (p, slot, row, selection)
        reserve_groups(work, plan, groups)
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [
                pool.submit(execute_group, work, plan, k, v) for k, v in groups.items()
            ]
            for future in futures:
                for k, rec in future.result().items():
                    p, slot, row, sel = contexts[k]
                    results[k] = {**validate(p, slot, row, rec, sel), "attempted": True}
        reject_duplicate_responses(results)
        dump(work / f"step{step}-results.json", results)
    dump(work / "results.json", results)
    seal(
        work / "results.lock.json",
        {
            "study_id": plan["study_id"],
            "results_sha256": sha(canonical(results)),
            "papers_sha256": digest((work / "papers.json").read_bytes()),
        },
    )
    from .report import analyze

    return analyze(work)
