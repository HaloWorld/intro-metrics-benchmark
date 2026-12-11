from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from filelock import FileLock

from evaluation.reliability_audit.cohorts import read, seal
from evaluation.reliability_audit.protocol import VOCAB_FILE, VOCAB_SHA, price
from publication_review import batch
from publication_review.model import canonical, sha
from publication_review.reader import BATCH_LONG, receipt
from publication_review.storage import digest, dump, write_bytes

from .checklist import HERE, exclude_reused, request, validate
from .materials import QUOTAS, SEED, SOURCE, WORK, load_materials, protect_work, stratum

CAP = Decimal(10)
ROUNDS = ("r1", "r2")


def preflight(work=WORK):
    work = protect_work(work)
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    with FileLock(work / "prepare.lock"):
        papers, v1, source_lock = load_materials()
        vocab = (SOURCE / "tokenizer" / VOCAB_FILE).read_bytes()
        if digest(vocab) != VOCAB_SHA:
            raise ValueError("离线计费词表指纹不符")
        target = work / "tokenizer" / VOCAB_FILE
        if not target.exists():
            write_bytes(target, vocab)
        assets = [
            HERE / n
            for n in (
                "checklist.json",
                "checklist.py",
                "materials.py",
                "runner.py",
                "analysis.py",
                "report.py",
                "decision.json",
                "README.md",
            )
        ]
        protocol = {p.name: digest(p.read_bytes()) for p in assets}
        roster = [{k: v for k, v in p.items() if k != "blocks"} for p in papers]
        study = sha(canonical([SEED, roster, source_lock, protocol]))
        slots, groups = [], {}
        for rnd in ROUNDS:
            name = "v2-" + rnd
            rows = []
            for p in papers:
                key = f"s2a-{study[:16]}-{p['corpus']}-{sha(p['id'])[:16]}-{rnd}"
                row = request(p["blocks"], key)
                cost = price(row["body"], target.parent)
                # Stage 1 price() assumes 1,200 output tokens. Use 2,200 for 16 written judgments.
                rate = (
                    batch.BATCH
                    if cost["estimated_input_tokens"] <= 272000
                    else BATCH_LONG
                )
                expected = (
                    Decimal(cost["estimated_usd"]) + 1000 * rate.output / 1_000_000
                )
                slots.append(
                    {
                        "corpus": p["corpus"],
                        "paper_id": p["id"],
                        "round": rnd,
                        "batch": name,
                        "custom_id": key,
                        "body_sha256": sha(canonical(row["body"])),
                        "estimated_usd": str(expected),
                        "reserve_usd": cost["reserve_usd"],
                    }
                )
                rows.append(row)
            groups[name] = rows
        if len({s["custom_id"] for s in slots}) != 120:
            raise ValueError("登记槽位重复或不足")
        reserve = sum(Decimal(s["reserve_usd"]) for s in slots)
        sizes = Counter(stratum(p) for p in papers)
        if sizes != {k: n for q in QUOTAS.values() for k, n in q.items()}:
            raise ValueError("实际抽样偏离预登记配额")
        possible = sum(
            sizes[e, "Accept"] * sizes[e, "Reject"] for e in ("ICLR-2023", "ICLR-2025")
        )
        plan = {
            "study_id": study,
            "seed": SEED,
            "source_lock": source_lock,
            "protocol_sha256": protocol,
            "sample": roster,
            "slots": slots,
            "model": batch.MODEL,
            "effort": "medium",
            "max_output_tokens": 5000,
            "cap_usd": str(CAP),
            "estimated_usd": str(sum(Decimal(s["estimated_usd"]) for s in slots)),
            "reserve_usd": str(reserve),
            "verified_papers": len(papers),
            "screen_comparable_pairs": possible,
            "strata": dict(Counter("/".join(stratum(p)) for p in papers)),
            "status": "ready" if reserve <= CAP else "halted_budget",
        }
        seal(work / "papers.json", papers)
        seal(work / "v1.json", v1)
        seal(work / "request_plan.json", plan)
        with FileLock(work / "budget.lock"):
            ledger = work / "budget.json"
            if not ledger.exists():
                if (work / "batch-cache").exists() or (work / "groups").exists():
                    raise ValueError("已有批次记录但账本缺失")
                dump(ledger, {"study_id": study, "cap_usd": str(CAP), "groups": {}})
            current = read(ledger)
            if current["study_id"] != study or Decimal(current["cap_usd"]) != CAP:
                raise ValueError("账本与登记不符")
        lines = [
            f"{s['custom_id']}  {s['batch']}  {s['body_sha256']}  US${s['estimated_usd']}  预留 US${s['reserve_usd']}"
            for s in slots
        ]
        lines += [
            "",
            (
                f"{len(papers)} 篇指纹匹配。两批共 {len(slots)} 个请求，预估 US${plan['estimated_usd']}，"
                f"保守预留 US${reserve}，上限 US${CAP}。{plan['status']}"
            ),
        ]
        write_bytes(work / "dry-run.txt", ("\n".join(lines) + "\n").encode())
        return plan, groups, papers


def reserve_all(work, plan, groups):
    with FileLock(work / "budget.lock"):
        ledger = read(work / "budget.json")
        if ledger["study_id"] != plan["study_id"] or Decimal(ledger["cap_usd"]) != CAP:
            raise ValueError("预算登记不符")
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
            entry = ledger["groups"].setdefault(
                name,
                {
                    "input_sha": tag,
                    "reserve_usd": str(amount),
                    "committed_usd": str(amount),
                    "requests": len(rows),
                    "state": "reserved",
                },
            )
            if entry["input_sha"] != tag or Decimal(entry["reserve_usd"]) != amount:
                raise ValueError("批次正文与首次预留不符")
        if sum(Decimal(e["committed_usd"]) for e in ledger["groups"].values()) > CAP:
            raise ValueError("两批保守预留超过 US$10")
        dump(work / "budget.json", ledger)


def fetch(work, name, rows):
    # execute() owns the process-wide submit lock; only the two distinct groups run concurrently.
    with FileLock(work / "budget.lock"):
        entry = read(work / "budget.json")["groups"][name]
    directory = work / "groups" / name
    path = directory / "receipts.json"
    cache = work / "batch-cache" / name
    state_file = cache / entry["input_sha"] / "state.json"
    if path.exists():
        records = read(path)
    else:
        state = read(state_file) if state_file.exists() else {}
        if (
            state.get("creating")
            and not state.get("job_id")
            and not batch.reconcile(entry["input_sha"])
        ):
            raise RuntimeError("建批结果未确定，保留原预留与身份等待对账")
        try:
            records = batch.run(rows, cache)
        except RuntimeError:
            state = read(state_file) if state_file.exists() else {}
            if (
                state.get("status") not in batch.TERMINAL - {"completed"}
                or state.get("output")
                or state.get("errors")
            ):
                raise
            records = {
                r["custom_id"]: {
                    "fingerprint": r["custom_id"],
                    "route": "Batch",
                    "model": None,
                    "response_id": None,
                    "usage": None,
                    "status": "provider_failure",
                    "answer": None,
                }
                for r in rows
            }
        seal(path, records)
    if set(records) != {r["custom_id"] for r in rows}:
        raise ValueError("回执名单与请求不符")
    signature = sha(canonical(records))
    if entry.get("receipt_sha256", signature) != signature:
        raise ValueError("原始回执指纹不符")
    prices = [receipt("v2_checklist", r, "batch")["usd"] for r in records.values()]
    known = sum((Decimal(x) for x in prices if x is not None), Decimal(0))
    reserved = Decimal(entry["reserve_usd"])
    with FileLock(work / "budget.lock"):
        ledger = read(work / "budget.json")
        ledger["groups"][name].update(
            state="retrieved",
            known_usd=str(known),
            unknown_bills=prices.count(None),
            committed_usd=str(max(known, reserved) if None in prices else known),
            receipt_sha256=signature,
        )
        dump(work / "budget.json", ledger)
    if known > reserved:
        raise ValueError("回执计费超过该批预留")
    return records


def execute(work=WORK):
    plan, groups, papers = preflight(work)
    if plan["status"] != "ready":
        return plan
    with FileLock(work / "submit.lock"):
        reserve_all(work, plan, groups)
        lookup = {(p["corpus"], p["id"]): p for p in papers}
        records = {}
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(fetch, work, name, rows) for name, rows in groups.items()
            ]
            for future in futures:
                records.update(future.result())
        results = {
            s["custom_id"]: validate(
                lookup[s["corpus"], s["paper_id"]], s, records[s["custom_id"]]
            )
            for s in plan["slots"]
        }
        exclude_reused(results)
        seal(work / "results.json", results)
        seal(
            work / "results.lock.json",
            {
                k: digest((work / k).read_bytes())
                for k in (
                    "request_plan.json",
                    "papers.json",
                    "v1.json",
                    "results.json",
                    "budget.json",
                )
            },
        )
    from .analysis import analyze

    return analyze(work)
