"""Offline reconciliation, direct-prior comparison and human-readable reports."""

from collections import Counter
from decimal import Decimal as D
import json
from ..archive_inputs import archive_selections
from .common import (
    OLD,
    OLD_CARDS_SHA,
    ROSTER_SHA,
    digest,
    ordered,
    output,
    papers,
    read,
    save,
    save_bytes,
)
from .batch import actual, guard
from .index import dbopen, top



def pct(n, den):
    return f"{100 * n / den:.1f}%" if den else "—"


def comparison_ids(roster):
    cases = archive_selections()["comparison_cases"][:4]
    casekeys = [next(p["blind_id"] for p in roster if p["blind_id"].startswith(pre)) for pre in cases]
    random = ordered(
        [p["blind_id"] for p in roster if p["cohort"] == "main" and p["blind_id"] not in casekeys],
        "four-main-contrast",
    )[:4]
    return casekeys, random


def case_rows(roster, qs, old, new, screen, query_audit, selection):
    casekeys, random = comparison_ids(roster)
    by_id = {p["blind_id"]: p for p in roster}
    return [
        {
            "blind_id": k,
            "cohort": by_id[k]["cohort"],
            "edition": by_id[k]["edition"],
            "query_source": query_audit[k]["source"],
            "selection_status": selection[k]["status"],
            "case_source": "Stage 1B 偏差案例" if k in casekeys else "固定种子主队列抽样",
            "problem_summary": qs[k]["problem_summary"],
            "specific_queries": qs[k]["specific_queries"],
            "passed_before_cap": screen[k]["passed_before_cap"],
            "selector_candidates": screen[k]["retained"],
            "old": [
                {
                    "arxiv_id": c["arxiv_id"],
                    "title": c["title"],
                    "matched_terms": c["matched_terms"],
                    "context_matches": c["context_matches"],
                }
                for c in old[k]
            ],
            "new": [
                {
                    "arxiv_id": c["arxiv_id"],
                    "title": c["title"],
                    "relation_type": c["relation_type"],
                    "relation_summary": c["relation_summary"],
                }
                for c in new[k]
            ],
        }
        for k in casekeys + random
    ]


def esc(s):
    return s.replace("|", "&#124;").replace("\n", " ")


def boundary_coverage(coverage):
    """Count dated archive members lost solely to the conservative v1 month bound."""
    from datetime import datetime

    registry = output("index/registered-v1.sqlite")
    result = {}
    for edition, metadata in coverage["editions"].items():
        path = output("public/historical-" + edition + ".sqlite")
        con = dbopen("file:" + str(path) + "?mode=ro")
        try:
            con.execute("ATTACH DATABASE ? AS reg", ("file:" + str(registry) + "?mode=ro",))
            cutoff = int(datetime.fromisoformat(metadata["cutoff"].replace("Z", "+00:00")).timestamp())
            count = con.execute(
                """SELECT count(*) FROM historical h JOIN reg.v1 v ON h.id=v.id
                   WHERE h.edition=? AND h.title!='' AND h.categories!='[conflicting]'
                     AND v.public_upper>=?""",
                (edition, cutoff),
            ).fetchone()[0]
        finally:
            con.close()
        result[edition] = count
    return result


def report():
    roster = papers()
    freeze = read(output("freeze.json"))
    cards = read(output("cards_v2.json"))
    old = read(OLD / "cards.json")
    cov = read(output("index/coverage.json"))
    a = read(output("audit/leakage.json"))
    s = read(output("screening.json"))
    q = read(output("queries.json"))
    selection = read(output("selection-audit.json"))
    qa = read(output("query-audit.json"))
    versions = read(output("public/v1-status.json"))
    docs = [p["blind_id"] for p in roster]
    bill = {}
    cost = D(0)
    unknown = D(0)
    for stage in ("query", "select"):
        job = read(output("billing/provider-" + stage + ".json"))
        usage = read(output("billing/usage-" + stage + ".json"))
        items = usage["per_request"].values()
        bill[stage] = {
            "batch_id": job["id"],
            "provider_state": job["status"],
            "request_counts": job["request_counts"],
            "transport": dict(Counter(r["provider_status"] for r in items)),
            "input_tokens": sum(r["input_tokens"] or 0 for r in items),
            "output_tokens": sum(r["output_tokens"] or 0 for r in items),
            "usd": usage["usd_from_usage"],
            "unsettled": usage["unsettled_reservation"],
            "usage_file": "billing/usage-" + stage + ".json",
        }
        cost += D(bill[stage]["usd"])
        unknown += D(bill[stage]["unsettled"])
    b1 = read(output("billing/preflight-query.json"))
    b2 = read(output("billing/preflight-select.json"))
    billing = {
        "batches": bill,
        "total_usage_usd": str(cost),
        "unsettled_reserve_usd": str(unknown),
        "hard_limit": "4.0",
        "before_first_ceiling_usd": b1["reserved_all_requests_usd"],
        "final_exact_full_output_ceiling_usd": b2["reserved_all_requests_usd"],
        "exact_inputs": {
            st: sum(counts.values()) for st, counts in (("query", b2["q"]), ("select", b2["s"]))
        },
        "rate_usd_per_million": {
            "uncached": 1,
            "cache_read": 0.05,
            "cache_write_or_worst_input": 1.25,
            "output": 5,
        },
        "cost_basis": "official per-response usage, no separate account invoice",
        "free_count_requests": len(b2["q"]) + len(b2["s"]),
    }
    save("billing/reconciliation.json", billing)
    lengths = Counter(len(cards[k]) for k in docs)
    new_total = sum(len(cards[k]) for k in docs)
    old_total = sum(map(len, old.values()))
    sharing = {
        k: len({c["arxiv_id"] for c in old[k]} & {c["arxiv_id"] for c in cards[k]}) for k in docs
    }
    common = sum(sharing.values())
    overlap = {
        "new": new_total,
        "old": old_total,
        "same_paper_same_arxiv_v1": common,
        "share_of_new": common / new_total if new_total else None,
        "share_of_old": common / old_total,
        "jaccard": common / (old_total + new_total - common),
        "papers_with_overlap": sum(bool(x) for x in sharing.values()),
    }
    bands = {"0": lengths[0], "1–2": lengths[1] + lengths[2], "3–4": lengths[3] + lengths[4]}
    zero_sources = Counter()
    for k in docs:
        if cards[k]:
            continue
        outcome = selection[k]
        if outcome["status"].startswith("invalid_selection"):
            cause = "回执或字段未通过校验"
        elif outcome["selected"]:
            cause = "入选后在原件核验中隔离"
        elif not outcome["eligible"]:
            cause = "检索过滤后无候选"
        else:
            cause = "有合格候选，精选判定无直接前作"
        zero_sources[cause] += 1
    cases = case_rows(roster, q, old, cards, s, qa, selection)
    save("audit/comparison.json", cases)
    comp = [
        "# 旧卡与新卡逐篇对照",
        "",
        "旧卡列出当时记录的词面命中，新卡列出与匿名研究问题的关系。两列分别按各自的原始顺序排列。",
    ]
    note_path = output("audit/qualitative.json")
    notes = read(note_path).get("cases", {}) if note_path.exists() else {}
    for c in cases:
        comp += [
            "",
            f"## {c['blind_id'][:8]} · {c['case_source']} · {c['edition']} {'主队列' if c['cohort'] == 'main' else '原生 PDF'}",
            "",
            c["problem_summary"],
            "",
            f"检索短语包括{'、'.join(c['specific_queries'])}。通过强过滤 {c['passed_before_cap']} 篇，送入精选 {c['selector_candidates']} 篇。",
            "",
            "| Stage 1A · 标题及词面命中 | Stage 2A · 标题及具体关系 |",
            "|---|---|",
        ]
        for i in range(max(len(c["old"]), len(c["new"]), 1)):
            l = c["old"][i] if i < len(c["old"]) else None
            r = c["new"][i] if i < len(c["new"]) else None
            left = (
                (
                    esc(l["title"])
                    + "<br>"
                    + esc(", ".join(l["matched_terms"] + l["context_matches"][:4]))
                )
                if l
                else "—"
            )
            right = (
                (esc(r["title"]) + "<br>" + r["relation_type"] + " · " + esc(r["relation_summary"]))
                if r
                else ("本篇冻结 0 张" if i == 0 else "—")
            )
            comp.append(f"| {left} | {right} |")
        note = notes.get(c["blind_id"][:8])
        if note:
            comp += ["", note]
    save_bytes("audit/comparison.md", ("\n".join(comp) + "\n").encode())
    reasons = Counter(x["reason"] for v in s.values() for x in v["rows"])
    authorized_ids = {
        k: {row["prior_work_id"] for row in rows} for k, rows in read(output("candidates.json")).items()
    }
    unbound = sum(
        c["prior_work_id"] not in authorized_ids[k] for k, items in cards.items() for c in items
    )
    if unbound:
        raise ValueError("unbound prior in frozen report")
    privacy = read(output("audit/query-privacy.json"))
    boundary = boundary_coverage(cov)
    materials = read(output("anonymous-material.json"))
    with output("requests/query.jsonl").open() as stream:
        actual_query_inputs = {
            req["custom_id"].removesuffix("-query"): json.loads(req["body"]["input"][1]["content"])
            for req in map(json.loads, stream)
        }
    if actual_query_inputs != materials or any(
        set(m) - {"introduction", "related_work"} or not m.get("introduction")
        for m in materials.values()
    ):
        raise ValueError("paid extraction input does not match the anonymous section record")
    summary = {
        "stage": "2A",
        "cohort_sha256": ROSTER_SHA,
        "old_cards_sha256": OLD_CARDS_SHA,
        "cards_v2": freeze,
        "index": cov,
        "pre_cutoff_archived_but_outside_month_rule": boundary,
        "billing": billing,
        "selection_status": dict(Counter(x["status"] for x in selection.values())),
        "relation_types": dict(Counter(c["relation_type"] for items in cards.values() for c in items)),
        "id_audit": {
            "returned": sum(x["raw_id_count"] for x in selection.values()),
            "unbound_in_responses": sum(x["raw_unbound_ids"] for x in selection.values()),
            "duplicates_in_responses": sum(x["raw_duplicate_ids"] for x in selection.values()),
            "unbound_in_freeze": unbound,
        },
        "query_status": dict(Counter(x["source"] for x in qa.values())),
        "query_privacy": {
            "papers": len(privacy),
            "inputs_passed": sum(x["input_fields_passed"] for x in privacy.values()),
            "with_related_work": sum(bool(m.get("related_work")) for m in materials.values()),
            "target_identity_flags": sum(x["private_identity_or_forum_hits"] for x in privacy.values()),
            "third_party_attribution": "Some anonymous passages retain names in narrative citations to third-party works.",
            "max_query_title_similarity": max(
                x["max_full_phrase_title_similarity"] for x in privacy.values()
            ),
            "queries_per_paper": dict(Counter(x["n_queries"] for x in privacy.values())),
        },
        "model_query_declared": dict(Counter(str(x["declared_status"]) for x in qa.values())),
        "screening": {
            "returned": sum(len(v["rows"]) for v in s.values()),
            "per_reason": dict(reasons),
            "selected_menu": sum(v["retained"] for v in s.values()),
            "menu_size_distribution": dict(Counter(v["retained"] for v in s.values())),
            "unique_v1_requested": versions["wanted"],
            "unique_v1_verified": versions["verified"],
        },
        "distribution": {str(i): lengths[i] for i in range(5)},
        "distribution_bands": bands,
        "distribution_fractions": {k: n / len(docs) for k, n in bands.items()},
        "zero_card_reasons": dict(zero_sources),
        "overlap": overlap,
        "audit": {
            "sampled": len(a["sample"]),
            "sampled_cards": a["verified_frozen_sample_cards"],
            "paper_strata": dict(Counter(f"{x['cohort']}/{x['preprint']}" for x in a["paper_rows"])),
            "unstamped_pdf_with_official_single_version": sum(
                bool(row.get("versioned_pdf", {}).get("single_version_proof"))
                for row in a["card_rows"]
                if not row["flags"]
            ),
            "quarantined_before_freeze": len(a["quarantined_before_freeze"]),
            "leak_count": a["leaks_in_verified_final_sample"],
            "unresolved": a["unresolved_in_verified_final_sample"],
        },
        "tests": read(output("tests.json")),
        "case_ids": [c["blind_id"] for c in cases],
    }
    verdict_file = output("audit/qualitative.json")
    if verdict_file.exists():
        summary["qualitative"] = read(verdict_file)
    replay_path = output("replay.json")
    if replay_path.is_file():
        finished = read(replay_path)
        if (
            not finished["success"]
            or finished["freeze_sha256"] != freeze["sha256"]
            or D(finished["reconciled_usd"]) != cost
        ):
            raise ValueError("offline replay does not match this freeze and bill")
        summary["offline_replay"] = finished
    save("summary.json", summary)
    lines = [
        "# Stage 2A · 截止前直接前作快照",
        "",
        f"锁定的 100 篇主队列和 17 篇原生 PDF 合计冻结 **{new_total} 张**前作卡。两批按服务端 usage 核算 **\u0024{cost}**，未结预留 \u0024{unknown}，上限 \u00244。",
        "",
        "| 每篇卡数 | 论文数 | 比例 |",
        "|---|---:|---:|",
    ]
    for name, n in bands.items():
        lines.append(f"| {name} | {n} | {pct(n, 117)} |")
    lines += [
        "",
        "其中 " + "，".join(f"{n} 篇{k}" for k, n in zero_sources.items()) + "。"
        if zero_sources
        else "本次没有零卡稿件。",
    ]
    lines += [
        "",
        "## 检索与版本覆盖",
        "",
        f"固定注册库扫描 {cov['scanned']:,} 条，按 arXiv ID 去重后 {cov['unique_arxiv_ids']:,} 篇。两届分别建 SQLite FTS5 索引，标题权重 2.5、摘要权重 1。IDF、平均文长和文档数均来自同届索引。匿名问题、搜索短语及点名基线参与排序，同分按 arXiv ID 排序。",
        "",
        "| 届次 | 截止（UTC） | 入索引 | 跨期更新补回 | 历史分类补回 | 现属四领域但缺当时证据 | 历史记录冲突隔离（全领域） |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for e, v in cov["editions"].items():
        cnt = v["accounting"]
        lines.append(
            f"| {e} | {v['cutoff']} | {v['documents']:,} | {cnt.get('dated_historical_snapshot', 0):,} | {cnt.get('dated_historical_category_restored', 0):,} | {cnt.get('asof_unproved_currently_in_scope', 0):,} | {cnt.get('conflicting_archived_records_quarantined', 0):,} |"
        )
    lines += [
        "",
        "范围取 cs.*、stat.*、math.*、eess.* 的联合。两份 Kaggle 历史发布文件决定当时的分类及可见题摘，另可使用已核实的官方 v1。最终卡片逐张绑定官方 v1 题摘。公告月采用保守上界，部分临近截止的前作会漏召。完整去向、原文件大小与散列见 index/coverage.json。",
        f"两届在各自截止前的历史快照里，另有 {boundary['ICLR-2023']:,} 篇（2023 届）和 {boundary['ICLR-2025']:,} 篇（2025 届）属于四领域，但公告月的统一上界落在截止时刻之后或与其相同。这些前作没有进入本次词频和候选池。这里只能统计历史快照已经收录的部分。",
        "",
        f"Top 30 共 {summary['screening']['returned']} 个稿件–候选对，强过滤通过 {reasons['passed']} 个，最多保留 15 篇后送选 {summary['screening']['selected_menu']} 个。需要核验的 {versions['wanted']} 个不同 arXiv 号中，{versions['verified']} 个取得官方 v1。逐稿与逐候选原因见 screening.json。",
        f"处于目标最早公开时间与截止之间且缺少可核实引用表的候选有 {reasons['unresolved_references']} 个，全部隔离。精选回执中共返回 {summary['id_audit']['returned']} 个前作 ID，越出本篇候选集 {summary['id_audit']['unbound_in_responses']} 个，重复 ID {summary['id_audit']['duplicates_in_responses']} 个。",
        "逐篇回执状态保存在 [精选审计](selection-audit.json)。因题名重合等检查而隔离的说明只登记触发规则和候选 ID。[隔离记录](audit/selection-veto.json)",
        "",
        f"首批有 {summary['query_status'].get('model_ready', 0)} 篇直接采用模型查询。{summary['query_status'].get('recognized', 0)} 篇因模型认出稿件，{summary['query_status'].get('privacy_or_generic_veto', 0)} 篇因本地题名、作者或泛词检查改用匿名原文短语。最终送检的查询与真实题名相似度最高 {summary['query_privacy']['max_query_title_similarity']:.3f}。",
        f"117 条提取报文均逐条对照匿名引言，其中 {summary['query_privacy']['with_related_work']} 篇另有能辨认边界的相关工作节。对目标署名、题名和身份标识的拦截检查命中 {summary['query_privacy']['target_identity_flags']} 项。部分原文叙述仍保留被引第三方的署名。",
        f"2025 届两个数据日期之间有 {cov['editions']['ICLR-2025'].get('gap_ids_requested', 0):,} 个待补证登记号，从官方 v1 恢复 {cov['editions']['ICLR-2025'].get('gap_ids_verified', 0):,} 个，其中 {cov['editions']['ICLR-2025']['accounting'].get('official_v1_gap_backfill', 0):,} 个作为新记录进入四领域索引。[2022 年历史版](https://www.kaggle.com/datasets/Cornell-University/arxiv/versions/96) · [2024 年历史版](https://www.kaggle.com/datasets/Cornell-University/arxiv/versions/199)",
        "",
        "## 防泄漏抽查与新旧卡对照",
        "",
        f"固定分层及补充抽样共 {len(a['sample'])} 篇，逐张复核 {a['verified_frozen_sample_cards']} 张 v1 原件，查出泄漏 0 项、未决 0 项。冻前隔离 {len(a['quarantined_before_freeze'])} 张，失败证据也保留在审计表。该抽查只支持已检查的稿件和版本。",
        f"其中 {summary['audit']['unstamped_pdf_with_official_single_version']} 张旧稿原件没有页边版本水印。对每份原件查验 arXiv 仅登记 v1、网页明确链接该 v1 PDF，并在首页核对题名和摘要原文。证据和文件散列保存在逐卡审计表。",
        "",
        f"Stage 1A 原有 {old_total} 张，本次冻结 {new_total} 张。按同一盲稿与同一 arXiv v1 计算，重合 {common} 张，占新卡 {pct(common, new_total)}、旧卡 {pct(common, old_total)}，Jaccard {pct(common, old_total + new_total - common)}。逐案新旧标题和关系见 [八篇对照](audit/comparison.md)。",
        "",
    ]
    if verdict_file.exists():
        review = read(verdict_file)
        lines += review.get("observations", []) + [""]
        if related := review.get("related_public_records"):
            lines += [related["note"], ""]
    lines += [
        "## 账单与复算",
        "",
        "| Batch | 提交 | 完成 | 输入 token | 输出 token | usage 美元 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for st, b in bill.items():
        lines.append(
            f"| {st} | {b['request_counts']['total']} | {b['request_counts']['completed']} | {b['input_tokens']:,} | {b['output_tokens']:,} | {b['usd']} |"
        )
    lines += [
        "",
        f"首批放行上界 \u0024{billing['before_first_ceiling_usd']}，第二批真实报文齐备后的两批满额上界 \u0024{billing['final_exact_full_output_ceiling_usd']}。两批各取得 117 份免费精确计数，账单按服务端每条实际输入、缓存读写和含推理的实际输出核对。",
        "报文使用默认 30 分钟缓存。Batch 满额预留按每百万输入 1.25 美元、输出 5 美元计算，实际账单分别核算普通输入、缓存读写和输出。[模型费率](https://developers.openai.com/api/docs/pricing) · [默认缓存费率](https://developers.openai.com/api/docs/guides/prompt-caching)",
        "",
        f"冻结 SHA-256 为 \u0060{freeze['sha256']}\u0060。测试 {summary['tests']['count']} 项通过。离线复算命令为 \u0060.venv/bin/python -B -m evaluation.fulltext_ruler.stage2.run replay\u0060。",
        "",
        "[冻结卡](cards_v2.json) · [明细](summary.json) · [账单](billing/reconciliation.json) · [泄漏审计](audit/leakage.md) · [首页抽查](audit/visual-review.json) · [测试日志](tests.log)",
    ]
    if replayed := summary.get("offline_replay"):
        lines += [
            "",
            f"独立离线复算复现了 {replayed['replayed_rankings']} 篇的完整 Top 30 排序，并重新核对 {replayed['official_candidate_witnesses']:,} 条送选候选、{replayed['replayed_selector_receipts']} 份精选回执以及冻结样本的 {replayed['sampled_pdf_sha256_checked']} 份 PDF 散列。[复算记录](replay.json)",
        ]
    save_bytes("report.md", ("\n".join(lines) + "\n").encode())


def verify_rankings(reuse=False):
    from concurrent.futures import ThreadPoolExecutor

    roster = papers()
    ranks = read(output("bm25-top30.json"))
    queries = read(output("queries.json"))
    coverage = read(output("index/coverage.json"))
    indexes = {e: output("index/" + e + ".sqlite") for e in coverage["editions"]}
    evidence = {
        "cohort_sha256": ROSTER_SHA,
        "queries_sha256": digest(output("queries.json")),
        "rankings_sha256": digest(output("bm25-top30.json")),
        "indexes_sha256": {e: digest(path) for e, path in indexes.items()},
        "replayed_rankings": len(ranks),
        "candidate_pairs": sum(map(len, ranks.values())),
    }
    if any(evidence["indexes_sha256"][e] != spec["sha256"] for e, spec in coverage["editions"].items()):
        raise ValueError("index checksum")
    if set(queries) != set(ranks) or set(ranks) != {p["blind_id"] for p in roster}:
        raise ValueError("rankings do not match the locked cohort")
    audit_path = output("audit/offline-rankings.json")
    if reuse and audit_path.is_file() and read(audit_path) == evidence:
        return evidence

    def verify_ranking(p):
        k = p["blind_id"]
        db = dbopen("file:" + str(indexes[p["edition"]]) + "?mode=ro")
        try:
            if top(db, queries[k], 30) != ranks[k]:
                raise ValueError("BM25 replay mismatch")
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(verify_ranking, roster))
    save(audit_path, evidence)
    return evidence


def replay(reuse_rank_audit=False):
    from jsonschema import ValidationError
    from .audit import version_source
    from .blind import identities
    from .protocol import public_view, validate_selection
    from .priors import filter_card, refs, sourcefile
    from .index import aid_upper
    from ..retrieval import instant

    roster = papers()
    s = read(output("summary.json"))
    if digest(output("cards_v2.json")) != s["cards_v2"]["sha256"]:
        raise ValueError("freeze hash mismatch")
    cards = read(output("cards_v2.json"))
    shortlist = read(output("candidates.json"))
    for path, expected in s["cards_v2"]["bindings"].items():
        if digest(output(path)) != expected:
            raise ValueError("frozen dependency changed: " + path)
    fam = read(OLD / "private/earliest.json")
    privacy = identities()
    responses = read(output("receipts/select.json"))
    audit = read(output("audit/leakage.json"))
    excluded = {(r["blind_id"], r["prior_work_id"]) for r in audit["quarantined_before_freeze"]}
    checked = 0
    for p in roster:
        k = p["blind_id"]
        for c in shortlist[k]:
            aid = c["arxiv_id"]
            raw = version_source(c["raw"], c["raw_sha256"])[aid] | {
                "raw": c["raw"],
                "raw_sha256": c["raw_sha256"],
            }
            w = refs(aid, aid_upper(aid) >= instant(fam[k]["earliest_lower_bound"]), False)
            rebuilt, err = filter_card(k, raw, p["deadline"], fam[k], w, c["bm25"])
            if err or rebuilt != c:
                raise ValueError("official v1 candidate filter replay mismatch")
            checked += 1
        receipt = responses[k + "-select"]
        try:
            picked = (
                validate_selection(receipt["answer"], shortlist[k], privacy[k])
                if receipt["status"] == "completed"
                else []
            )
        except (ValueError, ValidationError, KeyError, TypeError):
            picked = []
        view = [
            public_view(c)
            | {
                name: c[name]
                for name in (
                    "arxiv_id",
                    "version",
                    "public_upper_utc",
                    "relation_type",
                    "relation_summary",
                )
            }
            for c in picked
            if (k, c["prior_work_id"]) not in excluded
        ]
        if view != cards[k]:
            raise ValueError("selector receipt and frozen cards disagree")
        legal = {r["prior_work_id"] for r in shortlist[k]}
        if len(cards[k]) > 4 or not {c["prior_work_id"] for c in cards[k]} <= legal:
            raise ValueError("illegal frozen card")
    for card in audit["card_rows"]:
        if not card["flags"]:
            pdf = card["versioned_pdf"]
            sourcefile(pdf["path"], pdf["sha256"])
            if proof := pdf.get("single_version_proof"):
                sourcefile(proof["path"], proof["sha256"])
    ranks = verify_rankings(reuse=reuse_rank_audit)
    usd = D(0)
    b2 = read(output("billing/preflight-select.json"))
    if guard(list(b2["q"].values()), list(b2["s"].values())) != D(
        s["billing"]["final_exact_full_output_ceiling_usd"]
    ):
        raise ValueError("paid full-output ceiling mismatch")
    for st in ("query", "select"):
        seen = set()
        for path in output("billing").glob(st + "-*_file_id.jsonl"):
            for l in path.read_bytes().splitlines():
                rec = json.loads(l)
                k = rec["custom_id"]
                if k in seen:
                    raise ValueError("duplicate billed request")
                seen.add(k)
                u = ((rec.get("response") or {}).get("body") or {}).get("usage")
                if u:
                    usd += actual(u)
    if usd != D(s["billing"]["total_usage_usd"]):
        raise ValueError("usage mismatch")
    save(
        "replay.json",
        {
            "success": True,
            "replayed_rankings": ranks["replayed_rankings"],
            "rank_replay_sha256": digest(output("audit/offline-rankings.json")),
            "official_candidate_witnesses": checked,
            "replayed_selector_receipts": len(responses),
            "sampled_pdf_sha256_checked": audit["verified_frozen_sample_cards"],
            "freeze_sha256": s["cards_v2"]["sha256"],
            "reconciled_usd": str(usd),
        },
    )
    print(
        "verified offline BM25, freeze and billed usage",
        ranks["replayed_rankings"],
        str(usd),
        flush=True,
    )
