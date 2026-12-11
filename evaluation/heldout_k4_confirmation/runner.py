import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from filelock import FileLock

from evaluation.reliability_audit.cohorts import read, seal
from evaluation.reliability_audit.protocol import reject_duplicate_responses, validate
from evaluation.rubric_v2_pilot.runner import fetch
from publication_review import batch
from publication_review.model import canonical, sha
from publication_review.storage import digest, dump

from .protocol import CAP, WAVES, WORK, preflight


def reserve(work, plan, groups, wave):
    names = WAVES[wave]
    with FileLock(work / "budget.lock"):
        ledger = read(work / "budget.json")
        if ledger["study_id"] != plan["study_id"] or Decimal(ledger["cap_usd"]) != CAP:
            raise ValueError("预算身份不符")
        if wave == "b" and (
            ledger["waves"].get("a", {}).get("state") != "settled"
            or not (work / "wave-a.lock.json").is_file()
        ):
            raise ValueError("A 波尚未校验结算")
        for name in names:
            rows = groups[name]
            h = digest(
                b"".join(
                    batch._json(r).encode() + b"\n"
                    for r in sorted(rows, key=lambda r: r["custom_id"])
                )
            )
            amt = sum(
                Decimal(s["reserve_usd"]) for s in plan["slots"] if s["slot"] == name
            )
            e = ledger["groups"].setdefault(
                name,
                {
                    "input_sha": h,
                    "requests": len(rows),
                    "reserve_usd": str(amt),
                    "committed_usd": str(amt),
                    "state": "reserved",
                },
            )
            if (
                e["input_sha"] != h
                or Decimal(e["reserve_usd"]) != amt
                or e["requests"] != len(rows)
            ):
                raise ValueError("批次与封存预算不同")
        peak = sum(Decimal(x["committed_usd"]) for x in ledger["groups"].values())
        if peak > CAP:
            raise ValueError(
                f"未提交本波，已结算费用加整波预留 US${peak} 超过 US${CAP}"
            )
        ledger["waves"].setdefault(
            wave,
            {
                "state": "reserved",
                "at_reservation_usd": str(peak),
                "reserve_usd": plan["waves"][wave]["reserve_usd"],
            },
        )
        ledger["peak_usd"] = str(max(Decimal(ledger["peak_usd"]), peak))
        dump(work / "budget.json", ledger)


def retrieve(work, name, rows):
    for attempt in range(4):
        try:
            return fetch(work, name, rows)
        except RuntimeError as exc:
            e = read(work / "budget.json")["groups"][name]
            state = work / "batch-cache" / name / e["input_sha"] / "state.json"
            if (
                str(exc) != "OpenAI connection interrupted"
                or not state.exists()
                or not read(state).get("job_id")
                or attempt == 3
            ):
                raise
            time.sleep(5 * (attempt + 1))


def wave_scores(work, plan, groups, papers, wave):
    names = WAVES[wave]
    lookup = {p["id"]: p for p in papers}
    reserve(work, plan, groups, wave)
    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = dict(
            zip(names, pool.map(lambda slot: retrieve(work, slot, groups[slot]), names))
        )
    by_slot = {r["custom_id"]: r for n in names for r in groups[n]}
    results = {}
    for s in plan["slots"]:
        n = s["slot"]
        if n not in names:
            continue
        k = s["custom_id"]
        results[k] = validate(lookup[s["paper_id"]], n, by_slot[k], batches[n][k])
    reject_duplicate_responses(results)
    fn = f"wave-{wave}.json"
    seal(work / fn, results)
    with FileLock(work / "budget.lock"):
        ledger = read(work / "budget.json")
        entries = {n: ledger["groups"][n] for n in names}
        if any(v["state"] != "retrieved" for v in entries.values()):
            raise ValueError("回执未全部收回")
        known = sum(Decimal(v["known_usd"]) for v in entries.values())
        unknown = sum(v["unknown_bills"] for v in entries.values())
        if known != sum(
            Decimal(r["billing"]["usd"])
            for r in results.values()
            if r["billing"]["usd"] is not None
        ):
            raise ValueError("逐笔与整波金额不符")
        wave_lock = {
            "study_id": plan["study_id"],
            "scores_sha256": digest((work / fn).read_bytes()),
            "receipts": {n: e["receipt_sha256"] for n, e in entries.items()},
            "known_usd": str(known),
            "unknown_bills": unknown,
        }
        seal(work / f"wave-{wave}.lock.json", wave_lock)
        ledger["waves"][wave].update(
            state="awaiting_bill" if unknown else "settled",
            known_usd=str(known),
            unknown_bills=unknown,
        )
        dump(work / "budget.json", ledger)
    if wave == "a" and unknown:
        raise ValueError("A 波有未确认账单，不能结算后启动 B 波")
    return results


def execute(work=WORK):
    plan, groups, papers = preflight(work)
    if plan["status"] != "ready":
        raise ValueError("预检未通过，停止提交")
    if not plan["rules"].get("decision"):
        raise ValueError("正式验收门槛等待选定，尚未提交")
    with FileLock(work / "submit.lock"):
        whole = {}
        for wave in WAVES:
            whole.update(wave_scores(work, plan, groups, papers, wave))
        if set(whole) != {s["custom_id"] for s in plan["slots"]}:
            raise ValueError("八轮槽位不齐")
        # Recheck including A-versus-B reuse; the original per-wave receipts remain sealed.
        reject_duplicate_responses(whole)
        seal(work / "scores.json", whole)
        names = (
            "request_plan.json",
            "papers.json",
            "budget.json",
            "wave-a.lock.json",
            "wave-b.lock.json",
            "scores.json",
        )
        seal(
            work / "scores.lock.json",
            {n: digest((work / n).read_bytes()) for n in names},
        )
    from .analysis import analyze

    return analyze(work)


def verify_results(work):
    locks = read(work / "scores.lock.json")
    required = {
        "request_plan.json",
        "papers.json",
        "budget.json",
        "wave-a.lock.json",
        "wave-b.lock.json",
        "scores.json",
    }
    if set(locks) != required or any(
        digest((work / n).read_bytes()) != h for n, h in locks.items()
    ):
        raise ValueError("分数或登记指纹不符")
    from .protocol import hashes

    plan = read(work / "request_plan.json")
    if plan["hashes"] != hashes():
        raise ValueError("预登记的产品或统计代码发生变化")
    results = read(work / "scores.json")
    for w, names in WAVES.items():
        lock = read(work / f"wave-{w}.lock.json")
        if lock["study_id"] != plan["study_id"] or lock["scores_sha256"] != digest(
            (work / f"wave-{w}.json").read_bytes()
        ):
            raise ValueError("波次封存分数不符")
        for n in names:
            raw = read(work / "groups" / n / "receipts.json")
            if sha(canonical(raw)) != lock["receipts"][n] or any(
                results[k].get("response_id") != r.get("response_id")
                for k, r in raw.items()
            ):
                raise ValueError("回执指纹不符")
    if len(results) != 1600 or set(results) != {s["custom_id"] for s in plan["slots"]}:
        raise ValueError("封存槽位不齐")
    return plan, results
