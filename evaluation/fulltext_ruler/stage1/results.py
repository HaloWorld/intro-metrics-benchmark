"""Local reconciliation, paired comparisons and the Stage 1B review report."""

from collections import Counter
from decimal import Decimal
from statistics import mean
from .common import RUN, OUT as ARCHIVE, read, write
from ..data import digest
from .billing import cost
from .protocol import ARMS, DIMS, catalog, resolve_slots
from .run_files import COHORT_SHA, CARDS_SHA


def optional(path):
    return read(path) if path.is_file() else {}


def archived_v1_overlap(roster, evaluation):
    from .common import LOCAL, rows
    from ..data import bound_file
    from .evaluation import paired

    folder = LOCAL / "sol-v2-study-release"
    name = "screen-predictions.jsonl.gz"
    checksum = read(folder / "screen-prediction-lock.json")["files"][name]
    old = {
        v["blind_id"]: v["arms"]["numbered"]["score"]
        for v in rows(bound_file(folder, name, checksum))
        if v["arms"]["numbered"]["technical"] and v["arms"]["numbered"]["score"] is not None
    }
    result = {}
    for c in ("main", "pdf"):
        group = [
            p | {"ratings": p["bound_scores"]}
            for p in roster
            if p["cohort"] == c and p["role"] == "screen"
        ]
        result[c] = {
            a: paired(
                group, old, {k: s["equal"] for k, s in evaluation[c]["arms"][a]["scores_r1"].items()}
            )
            for a in ARMS
        }
    return {"historical_source_sha256": checksum, "cohorts": result}


def counts_and_cost(manifest, evals):
    root = RUN / "receipts"
    ledger = optional(root / "budget-ledger.json")
    verified_counts = optional(root / "full-input-preflight.json").get("requests", {}) | optional(
        root / "bound-input-preflight.json"
    ).get("requests", {})
    jobs = []
    for f in sorted((root / "transport").glob("*/state.json")):
        s = read(f)
        jobs.append(
            {k: s.get(k) for k in ("input_sha", "job_id", "status", "counts", "validation_codes")}
        )
    states = {k: s for cohort in ("main", "pdf") for k, s in evals[cohort]["status_per_request"].items()}
    data = {}
    unknown = []

    def summed(ids):
        charged = [data[k] for k in ids if data[k]["usage"] is not None]
        dollars = sum((Decimal(v["usd"]) for v in charged), Decimal())
        known = len(charged)
        token = {
            f: sum(v["usage"][f] for v in charged)
            for f in ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_tokens")
        }
        n = len(ids)
        submitted = sum(data[k]["job_id"] is not None for k in ids)
        valid = [k for k in ids if data[k]["semantic"] == "scored"]
        per_read_standalone = []
        for k in ids:
            m = manifest[k]
            front = m["dependency"]
            if data[k]["usd"] is not None and (not front or data[front]["usd"] is not None):
                per_read_standalone.append(
                    Decimal(data[k]["usd"]) + (Decimal(data[front]["usd"]) if front else Decimal())
                )
        return {
            "planned": n,
            "confirmed_submitted_with_receipt": submitted,
            "usage_receipts": known,
            "transport": dict(Counter(data[k]["transport"] for k in ids)),
            "outcomes": dict(Counter(data[k]["semantic"] for k in ids)),
            "scored": len(valid),
            "recognized_direct": sum(data[k]["semantic"] == "recognized" for k in ids),
            "upstream_recognized": sum(data[k]["semantic"] == "upstream_recognized" for k in ids),
            "abstained": sum(
                data[k]["semantic"]
                in (
                    "recognized",
                    "no_prior",
                    "insufficient",
                    "unreadable",
                    "upstream_recognized",
                    "upstream_unreadable",
                    "upstream_insufficient",
                )
                for k in ids
            ),
            "recognized_fraction_of_submitted": (
                sum(data[k]["semantic"] == "recognized" for k in ids) / submitted if submitted else None
            ),
            "recognized_fraction_of_planned": (
                sum(data[k]["semantic"] == "recognized" for k in ids) / n if n else None
            ),
            "usage_sum": token,
            "mean_input": token["input_tokens"] / known if known else None,
            "mean_output": token["output_tokens"] / known if known else None,
            "actual_usd": str(dollars),
            "mean_usd_per_billed_read": float(dollars / known) if known else None,
            "mean_usd_with_own_claims": float(mean(per_read_standalone)) if per_read_standalone else None,
        }

    for cid, m in manifest.items():
        r = optional(root / (cid + ".json"))
        if r and (r.get("template_sha256") != m["sha256"] or r.get("fingerprint") != cid):
            raise ValueError("receipt is not bound to plan")
        sem = states.get(cid, "not_run")
        if r and m["arm"] == "claims":
            sem = r["status"]
            if sem == "completed":
                pkt = read(RUN / "packets" / (m["blind_id"] + ".json"))
                try:
                    slots = resolve_slots(r["answer"], catalog(pkt["intro"]))
                    sem = "scored" if slots else r["answer"]["status"]
                except (ValueError, TypeError, KeyError):
                    sem = "invalid_claim_selectors"
        usage = r.get("usage")
        dollars = None
        if usage is not None:
            if r.get("sent_sha256") != verified_counts.get(cid, {}).get("request_sha256"):
                raise ValueError("billed receipt has no matching official preflight")
            dollars = str(
                cost(
                    usage["input_tokens"],
                    usage["output_tokens"],
                    cache_write=usage["cache_write_tokens"],
                    cached=usage["cached_input_tokens"],
                )
            )
            if Decimal(dollars) != Decimal(r["cost_usd"]) or Decimal(dollars) != Decimal(
                ledger[cid]["spent"]
            ):
                raise ValueError("receipt cost differs from ledger")
        elif r.get("job_id") or ledger.get(cid, {}).get("sent_sha256"):
            unknown.append(cid)
        data[cid] = {
            "semantic": sem,
            "transport": r.get("status", "not_run"),
            "usage": usage,
            "usd": dollars,
            "job_id": r.get("job_id"),
            "official_input_tokens": verified_counts.get(cid, {}).get("input_tokens"),
            "incomplete_reason": r.get("incomplete_reason"),
            "error_code": r.get("error_code"),
        }
    groups = sorted({(m["arm"], m["round"]) for m in manifest.values()})
    all_ = summed(list(manifest))
    reported_total = sum((j["counts"] or {}).get("total", 0) or 0 for j in jobs if j["job_id"])
    submitted = max(all_["confirmed_submitted_with_receipt"], reported_total)
    if all_["transport"].get("not_run", 0) == 0:
        job_ids = {j["job_id"] for j in jobs if j["job_id"]}
        if reported_total != all_["confirmed_submitted_with_receipt"] or any(
            v["job_id"] not in job_ids for v in data.values() if v["job_id"]
        ):
            raise ValueError("final confirmed job totals differ from unique receipts")
    return {
        "total": all_,
        "confirmed_submitted": submitted,
        "provider_jobs": jobs,
        "inputs_matching_official_count": sum(
            v["usage"] is not None and v["usage"]["input_tokens"] == v["official_input_tokens"]
            for v in data.values()
        ),
        "charged_minus_counted_tokens": dict(
            Counter(
                str(v["usage"]["input_tokens"] - v["official_input_tokens"])
                for v in data.values()
                if v["usage"] is not None
            )
        ),
        "per_request": data,
        "by_arm": {
            a: summed([k for k, m in manifest.items() if m["arm"] == a]) for a in ("V1", "claims", *ARMS)
        },
        "by_round": {
            a + "-" + r: summed([k for k, m in manifest.items() if (m["arm"], m["round"]) == (a, r)])
            for a, r in groups
        },
        "usd_from_provider_usage": all_["actual_usd"],
        "unknown_usage": unknown,
        "ledger_usd_measured": str(
            sum((Decimal(v["spent"]) for v in ledger.values() if v["spent"] is not None), Decimal())
        ),
        "ledger_actual_plus_outstanding_usd": str(
            sum(
                (Decimal(v["reserved"] if v["spent"] is None else v["spent"]) for v in ledger.values()),
                Decimal(),
            )
        ),
        "price_basis": "Provider Batch usage × frozen per-request rates, incl cached/write/long inputs. Account-wide taxes/credits not measured.",
    }


def examples(roster, evals):
    from scipy.stats import rankdata
    from scripts.reviewer_criteria.v3_screen.maintext_view import mask_text

    cards = read(RUN / "cards.json")
    pool = {"improved": [], "remaining_error": []}
    for cohort, ed in (("main", "ICLR-2023"), ("pdf", "ICLR-2025")):
        by = {p["blind_id"]: p for p in roster if p["cohort"] == cohort and p["edition"] == ed}
        arms = evals[cohort]["arms"]
        candidates = []
        audits = optional(RUN / "audit" / ("citations-" + cohort + ".json"))
        for a in ("C", "D"):
            kset = sorted(by.keys() & arms[a]["scores_r1"].keys() & arms["A"]["scores_r1"].keys())
            if len(kset) < 3:
                continue
            g = [mean(by[k]["bound_scores"]) for k in kset]
            av = [arms["A"]["scores_r1"][k]["equal"] for k in kset]
            bv = [arms[a]["scores_r1"][k]["equal"] for k in kset]
            h, first, last = [(rankdata(arr) - 1) / (len(arr) - 1) for arr in (g, av, bv)]
            for i, k in enumerate(kset):
                cid = k + "-" + a + "-r1"
                rec = read(RUN / "receipts" / (cid + ".json"))["answer"]["result"]
                valid = {v["prior_work_id"]: v for v in cards[k]}
                for j, pr in enumerate(rec["prior_comparisons"], 1):
                    q = next(
                        (
                            q
                            for q in audits[cid]["quotes"]
                            if q["field"] == "prior." + str(j) and q["strict"]
                        ),
                        None,
                    )
                    if not q or pr["prior_work_id"] not in valid:
                        continue
                    c = valid[pr["prior_work_id"]]
                    base = read(RUN / "receipts" / (k + "-A-r1.json"))["answer"]["result"]
                    candidates.append(
                        {
                            "blind_id": k,
                            "edition": ed,
                            "cohort": cohort,
                            "arm": a,
                            "n_matched": len(kset),
                            "tier": by[k]["tier"],
                            "human_mean": g[i],
                            "A_equal": av[i],
                            "with_prior_equal": bv[i],
                            "human_percentile": float(h[i]),
                            "A_percentile": float(first[i]),
                            "with_prior_percentile": float(last[i]),
                            "improvement": float(abs(first[i] - h[i]) - abs(last[i] - h[i])),
                            "remaining_error": float(abs(last[i] - h[i])),
                            "block_id": q["block_id"],
                            "quote": q["quote"],
                            "comparison": pr["comparison"],
                            "A_context": base["dimensions"]["prior_work_context"],
                            "with_prior_context": rec["dimensions"]["prior_work_context"],
                            "dimension_changes": {
                                d: rec["dimensions"][d]["score"] - base["dimensions"][d]["score"]
                                for d in DIMS
                            },
                            "prior_work_id": pr["prior_work_id"],
                            "card_abstract": mask_text(c["abstract"]),
                            "matched_terms": c["matched_terms"][:5],
                        }
                    )
                    break
        used = set()
        for cat, metric in (("improved", "improvement"), ("remaining_error", "remaining_error")):
            chosen = []
            for v in sorted(candidates, key=lambda x: (-x[metric], x["blind_id"], x["arm"])):
                if v["blind_id"] in used or v[metric] <= 0:
                    continue
                if (
                    cat == "improved"
                    and (v["with_prior_equal"] - v["A_equal"])
                    * (v["human_percentile"] - v["A_percentile"])
                    <= 0
                ):
                    continue
                chosen.append(v)
                used.add(v["blind_id"])
                if len(chosen) == 2:
                    break
            pool[cat].extend(chosen)
    return pool


def fmt(v, prec=3):
    if isinstance(v, dict):
        v = v.get("value")
    return "—" if v is None else f"{v:.{prec}f}"


def percent(v):
    if isinstance(v, dict):
        v = v.get("fraction")
    return "—" if v is None else f"{v:.1%}"


def interval(v):
    if not v or v.get("value") is None:
        return "—"
    lohi = v.get("ci95")
    return fmt(v) + (" [" + ", ".join(fmt(x) for x in lohi) + "]" if lohi else "")


def table(lines, heads, rows):
    lines.extend(["", "| " + " | ".join(heads) + " |", "|" + "|".join("---" for _ in heads) + "|"])
    lines.extend("| " + " | ".join(str(v) for v in row) + " |" for row in rows)
    lines.append("")


def render_scores(lines, cohort, edition=None):
    rows = []
    for a, v in cohort["arms"].items():
        for f, m in v["methods"].items():
            r = (
                m["metrics"]["editions"].get(edition, {})
                if edition
                else m["metrics"]["pooled_within_edition"]
            )
            if not r:
                continue
            point = r["arms"][f]
            strict = m.get("strict_citations", {}).get("metrics", {})
            strict = (
                strict.get("editions", {}).get(edition, {})
                if edition
                else strict.get("pooled_within_edition", {})
            )
            sv = strict.get("arms", {}).get(f, {})
            tier = m["oral_spotlight_vs_poster_auc"]
            tier = (
                tier["editions"].get(edition, {}).get(f) if edition else tier["pooled_within_edition"][f]
            )
            pairs = []
            for base in ("V1", "A"):
                item = m.get("paired", {}).get(base, {})
                item = item.get("editions", {}).get(edition, {}) if edition else item.get("pooled", {})
                d = item.get("delta", {})
                pairs.append(f"{fmt(d.get('rho_mean'))} / {fmt(d.get('auc'))}" if item else "—")
            rows.append(
                [
                    a,
                    f,
                    r["n"],
                    interval(point["rho_mean"]),
                    fmt(point["rho_one_reviewer"]),
                    interval(point["auc"]),
                    fmt(tier),
                    *pairs,
                    (
                        (
                            str(strict.get("n"))
                            + " · "
                            + fmt(sv.get("rho_mean"))
                            + " / "
                            + fmt(sv.get("auc"))
                        )
                        if sv
                        else "—"
                    ),
                ]
            )
    table(
        lines,
        [
            "臂",
            "计分",
            "有效篇数",
            "ρ 均分 [95%]",
            "ρ 单人",
            "录拒 AUC [95%]",
            "高档 vs Poster AUC",
            "对 V1 Δρ / ΔAUC",
            "对 A Δρ / ΔAUC",
            "严格引文 N · ρ / AUC",
        ],
        rows,
    )


def report():
    from .evaluation import evaluate

    inv = read(RUN / "billing.json")
    manifest = read(RUN / "request-manifest.json")
    roster = read(RUN / "cohorts.lock.json")["papers"]
    if digest(ARCHIVE / "cohorts.lock.json") != COHORT_SHA or digest(ARCHIVE / "cards.json") != CARDS_SHA:
        raise ValueError("Stage 1A input digests changed")
    ev = evaluate()
    bill = counts_and_cost(manifest, ev)
    root = RUN / "receipts"
    full = optional(root / "full-input-preflight.json")
    bound = optional(root / "bound-input-preflight.json")
    gate = optional(root / "canary.json")
    stop = optional(RUN / "audit/dispatch-stop.json")
    done = len(manifest) - bill["total"]["transport"].get("not_run", 0)
    if done == len(manifest):
        stop = {}
    status = (
        "complete"
        if done == len(manifest) and not bill["unknown_usage"]
        else ("stopped" if stop else "partial")
    )
    cases = examples(roster, ev)
    write(RUN / "audit/cases.json", cases)
    write(RUN / "billing-reconciliation.json", bill)
    cov = read(RUN / "audit/block-coverage.json")
    tests = read(RUN / "audit/tests.json")
    initial = {
        "expected_usd": inv["expected_usd"],
        "calibrated_cap_usd": inv["calibrated_cap_usd"],
        "official_counted": len(full.get("requests", {}))
        or sum((root / "input-counts" / (m["sha256"] + ".json")).is_file() for m in manifest.values()),
        "official_full_cap": full.get("total_with_output_caps_usd"),
        "real_bound_cap": bound.get("actual_and_reserved_usd"),
    }
    summary = {
        "stage": "1B",
        "status": status,
        "stop": stop,
        "cohort_sha256": COHORT_SHA,
        "cards_sha256": CARDS_SHA,
        "planned": len(manifest),
        "main": 100,
        "pdf": 17,
        "stability_n": 40,
        "cards": 926,
        "canary": gate,
        "preflight": initial,
        "paid_usd_from_receipts": bill["usd_from_provider_usage"],
        "confirmed_submitted": bill["confirmed_submitted"],
        "reconciled_including_dependency_skips": done,
        "total": bill["total"],
        "by_arm": bill["by_arm"],
        "by_round": bill["by_round"],
        "unknown_usage": bill["unknown_usage"],
        "tests": tests,
        "blocks": {k: v for k, v in cov.items() if k != "per_paper"},
        "manifest_sha256": inv["manifest_sha256"],
        "cohort_results": {},
        "case_counts": {k: len(v) for k, v in cases.items()},
    }
    for c in ("main", "pdf"):
        summary["cohort_results"][c] = {
            a: {
                f: {
                    "n": m["scored_n"],
                    **m["metrics"]["pooled_within_edition"]["arms"][f],
                    "full_auc_bounds": m["full_denominator_auc"]["bounds"],
                    "paired": {base: d["pooled"]["delta"] for base, d in m["paired"].items()},
                }
                for f, m in v["methods"].items()
            }
            for a, v in ev[c]["arms"].items()
        }
    summary["file_sha256"] = {
        f: digest(RUN / f)
        for f in (
            "evaluation.json",
            "billing-reconciliation.json",
            "audit/cases.json",
            "audit/block-coverage.json",
            "audit/tests.json",
            "audit/v1-original-order.json",
        )
    }
    original_v1 = read(RUN / "audit/v1-original-order.json")
    summary["formal_v1_status"] = (
        "available"
        if original_v1["checks"]["strict_valid"]
        else (
            "unavailable_generation_order"
            if original_v1["available"] == original_v1["expected"]
            else "pending"
        )
    )
    summary["paid_jobs_status"] = status
    summary["v1_original_order"] = {k: v for k, v in original_v1.items() if k != "originals"}
    summary["v1_order_normalized_sensitivity"] = {
        c: ev[c]["v1_order_normalized_sensitivity"]["metrics"] for c in ("main", "pdf")
    }
    summary["archived_v1_overlap"] = archived_v1_overlap(roster, ev)
    if status == "complete":
        from .closeout import closeout

        summary["closeout"] = closeout(ev, bill)
        summary["file_sha256"]["audit/closeout.json"] = digest(RUN / "audit/closeout.json")
    if (RUN / "audit/case-readings.json").is_file():
        summary["file_sha256"]["audit/case-readings.json"] = digest(RUN / "audit/case-readings.json")
    write(RUN / "summary.json", summary)
    total = bill["total"]
    dollars = bill["usd_from_provider_usage"]
    lines = [
        "# Stage 1B 全文评价实验",
        "",
        f"锁定 117 篇、926 张截止前文献卡及 40 篇重跑子集。计划 {len(manifest)} 条，服务端确认提交 {bill['confirmed_submitted']} 条，已有用量回执 {total['usage_receipts']} 条。按回执对账 {dollars} 美元，硬上限 65 美元。",
    ]
    if stop:
        lines += ["", f"停止于 {stop['action']}。{stop['reason']}。"]
    if original_v1["available"] and not original_v1["checks"]["strict_valid"]:
        n = original_v1["checks"]
        lines += [
            "",
            f"**原始 V1 顺序核验。** 回收 {original_v1['available']} 条，旧 V1 要求先生成保留意见，再生成评分。1A 冻结报文的 schema 属性按字母排序，服务器原始文本中有 {n['reservations_before_judgments']} 条满足先后顺序。严格有效 V1 为 0。保留所有原始答案，正文四臂使用各自独立的评分规则。[逐条核验](audit/v1-original-order.json)",
        ]
    if status == "complete":
        lines.extend(headline(ev))
    if bill["unknown_usage"]:
        lines += ["", f"仍有 {len(bill['unknown_usage'])} 条缺少服务端用量。账本预留继续覆盖未核实费用。"]
    lines += [
        "",
        "## 预算与完成率",
        "",
        f"本地预期 {inv['expected_usd']} 美元。官方首轮计数 {initial['official_counted']}/902，逐条按最严输入价和满额输出合计 "
        + ("$" + initial["official_full_cap"] if initial["official_full_cap"] else "尚无完整上界")
        + "。真实 claims 绑定后的已花加预留为 "
        + ("$" + initial["real_bound_cap"] if initial["real_bound_cap"] else "待取得")
        + "。",
        "",
        f"付费作业 {sum(bool(j['job_id']) for j in bill['provider_jobs'])} 批。用量按普通、缓存、写缓存与输出 token 对账。B、D 共用 claims，只收取一次前置费用。单次阅读成本按有用量的回执计算。",
        "",
        "请求使用默认 30 分钟缓存。常规长度 Batch 每百万 token 的输入、读缓存、写缓存和输出分别为 $1、$0.05、$1.25 和 $5。预检把全部输入按写缓存计价。[官方价格](https://developers.openai.com/api/docs/pricing) · [缓存计费](https://developers.openai.com/api/docs/guides/prompt-caching)",
    ]
    breakdown = []
    if total["usage_receipts"]:
        diffs = "，".join(
            f"{n} 条相差 {int(d):+d} token"
            for d, n in sorted(bill["charged_minus_counted_tokens"].items(), key=lambda z: int(z[0]))
        )
        lines += ["", "实收输入减去官方预检输入的逐条核对结果为 " + diffs + "。"]
    for key, v in sorted(bill["by_round"].items()):
        st = v["transport"]
        breakdown.append(
            [
                key,
                v["planned"],
                v["confirmed_submitted_with_receipt"],
                st.get("completed", 0),
                v["scored"],
                st.get("incomplete", 0),
                v["abstained"],
                str(v["recognized_direct"]) + " / " + percent(v["recognized_fraction_of_submitted"]),
                v["upstream_recognized"],
                fmt(v["mean_input"], 0),
                fmt(v["mean_output"], 0),
                fmt(v["mean_usd_per_billed_read"], 4),
                fmt(v["mean_usd_with_own_claims"], 4),
                fmt(float(v["actual_usd"]), 4),
            ]
        )
    table(
        lines,
        [
            "臂与轮次",
            "计划",
            "确认提交",
            "格式完成",
            "有效评分/选位",
            "截断",
            "弃权含上游",
            "直接认出 / 已提交",
            "上游认出",
            "均输入 token",
            "均输出 token",
            "每读美元",
            "含本篇前置美元",
            "小计美元",
        ],
        breakdown,
    )
    lines.extend(
        [
            "金丝雀"
            + (
                f" {gate['requests']} 条，异常 {gate['abnormal']} 条，{'通过' if gate['pass'] else '已停止'}。"
                if gate
                else "尚无回执。"
            ),
            "",
            f"初始清单 SHA-256 为 {inv['manifest_sha256']}。实账、未决预留、作业编号和每条技术状态见[账单对账](billing-reconciliation.json)。",
        ]
    )
    if stop and not (root / "remainder-plan.json").exists():
        lines.extend(
            [
                "",
                "## 停止时的可评测范围",
                "",
                "正式余批尚未放行。已返回的金丝雀仅用于验证截断、格式和失败率，无法支持两个完整队列的效应估计或 40 篇的稳定性结论。",
                "",
                f"{cov['papers']}/117 份包通过正文覆盖复查，可引文字块 {cov['totals']['eligible']} / {cov['totals']['textual']}。单元测试 {tests['passed']}/{tests['tests']}。",
                "",
                "[完整逐条账单](billing-reconciliation.json) · [机器摘要](summary.json) · [已观测评测](evaluation.json) · [逐篇块覆盖](audit/block-coverage.json)",
            ]
        )
        write(RUN / "report.md", ("\n".join(lines) + "\n").encode(), raw=True)
        return summary
    for cohort, label in (
        ("main", "主队列 · ICLR 2023 同届同载体（100 篇）"),
        ("pdf", "原生 PDF 伴随队列（17 篇）"),
    ):
        h = ev["anchors"][cohort]
        info = h["human"]["pooled_within_edition"]
        lines.extend(
            [
                "",
                "## " + label,
                "",
                f"人类分半 ρ {fmt(info['split_half_rho'])}，两两 ρ {fmt(info['pair_rho'])}，均分录拒 AUC {fmt(info['mean_auc'])}，单人 AUC {fmt(h['single_reviewer_auc']['pooled_within_edition'])}。",
            ]
        )
        render_scores(lines, ev[cohort])
        if cohort == "pdf":
            lines += [
                "",
                "### ICLR 2025 原生 PDF（13 篇）",
                "",
                f"同届人类两两 ρ 为 {fmt(h['human']['editions']['ICLR-2025']['pair_rho'])}。本表沿用伴随队列折外预测，仅在 2025 届内结算。",
            ]
            render_scores(lines, ev[cohort], "ICLR-2025")
    lines += [
        "",
        "### 原始 V1 忽略字段顺序的敏感性",
        "",
        "只在离线核验时重排同一份已生成 JSON 的字段，继续检查原评分、半分解释、证据编号、逐字定位及弃权。该处理无法还原作答时的先后次序。下表独立于严格 V1 对照。",
    ]
    sensitivity = []
    for c in ("main", "pdf"):
        ss = ev[c]["v1_order_normalized_sensitivity"]
        e = ss["metrics"]["pooled_within_edition"]
        z = e["arms"]["V1_order_normalized"]
        sensitivity.append(
            [
                c,
                "原始引言，离线重排",
                e["n"],
                interval(z["rho_mean"]),
                fmt(z["rho_one_reviewer"]),
                interval(z["auc"]),
                "—",
                "—",
            ]
        )
        for a in ARMS:
            q = ss["paired_arms"][a]["equal"]["pooled"]
            sensitivity.append(
                [
                    c,
                    a + " 七维均分",
                    q["n"],
                    interval(q["treatment"]["rho_mean"]),
                    fmt(q["treatment"]["rho_one_reviewer"]),
                    interval(q["treatment"]["auc"]),
                    interval(q["delta"]["rho_mean"]),
                    interval(q["delta"]["auc"]),
                ]
            )
    table(
        lines,
        ["队列", "计分", "N", "ρ 均分", "ρ 单人", "AUC", "Δρ 对离线重排", "ΔAUC 对离线重排"],
        sensitivity,
    )
    lines += [
        "",
        "### 历史 screen 的已验证 V1 锚点",
        "",
        "另取 1A 已登记的旧 V1 有效评分，仅在原 screen 重叠稿上和当前四臂七维均分逐篇配对。该对照来自另一批历史调用。",
    ]
    old_rows = []
    for c, arms in summary["archived_v1_overlap"]["cohorts"].items():
        for a, pairs in arms.items():
            p = pairs["pooled"]
            old_rows.append(
                [
                    c,
                    a,
                    p["n"],
                    fmt(p["reference"]["rho_mean"]),
                    fmt(p["reference"]["auc"]),
                    interval(p["delta"]["rho_mean"]),
                    interval(p["delta"]["auc"]),
                ]
            )
    table(
        lines,
        ["队列", "当前臂", "配对数", "历史 V1 ρ", "历史 V1 AUC", "同篇 Δρ [95%]", "同篇 ΔAUC [95%]"],
        old_rows,
    )
    lines += [
        "",
        "### 四个风险等级提供的额外信息",
        "",
        "下表比较同臂、同篇、同一折划分下的两次校准，差值为加入四轴后的结果减去仅用七维的结果。",
    ]
    incremental = []
    for c in ("main", "pdf"):
        for arm in ("B", "D"):
            p = ev[c]["arms"][arm]["methods"]["oof_ridge_plus_risks"]["paired"]["same_arm_ridge"][
                "pooled"
            ]
            incremental.append(
                [
                    c,
                    arm,
                    p["n"],
                    interval(p["delta"]["rho_mean"]),
                    interval(p["delta"]["rho_one_reviewer"]),
                    interval(p["delta"]["auc"]),
                ]
            )
    table(lines, ["队列", "臂", "同篇 N", "Δρ 均分 [95%]", "Δρ 单人 [95%]", "ΔAUC [95%]"], incremental)
    lines += [
        "",
        "合并时只比较同届论文。B/D 扩展 Ridge 把四轴风险的 none/minor/major 编为 0/1/2，uncertain 用当折训练均值填补。配对差只用两臂共同有效的论文。区间按届次、档次分层，以论文为单位重抽 1,999 次，固定已得到的折外预测。",
        "",
        "### 缺测与全分母",
        "",
    ]
    missing = []
    for c in ("main", "pdf"):
        for a, v in ev[c]["arms"].items():
            m = v["methods"]["V1" if a == "V1" else "equal"]
            bounds = m["full_denominator_auc"]
            missing.append(
                [
                    c,
                    a,
                    m["scored_n"],
                    m["eligible_n"] - m["scored_n"],
                    str(bounds["observed_pairs"]) + "/" + str(bounds["all_pairs"]),
                    " – ".join(fmt(x) for x in bounds["bounds"]) if bounds["bounds"] else "—",
                ]
            )
    table(lines, ["队列", "臂", "有效", "缺测", "可比录拒对 / 全部", "全分母 AUC 保守界"], missing)
    lines += [
        "Spearman 使用有评分的论文。缺失稿的秩未知。AUC 界把缺失的同届录拒对全部按错误或正确计；两份已观测分数相同时计半分。"
    ]
    render_diagnostics(lines, ev, cov, cases)
    lines += [
        "",
        "## 复核记录",
        "",
        f"单测 {tests['passed']}/{tests['tests']}。队列锁 {COHORT_SHA}，前作卡 {CARDS_SHA}。评测沿用 1A 冻结队列和版本。",
        "",
        "离线复算命令为 `.venv/bin/python -B -m evaluation.fulltext_ruler.stage1b report`。V1 按原引言规则汇总，A–D 各维与直接综合分均为 1–10 分。",
        "",
        "[机器摘要](summary.json) · [完整评测与折外分割](evaluation.json) · [账单对账](billing-reconciliation.json) · [单元测试](audit/tests.json)",
    ]
    write(RUN / "report.md", ("\n".join(lines) + "\n").encode(), raw=True)
    print(status, "submitted", bill["confirmed_submitted"], "usage USD", dollars, flush=True)
    return summary


def render_diagnostics(lines, ev, cov, cases):
    lines += [
        "",
        "## 重跑稳定性与分布",
        "",
        "在锁定的 40 篇上计算。SEM = √[平均 (r2−r1)² / 2]，表示一次评分的组内测量误差。95% 半宽为 1.96 × SEM。K=2 与 K=1 使用相同的可配对论文。",
    ]
    stab = []
    disp = []
    for a, v in ev["main"]["arms"].items():
        for f, m in v["methods"].items():
            if a == "V1":
                continue
            s = m["stability"]
            k = m["k2_vs_k1"]["pooled"]
            j = s["jump_ge_1"]
            ci = j["wilson95"] or [None, None]
            stab.append(
                [
                    a,
                    f,
                    s["paired"],
                    fmt(s["mean_absolute_difference"]),
                    percent(j) + " [" + ", ".join(percent(x) for x in ci) + "]",
                    percent(s["jump_ge_0_5"]),
                    fmt(s["SEM"]),
                    fmt(s["halfwidth95"]),
                    fmt(s["rho"]),
                    interval(k["delta"]["rho_mean"]),
                    interval(k["delta"]["auc"]),
                ]
            )
        items = dict(v.get("dimension_distributions", {}))
        items.update({k: m["distribution"] for k, m in v["methods"].items()})
        for name, d in items.items():
            disp.append(
                [
                    a,
                    name,
                    d["n"],
                    fmt(d.get("mean")),
                    fmt(d.get("sd")),
                    fmt(d.get("iqr")),
                    percent(d.get("modal_share")),
                ]
            )
    table(
        lines,
        [
            "臂",
            "计分",
            "配对数",
            "MPAD",
            "跳≥1 [Wilson 95%]",
            "跳≥0.5",
            "SEM",
            "95% 半宽",
            "r1–r2 ρ",
            "K2−K1 Δρ",
            "K2−K1 ΔAUC",
        ],
        stab,
    )
    table(lines, ["主队列首跑", "维度/总分", "有效数", "均值", "标准差", "IQR", "众数占比"], disp)
    lines += [
        "",
        "## 程序引文审计",
        "",
        f"对 117/117 份匿名包完成正文与附录复查。{cov['totals']['textual']} 个文字块中有 {cov['totals']['eligible']} 个可引（{percent(cov['eligible_of_textual'])}），含附录的稿件共 {cov['papers_with_appendix']} 篇。跨边界混合块按原文字符位置归段。[逐篇块覆盖](audit/block-coverage.json)",
        "",
        "分母为返回 scored 且符合结构的作答，包含外部 ID 错误的评分尝试。块内精确要求指定块恰好命中一次。全稿唯一还要求该短引没有出现在其他块。严格子集要求所有短引均位于主体或附录，且全部外部 ID 合法。",
    ]
    aud = []
    for c in ("main", "pdf"):
        for a in ARMS:
            for r, d in ev[c]["arms"][a]["citation_audit"].items():
                if not d["score_attempts"]:
                    continue
                z = d["locations"]
                pr = d["prior_ids_legal"]
                aud.append(
                    [
                        c,
                        a,
                        r,
                        d["score_attempts"],
                        d["quotes"],
                        percent(d["block_exact"]),
                        percent(d["global_unique"]),
                        z.get("main", 0),
                        z.get("appendix", 0),
                        d["quotes"] - z.get("main", 0) - z.get("appendix", 0),
                        percent(d["all_block_exact"]),
                        percent(d["strict_papers"]),
                        f"{pr['count']}/{pr['denominator']}" if pr["denominator"] else "—",
                    ]
                )
    table(
        lines,
        [
            "队列",
            "臂",
            "轮",
            "稿数",
            "短引数",
            "块内精确",
            "全稿唯一",
            "主体",
            "附录",
            "其余/未命中",
            "全篇块内精确",
            "严格全过",
            "合法外部 ID",
        ],
        aud,
    )
    lines += [
        "",
        "### 全部短引在指定块内精确命中的敏感性",
        "",
        "本表只要求全部短引在所报块中逐字唯一命中。若再要求均位于主体或附录，可对照核心成绩表的严格引文列。",
    ]
    exact_rows = []
    for c in ("main", "pdf"):
        for a in ARMS:
            for f, m in ev[c]["arms"][a]["methods"].items():
                x = m["all_block_exact_sensitivity"]["metrics"]["pooled_within_edition"]
                z = x["arms"][f]
                exact_rows.append([c, a, f, x["n"], interval(z["rho_mean"]), interval(z["auc"])])
    table(lines, ["队列", "臂", "计分", "同篇 N", "ρ 均分 [95%]", "AUC [95%]"], exact_rows)
    lines += [
        "",
        "## 典型成败案例",
        "",
        "在同届配对稿上比较 A 与 C/D 七维均分相对人类均分的百分位绝对误差。纠偏案例同时要求该稿原分实际向早评名次方向移动。两队列各取改善最大、仍偏离最大的两篇，去重并核对匿名块与前作。此处误差仅指偏离早评排序，单篇差异也包含独立重跑波动。",
    ]
    notes = optional(RUN / "audit/case-readings.json")
    if notes and (
        notes.get("cases_sha256") != digest(RUN / "audit/cases.json")
        or set(notes.get("notes", {})) != {v["blind_id"] for group in cases.values() for v in group}
    ):
        raise ValueError("case notes do not match frozen case evidence")
    for kind, title in (("improved", "向人类均分纠偏"), ("remaining_error", "仍有较大偏差")):
        lines += ["", "### " + title, ""]
        if not cases[kind]:
            lines.append("当前回执中无符合条件的案例。")
        for v in cases[kind]:
            q = " ".join(v["quote"].split())[:145]
            terms = ", ".join(v["matched_terms"]) or "见冻结卡摘要"
            lines.append(
                f"- {v['edition']} · {v['blind_id']}（{v['tier']}）。人类均分 {fmt(v['human_mean'],2)}，A {fmt(v['A_equal'],2)}，{v['arm']} {fmt(v['with_prior_equal'],2)}。名次百分位由 {percent(v['A_percentile'])} 到 {percent(v['with_prior_percentile'])}，人类为 {percent(v['human_percentile'])}。正文 {v['block_id']}「{q}」，前作 {v['prior_work_id']} 匹配词为 {terms}。"
            )
            if notes:
                lines.append("  " + notes["notes"][v["blind_id"]])
    lines += ["", "逐条短引、比较理由及对应的前作冻结摘要见[案例证据](audit/cases.json)。"]


def headline(ev):
    main = ev["main"]["arms"]
    out = ["", "## 主要发现", ""]
    vals = {}
    for a in ("V1", *ARMS):
        f = "V1" if a == "V1" else "equal"
        vals[a] = main[a]["methods"][f]["metrics"]["pooled_within_edition"]["arms"][f]
    for a in ("A", "B", "C", "D"):
        m = main[a]["methods"]["equal"]
        p = m["paired"]["V1" if a == "A" else "A"]["pooled"]
        base = "V1" if a == "A" else "A"
        sentence = f"- 主队列 {a} 的七维均分在人类均分上的 ρ 为 {fmt(vals[a]['rho_mean'])}，录拒 AUC 为 {fmt(vals[a]['auc'])}。"
        if p["n"]:
            sentence += f"与 {base} 共同有效的 {p['n']} 篇上，Δρ 为 {interval(p['delta']['rho_mean'])}，ΔAUC 为 {interval(p['delta']['auc'])}。"
        out.append(sentence)
    paired = []
    for a in ARMS:
        p = main[a]["methods"]["equal"]["k2_vs_k1"]["pooled"]
        d = p["delta"]
        if d["rho_mean"]["value"] is not None and d["auc"]["value"] is not None:
            paired.append((a, d["rho_mean"]["value"], d["auc"]["value"]))
    if paired:
        out.append(
            "- 将两次七维均分取平均后，各臂相对首跑的 Δρ / ΔAUC 为 "
            + "，".join(f"{a} {x:+.3f} / {y:+.3f}" for a, x, y in paired)
            + "。各臂的配对数量与区间见稳定性表。"
        )
    sample = ev["pdf"]["arms"]
    rho = [
        sample[a]["methods"]["equal"]["metrics"]["editions"]
        .get("ICLR-2025", {})
        .get("arms", {})
        .get("equal", {})
        .get("rho_one_reviewer", {})
        .get("value")
        for a in ARMS
    ]
    if all(x is not None for x in rho):
        human = ev["anchors"]["pdf"]["human"]["editions"]["ICLR-2025"]["pair_rho"]["value"]
        out.append(
            f"- ICLR 2025 原生 PDF 子集，四臂七维均分对单个人评的 ρ 范围为 {fmt(min(rho))} 到 {fmt(max(rho))}，同批人类两两 ρ 为 {fmt(human)}。子集共 13 篇。"
        )
    return out
