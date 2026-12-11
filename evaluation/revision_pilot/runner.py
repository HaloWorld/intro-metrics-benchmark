"""Sync transport with a shared, crash-safe reservation for each logical request."""

import argparse
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
from functools import partial

from filelock import FileLock
from jsonschema import Draft202012Validator, ValidationError

from publication_review import batch
from publication_review.reader import SYNC, SYNC_LONG, Unavailable, receipt
from publication_review.storage import dump

from .common import (
    DIMS,
    WORK,
    add_work,
    dataset,
    fingerprint,
    protocol_hashes,
    read,
    save_once,
    verify_plan,
)
from .methods import assessment_request, check_pair, check_single, combine, technical

DEFAULT_LIMIT = Decimal(10)


@dataclass
class Job:
    code: str
    arm: str
    slot: str
    req: dict

    @property
    def key(self):
        return f"{self.code}/{self.arm}/{self.slot}"

    @property
    def wire(self):
        return batch._json(dict(self.req["body"], service_tier="default")).encode()

    def prices(self):
        # All UTF-8 request bytes at one token per byte plus framing headroom.
        # Reserve output at its cap, and input at the most expensive cache tier.
        bound = len(self.wire) + 4096
        rates = SYNC_LONG if bound > 272_000 else SYNC
        cap = self.req["body"]["max_output_tokens"]
        reserve = (
            bound * max(rates.input, rates.cached_input, rates.cache_write)
            + cap * rates.output
        ) / 1_000_000
        estimated_tokens = (len(self.wire) + 2) // 3
        typical = SYNC_LONG if estimated_tokens > 272_000 else SYNC
        output = min(cap, 1800 if self.arm == "B" else 1400)
        estimate = (
            estimated_tokens * typical.input + output * typical.output
        ) / 1_000_000
        return estimate, reserve

    def plan_row(self):
        estimate, reserve = self.prices()
        return {
            "slot": self.key,
            "body_sha256": self.req["custom_id"],
            "estimated_usd": str(estimate),
            "reserve_usd": str(reserve),
        }


def jobs_for(data, arms):
    for code, views in data["pairs"].items():
        for arm in arms:
            for slot in ("A", "B") if arm == "A" else ("AB", "BA"):
                yield Job(code, arm, slot, assessment_request(arm, views, slot))


def batch_limit(work, requested=None):
    if requested is not None and (not requested.is_finite() or requested <= 0):
        raise ValueError("预算上限必须是有限正数")
    plan, ledger = work / "request_plan.json", work / "budget.json"
    if plan.is_file():
        limit = Decimal(read(plan)["budget_usd"])
    elif ledger.is_file():
        limit = Decimal(read(ledger)["limit_usd"])
    else:
        limit = DEFAULT_LIMIT if requested is None else requested
    if (
        not limit.is_finite()
        or limit <= 0
        or (requested is not None and requested != limit)
    ):
        raise ValueError("预算上限无效或与本批已登记的上限不同")
    return limit


def ledger_for(work, study_id):
    path = work / "budget.json"
    limit = batch_limit(work)
    if not path.exists():
        if (work / "receipts").exists() and any((work / "receipts").rglob("*.json")):
            raise ValueError("有历史回执但缺少预算记录，请先恢复预算记录")
        return {"study_id": study_id, "limit_usd": str(limit), "slots": {}}
    ledger = read(path)
    if ledger["study_id"] != study_id or Decimal(ledger["limit_usd"]) != limit:
        raise ValueError("预算记录的研究批次或限额不符")
    return ledger


def committed(ledger):
    return sum(
        (Decimal(row["committed_usd"]) for row in ledger["slots"].values()), Decimal(0)
    )


def entry_for(ledger, job):
    row = ledger["slots"].get(job.key)
    if row and row["body_sha256"] != job.req["custom_id"]:
        raise ValueError(f"{job.key} 的请求已改变，不能沿用该槽位")
    return row


def print_plan(requests, ledger):
    estimate = reserve = Decimal(0)
    count = 0
    for request in requests:
        key = request["slot"]
        row = ledger["slots"].get(key)
        if row and row["body_sha256"] != request["body_sha256"]:
            raise ValueError(f"{key} 的账本与请求清单不符")
        e, r = Decimal(request["estimated_usd"]), Decimal(request["reserve_usd"])
        state = row["state"] if row else "待提交"
        print(
            f"{key}  {state}  预计新增 USD {0 if row else e:.4f}  预留 {0 if row else r:.4f}"
        )
        if not row:
            estimate += e
            reserve += r
            count += 1
    used = committed(ledger)
    print(
        f"计划 {len(requests)} 个请求，待提交 {count} 个。预计新增 USD {estimate:.4f}，"
        f"保守预留 USD {reserve:.4f}，此前已花或占用 USD {used:.4f}，总限额 USD {ledger['limit_usd']}。"
    )
    return used + reserve


def interpret(job, raw, checker):
    if not isinstance(raw, dict):
        return technical("api_error", "非对象回执")
    response_id = raw.get("id")
    if (
        raw.get("model") != batch.MODEL
        or not isinstance(response_id, str)
        or not response_id.strip()
    ):
        return technical("api_error", "回执模型不符或缺少 response_id")
    try:
        usage = batch._usage(raw)
    except ValueError as exc:
        return {**technical("api_error", str(exc)), "response_id": response_id}
    record = {
        "fingerprint": job.req["custom_id"],
        "model": batch.MODEL,
        "route": "Sync",
        "usage": usage,
        "response_id": response_id,
    }
    billing = receipt("v1" if job.arm == "A" else job.arm, record, "sync")
    if raw.get("error") or raw.get("status") in ("failed", "cancelled"):
        result = technical("api_error", "provider status: " + str(raw.get("status")))
    else:
        try:
            schema = job.req["body"]["text"]["format"]["schema"]
            answer = batch._answer(raw, Draft202012Validator({}))
            Draft202012Validator(schema).validate(answer)
            if answer["recognized"] or answer["unusable"]:
                result = technical(
                    "recognized" if answer["recognized"] else "unusable",
                    answer["exclusion_reason_zh"],
                )
                result["flags"] = {k: answer[k] for k in ("recognized", "unusable")}
            else:
                result = {"status": "ready", "value": checker(answer)}
        except (
            ValueError,
            ValidationError,
            Unavailable,
            KeyError,
            IndexError,
            TypeError,
        ) as exc:
            info = (
                f"{exc.json_path}：{exc.message}"
                if isinstance(exc, ValidationError)
                else str(exc)
            )
            if raw.get("incomplete_details"):
                info += " " + str(raw["incomplete_details"])
            result = technical("citation_or_schema_fail", info)
    return {**result, "billing": billing, "response_id": response_id}


def execute(work, study_id, job, checker, *, send=None):
    if not (
        job.req["body"]["model"] == "gpt-6.2-sol"
        and job.req["body"]["reasoning"] == {"effort": "medium"}
    ):
        raise ValueError("模型或推理设置偏离登记")
    folder = work / "receipts" / job.key
    path = work / "budget.json"
    token = fingerprint([study_id, job.code, job.arm, job.slot, job.req["custom_id"]])
    with FileLock(work / "budget.lock"):
        ledger = ledger_for(work, study_id)
        row = entry_for(ledger, job)
        fresh = row is None
        if fresh:
            _, reserve = job.prices()
            if committed(ledger) + reserve > Decimal(ledger["limit_usd"]) or ledger.get(
                "overrun"
            ):
                raise ValueError("预算不足或回执超出预留，已停止提交")
            row = {
                "body_sha256": job.req["custom_id"],
                "idempotency_key": token,
                "reserved_usd": str(reserve),
                "committed_usd": str(reserve),
                "state": "reserved",
            }
            ledger["slots"][job.key] = row
            dump(path, ledger)
        if row["idempotency_key"] != token:
            raise ValueError("防重标识不匹配")
        output, rawfile = folder / "result.json", folder / "raw.json"
        if output.exists():
            result = read(output)
            if result["request_key"] != token or (
                row.get("result_sha256") and row["result_sha256"] != fingerprint(result)
            ):
                raise ValueError("槽位回执与请求不符")
        else:
            if rawfile.exists():
                result = interpret(job, read(rawfile), checker)
            elif not fresh:
                result = technical(
                    "api_error", "此前已预留并可能提交，缺原始回执，保留预算且不重发"
                )
            else:
                try:
                    raw = (send or batch.request)(
                        "POST",
                        "responses",
                        job.wire,
                        idempotency="revision-pilot-" + token,
                    )
                except batch.NotSubmitted as exc:
                    result = {
                        **technical("api_error", str(exc)),
                        "known_unbilled": True,
                    }
                except (RuntimeError, ValueError, OSError) as exc:
                    result = technical("api_error", str(exc))
                else:
                    dump(rawfile, raw)
                    result = interpret(job, raw, checker)
            result["request_key"] = token
            rid = result.get("response_id")
            if rid and any(
                k != job.key and v.get("response_id") == rid
                for k, v in ledger["slots"].items()
            ):
                result.update(
                    technical("api_error", "与另一独立槽位复用了同一 response_id")
                )
                result.pop("value", None)
            dump(output, result)
        actual = result.get("billing", {}).get("usd")
        if actual is None and result.get("known_unbilled"):
            actual = "0"
        row.update(
            committed_usd=actual if actual is not None else row["reserved_usd"],
            state=result["status"],
            response_id=result.get("response_id"),
            result_sha256=fingerprint(result),
            billed_usd=actual,
        )
        if actual is not None and Decimal(actual) > Decimal(row["reserved_usd"]):
            ledger["overrun"] = True
        dump(path, ledger)
        return result


def restore_single_notes(view, result, raw_path):
    if result["status"] != "ready":
        return
    items = result["value"]["items"]
    fields = ("reason_zh", "half_step_zh")
    if (
        all(field in items[d] for d in DIMS for field in fields)
        or not raw_path.is_file()
    ):
        return
    raw = read(raw_path)
    if raw.get("id") != result["response_id"] or raw.get("model") != batch.MODEL:
        raise ValueError("原始回执与评分槽位不符")
    req = assessment_request("A", {"A": view}, "A")
    answer = batch._answer(
        raw, Draft202012Validator(req["body"]["text"]["format"]["schema"])
    )
    restored = check_single(view, answer)
    if any(
        restored[k] != result["value"][k] for k in ("total", "main_claim_zh")
    ) or any(items[d][k] != restored["items"][d][k] for d in DIMS for k in items[d]):
        raise ValueError("原始回执与已封存分数、原句或理由不符")
    for d in DIMS:
        for field in fields:
            items[d].setdefault(field, restored["items"][d][field])


def replay_single_result(job, view, raw_path, row):
    result = interpret(job, read(raw_path), partial(check_single, view))
    result["request_key"] = row["idempotency_key"]
    if (
        result["status"] != row["state"]
        or result.get("response_id") != row["response_id"]
    ):
        raise ValueError("原始回执与已登记状态或响应编号不同")
    if fingerprint(result) != row["result_sha256"]:
        # Before B1 the saved result discarded both explanations.
        legacy = deepcopy(result)
        if legacy["status"] == "ready":
            for item in legacy["value"]["items"].values():
                del item["reason_zh"], item["half_step_zh"]
        if fingerprint(legacy) != row["result_sha256"]:
            raise ValueError("原始回执不能复原已封存的评分结果")
    return result


def collect(work, data, code, arm, sealed=None):
    ledger = ledger_for(work, data["study_id"])
    slots = {}
    for slot in ("A", "B") if arm == "A" else ("AB", "BA"):
        key = f"{code}/{arm}/{slot}"
        row = ledger["slots"].get(key)
        if not row or row["state"] == "reserved":
            continue
        # Archived requests used their then-frozen prompt, including for order BA.
        body_hash = (
            sealed[key]
            if sealed is not None
            else assessment_request(arm, data["pairs"][code], slot)["custom_id"]
        )
        token = fingerprint([data["study_id"], code, arm, slot, body_hash])
        if row["body_sha256"] != body_hash or row["idempotency_key"] != token:
            raise ValueError("预算槽位与封存请求不符")
        path = work / "receipts" / key / "result.json"
        if path.is_file():
            slots[slot] = read(path)
            if (
                slots[slot]["request_key"] != row["idempotency_key"]
                or fingerprint(slots[slot]) != row["result_sha256"]
                or slots[slot].get("response_id") != row.get("response_id")
            ):
                raise ValueError("回执与槽位不匹配")
            if arm == "A":
                restore_single_notes(
                    data["pairs"][code][slot], slots[slot], path.with_name("raw.json")
                )
        elif arm == "A" and path.with_name("raw.json").is_file():
            views = data["pairs"][code]
            job = Job(code, arm, slot, assessment_request(arm, views, slot))
            if job.req["custom_id"] != body_hash:
                raise ValueError("冻结 V1 单篇请求与封存内容不符")
            slots[slot] = replay_single_result(
                job, views[slot], path.with_name("raw.json"), row
            )
        else:
            slots[slot] = technical("api_error", "已占用预算，未取得完整回执")
    return combine(arm, slots)


def register_primary(work, data, limit=None):
    limit = batch_limit(work, limit)
    primary = list(jobs_for(data, ("A", "B")))
    plan = {
        "study_id": data["study_id"],
        "model": batch.MODEL,
        "effort": "medium",
        "budget_usd": str(limit),
        "protocol_sha256": protocol_hashes(),
        "requests": [job.plan_row() for job in primary],
    }
    with FileLock(work / "budget.lock"):
        save_once(work / "request_plan.json", plan)
        ledger = ledger_for(work, data["study_id"])
        if not (work / "budget.json").exists():
            save_once(work / "budget.json", ledger)
    return primary, ledger


def run_arms(arms, submit, work=WORK, limit=None):
    data = dataset(work)
    plan = verify_plan(work, data["study_id"], replay=not submit)
    if plan and plan["protocol_sha256"] != protocol_hashes():
        batch_limit(work, limit)
        ledger = ledger_for(work, data["study_id"])
        requests = [r for r in plan["requests"] if r["slot"].split("/")[1] in arms]
        print_plan(requests, ledger)
        return
    primary, ledger = register_primary(work, data, limit)
    limit = Decimal(ledger["limit_usd"])
    jobs = [job for job in primary if job.arm in arms]
    projected = print_plan([job.plan_row() for job in jobs], ledger)
    if not submit:
        return
    if projected > limit:
        raise ValueError(f"本次计划整批预留超过本批限额 USD {limit}")
    for job in jobs:
        views = data["pairs"][job.code]
        check = (
            partial(check_single, views[job.slot])
            if job.arm == "A"
            else partial(check_pair, views, job.slot)
        )
        execute(work, data["study_id"], job, check)
    for arm in arms:
        dump(
            work / f"arm_{arm}.json",
            {
                "study_id": data["study_id"],
                "pairs": {
                    code: collect(work, data, code, arm) for code in data["pairs"]
                },
            },
        )


def cli(arms):
    parser = argparse.ArgumentParser()
    add_work(parser)
    parser.add_argument(
        "--budget-usd", type=Decimal, help="新批次总限额，默认 USD 10，首次登记后锁定"
    )
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--dry-run", action="store_true", help="仅打印请求清单（默认）")
    flags.add_argument(
        "--submit", action="store_true", help="仅在明确获准后提交付费请求"
    )
    args = parser.parse_args()
    run_arms(arms, args.submit, args.work, args.budget_usd)
