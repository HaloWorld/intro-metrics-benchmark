"""Optional six-request experiment on Version A; separate from the primary pilot."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

import argparse
from functools import partial

from publication_review import rubric
from publication_review.model import canonical, sha
from publication_review.reader import POLICY, obj, request_for

from .common import DIMS, WORK, add_work, dataset, read, verify_plan
from .methods import check_single
from .runner import Job, execute, ledger_for, print_plan, register_primary


def evidence_pack(answer):
    return {
        "main_claim_zh": answer["main_claim_zh"],
        "support_roles": answer["support_roles"],
        "excerpt_ids": {d: answer["judgments"][d]["excerpt_ids"] for d in DIMS},
    }


def frozen_request(view, pack):
    req = request_for("v1", {"introduction": view["blocks"], "fixed_evidence": pack})
    body = req["body"]
    body["input"][0]["content"] = (
        POLICY
        + "\n按以下冻结 V1 四维量表给固定证据独立判档。fixed_evidence 给出同一主张、各维原句编号和范围/结果角色；"
        "完整引言只作上下文。先给各维保留意见，再给理由、半分理由和档位，另写可执行的修改建议。"
        "半分须用一句话解释相邻两档各满足了什么、尚缺什么；整数档的半分理由填空串。"
        "认出稿件或材料不可用时填写相应标记及原因。\n"
        + rubric.RUBRIC.read_text(encoding="utf-8")
        + "\n本次的选句与范围角色已冻结。量表中的选证步骤由 fixed_evidence 提供，"
        "对每项仅用该项给定的原句判断；主张、编号和角色由程序保留，只填写本次重判表要求的字段。"
    )
    fmt = body["text"]["format"]
    original = fmt["schema"]["properties"]
    grading = obj(
        **{
            k: rubric.ITEM["properties"][k]
            for k in ("reason_zh", "half_step_zh", "level")
        }
    )
    schema = obj(
        **{
            k: original[k]
            for k in (
                "recognized",
                "unusable",
                "exclusion_reason_zh",
                "reservations_zh",
            )
        },
        judgments=obj(**dict.fromkeys(DIMS, grading)),
        revisions=original["revisions"],
    )
    fmt.update(name="fixed_evidence_regrade", schema=schema)
    req["custom_id"] = sha(canonical(body))
    return req


def selected(view, answer):
    return {
        **check_single(view, answer),
        "evidence_pack": evidence_pack(answer),
        "paper_type": answer["paper_type"],
        "listed_order_tiebreak": answer["listed_order_tiebreak"],
    }


def regraded(view, selection, answer):
    pack = selection["evidence_pack"]
    fixed = {
        **answer,
        "main_claim_zh": pack["main_claim_zh"],
        "support_roles": pack["support_roles"],
        "paper_type": selection["paper_type"],
        "listed_order_tiebreak": selection["listed_order_tiebreak"],
    }
    fixed["judgments"] = {
        d: {**answer["judgments"][d], "excerpt_ids": pack["excerpt_ids"][d]}
        for d in DIMS
    }
    return check_single(view, fixed)


def run(submit, work=WORK):
    data = dataset(work)
    plan = verify_plan(work, data["study_id"], replay=not submit)
    if plan is None:
        register_primary(work, data)
    actual_jobs, deferred = [], []
    for code, pair in data["pairs"].items():
        view = pair["A"]
        for i in (1, 2):
            select = Job(
                code,
                "regrade",
                f"select{i}",
                request_for("v1", {"introduction": view["blocks"]}),
            )
            actual_jobs.append(select)
            if submit:
                chosen = execute(
                    work, data["study_id"], select, partial(selected, view)
                )
            else:
                path = work / "receipts" / select.key / "result.json"
                chosen = read(path) if path.is_file() else None
            for j in (1, 2):
                slot = f"evidence{i}-judge{j}"
                if not chosen or chosen["status"] != "ready":
                    deferred.append((code, slot, "取证缺测" if chosen else "待取证"))
                    continue
                selection = chosen["value"]
                judge = Job(
                    code,
                    "regrade",
                    slot,
                    frozen_request(view, selection["evidence_pack"]),
                )
                actual_jobs.append(judge)
                if submit:
                    execute(
                        work,
                        data["study_id"],
                        judge,
                        partial(regraded, view, selection),
                    )
    print_plan(
        [job.plan_row() for job in actual_jobs], ledger_for(work, data["study_id"])
    )
    for code, slot, reason in deferred:
        print(f"{code}/regrade/{slot}  {reason}，取证成功后按实际请求计价")
    print(
        f"独立研究共 {6 * len(data['pairs'])} 个计划槽位；其中 {len(deferred)} 个缺取证输入。"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_work(parser)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--dry-run", action="store_true")
    flags.add_argument("--submit", action="store_true")
    args = parser.parse_args()
    run(args.submit, args.work)
