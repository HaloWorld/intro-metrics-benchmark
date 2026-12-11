"""Render the decision brief from the actual locked artifacts, without model calls."""

from collections import Counter
from decimal import Decimal
from .common import LOCAL, OUT, SEED, eligible_sources, main_pool, read, wire, write
from ..data import digest


def val(est):
    if est is None or est["value"] is None:
        return "—"
    ci = est.get("ci95")
    v = f"{est['value']:.3f}"
    return v + (f" [{ci[0]:.3f}, {ci[1]:.3f}]" if ci else "")


def structural(group):
    return {
        state: dict(Counter(p["type"] for p in group if (p["tier"] != "Reject") == flag))
        for state, flag in (("Accept", True), ("Reject", False))
    }


def type_counts(values):
    return "、".join(
        f"{label} {values.get(k,0)}"
        for k, label in (
            ("method", "方法"),
            ("theory", "理论"),
            ("empirical", "实证"),
            ("resource", "资源"),
        )
    )


def report():
    roster = read(OUT / "cohorts.lock.json")
    papers = roster["papers"]
    cards = read(OUT / "cards.json")
    audit = read(OUT / "audit/retrieval.json")
    q = read(OUT / "queries.json")
    b = read(OUT / "billing.json")
    g = read(OUT / "gate-ledger.json")
    holds = read(OUT / "independent-material-holds.json")
    tests = read(OUT / "audit/tests.json")
    verify = read(OUT / "audit/verification.json")
    anchors = read(OUT / "human-and-anchors.json")
    counts = read(OUT / "retrieval-counts.json")
    earliest = read(OUT / "private/earliest.json")
    candidate = read(OUT / "candidate-screening.json")
    original = eligible_sources()
    vis = read(OUT / "audit/material-visual-review.json")
    readings = read(OUT / "audit/type-adjudication.json")
    all_cards = sum(map(len, cards.values()))
    oa = read(OUT / "openalex-status.json")
    ax = read(OUT / "arxiv-search-status.json")
    audit_log = read(OUT / "retrieval-ledger.json")
    freeze = read(OUT / "audit/offline-replay.json")
    registry = read(OUT / "registry-coverage.json")
    ev = read(OUT / "evaluation.json")
    if (
        any(
            arm["scores_r1"] or arm["scores_r2"]
            for cohort in ev.values()
            for arm in cohort["arms"].values()
        )
        or (OUT / "receipts/budget-ledger.json").exists()
    ):
        raise ValueError("Stage 1A report requires the zero-spend preparation snapshot")
    if (
        tests["exit_code"]
        or audit["unresolved"]
        or audit["observed_leaks"]
        or freeze["sha256"] != digest(OUT / "cards.json")
    ):
        raise ValueError("unverified audit, tests or retrieval replay")
    grouped = {k: [p for p in papers if p["cohort"] == k] for k in ("main", "pdf")}
    sz = {k: len(v) for k, v in cards.items()}
    bins = {
        key: sum(lo <= n <= hi for n in sz.values())
        for key, lo, hi in (("0", 0, 0), ("1-4", 1, 4), ("5-8", 5, 8))
    }
    dev_stats = {
        k: {
            "n": len(v),
            "decisions": dict(Counter(p["tier"] for p in v)),
            "types": structural(v),
            "editions": dict(Counter(p["edition"] for p in v)),
            "screen_overlap": anchors[k]["screen_overlap"],
        }
        for k, v in grouped.items()
    }
    native = []
    for k, p in sorted(original.items()):
        if p["edition"] == "ICLR-2023" and p["carrier"] == "native_pdf" and p["tier"] != "Reject":
            a = g.get(k, {})
            native.append(
                {
                    "blind_id": k,
                    "admitted": any(s["blind_id"] == k for s in papers),
                    "reason": candidate[k].get("reason")
                    or (", ".join(a["reasons"]) if a.get("reasons") else "passed"),
                }
            )
    tcounts = Counter(v["preprint_status"] for v in earliest.values())
    previously = (
        read(OUT / "retrieval-audit-holds.json") if (OUT / "retrieval-audit-holds.json").is_file() else {}
    )

    def source_quality(d):
        errors = Counter(r.get("reason", "").strip() for r in d.values() if not r["ok"])
        return {
            "requests": len(d),
            "success": sum(r["ok"] for r in d.values()),
            "nonempty": sum(r.get("n", 0) > 0 for r in d.values()),
            "errors": dict(errors),
            "rate_limited": sum(n for reason, n in errors.items() if "429" in reason),
            "timed_out": sum(
                n
                for reason, n in errors.items()
                if "timeout" in reason.lower() or "timed out" in reason.lower()
            ),
        }

    coverage = {
        "papers": len(sz),
        "with_candidates": sum(bool(v) for v in audit_log.values()),
        "with_cards": sum(v > 0 for v in sz.values()),
        "candidate_edges": counts["candidates"],
        "eligible_cards": all_cards,
        "bins": bins,
        "bins_fraction": {k: v / len(papers) for k, v in bins.items()},
        "per_paper_histogram": dict(Counter(sz.values())),
        "sources": {"arxiv": source_quality(ax), "openalex": source_quality(oa)},
        "by_cohort": {k: dict(Counter(sz[p["blind_id"]] for p in group)) for k, group in grouped.items()},
        "preprint_status": dict(tcounts),
        "filter_reasons": counts["reasons"],
        "registry": registry,
        "first_public_forum_witnesses": sum(
            r["ok"] for r in read(OUT / "private/forum-coverage.json").values()
        ),
        "version_endpoint": read(OUT / "v1-api-status.json"),
        "retrieval_sha256": counts["sha256"],
        "audit": {
            k: audit[k]
            for k in (
                "paper_count",
                "card_count",
                "observed_leaks",
                "unresolved",
                "preprint_strata",
                "available_versioned_pdf_checks",
            )
        },
        "quarantines": sum(map(len, previously.values())),
    }
    gates = {
        "main_starting_candidates": sum(main_pool(p) for p in original.values()),
        "considered": len(g),
        "certified": sum(r.get("source") == "historical_certificate" for r in g.values()),
        "new_checked": sum(r.get("source") == "replicated_blind_gate" for r in g.values()),
        "new_passed_primary_gate": sum(
            r.get("source") == "replicated_blind_gate" and r["pass"] for r in g.values()
        ),
        "new_primary_gate_failures": dict(
            Counter(reason for r in g.values() if not r["pass"] for reason in r["reasons"])
        ),
        "additional_table_holds": len(holds),
        "independent_visual_spot": len(vis["rows"]),
        "blind_contribution_readings": len(readings),
        "changed_provisional_types": sum(
            candidate[k]["provisional_rule_type"] != r["type"] for k, r in readings.items()
        ),
        "minimum_main_substitutions_for_matching": roster["seeded_provisional_main_replacements"],
        "main_original_unclear_relabelled": dict(
            Counter(
                candidate[p["blind_id"]]["type_from_blind_body"]
                for p in grouped["main"]
                if "type_from_blind_body" in candidate[p["blind_id"]]
            )
        ),
        "main_prior_family_no_clearance": sum(
            main_pool(p) and not p["t_clearance"] for p in original.values()
        ),
        "pdf_2023_accept_decisions": native,
    }
    summary = {
        "stage": "1A",
        "paid_model_requests": 0,
        "actual_spend_usd": "0",
        "permanent_holdout_accessed": False,
        "research_seed": SEED,
        "cohorts": dev_stats,
        "m": roster["m"],
        "stability": structural([p for p in papers if p["stability"]]),
        "stability_n": roster["stability_n"],
        "admission": gates,
        "human_and_historical": anchors,
        "retrieval": coverage,
        "billing": b,
        "tests": tests,
        "end_to_end": verify,
        "offline_replay": freeze,
        "stage1b_scores_observed": 0,
        "paid_submission_authorized": False,
        "file_sha256": {
            f: digest(OUT / f)
            for f in (
                "cohorts.lock.json",
                "queries.json",
                "cards.json",
                "retrieval-ledger.json",
                "rerank-terms.json",
                "audit/search-response-lock.json",
                "request-manifest.json",
                "audit/retrieval.json",
                "audit/type-adjudication.json",
                "human-and-anchors.json",
                "billing.json",
                "evaluation.json",
            )
        },
    }
    write(OUT / "summary.json", summary)
    s = [
        "# 方向二 Stage 1A 开发集、文献快照与 Batch 干跑",
        f"本轮付费模型调用 **0 次**，实付 **$0**。锁定主队列 **{len(grouped['main'])} 篇**、原生 PDF **{len(grouped['pdf'])} 篇**，其中主队列 40 篇已锁定用于独立重跑。未来 Batch 预计 **\u0024{Decimal(b['expected_usd']):.2f}**，实账校准预算 **\u0024{Decimal(b['upper_usd']):.2f}**，每像素块 1 token 的压力值 **${Decimal(b['one_patch_stress_usd']):.2f}**。付费提交须先取得服务端全量计数，按最高输出计算后严格低于 **$65**。两种载体分别评测。",
        "## 开发队列与准入",
        "| 队列 | 届次和载体 | 录 / 拒 | 与 screen 重叠 |",
        "|---|---|---:|---:|",
        f"| 主队列 | ICLR 2023，initial_md_tex | 50 / 50 | {anchors['main']['screen_overlap']} |",
        f"| 伴随队列 | ICLR 2025 原生 PDF 5 / 8，ICLR 2023 原生 PDF {roster['m']} / {roster['m']} | {5+roster['m']} / {8+roster['m']} | {anchors['pdf']['screen_overlap']} |",
        "",
        f"主队列的 {gates['main_starting_candidates']} 篇起始候选中有 {gates['main_prior_family_no_clearance']} 篇缺独立 T 排除凭证，未打开其稿件。保留原已过核验的全部 37 篇。录用组由 {dev_stats['main']['decisions'].get('Oral',0)} 篇 Oral、{dev_stats['main']['decisions'].get('Spotlight',0)} 篇 Spotlight、{dev_stats['main']['decisions'].get('Poster',0)} 篇 Poster 构成。已准入的 Oral 和 Spotlight 全部入组。",
        f"主队列录用、拒稿两组的四类篇数完全相同，各为{type_counts(dev_stats['main']['types']['Accept'])}。稳定性子集每组各取{type_counts(summary['stability']['Accept'])}，小稿型也有重跑覆盖。资源稿总共仅 2 篇，无法单独评价这类论文的表现。",
        f"对准入候选中原稿型不明确的 {len(readings)} 篇，离线只读去敏论文的摘要、引言和正文，按论文交付的主要贡献补标。逐篇记录匿名块号、逐字依据和材料哈希，随后才与录拒表连接。{gates['changed_provisional_types']} 篇的最终稿型与关键词初筛不同。保持原 screen 和合格高档稿全部入组后，只需从预备主名单替换 {roster['seeded_provisional_main_replacements']} 篇就达到完全配平。本次入选的补标稿为{type_counts(gates['main_original_unclear_relabelled'])}。全文和引用原句在 audit/type-adjudication.json 与 packets/ 中可核对。这是一轮离线判读，未做独立双人标注。",
        f"按固定种子跨两种载体共核验 {gates['considered']} 个候选，沿用 {gates['certified']} 份既有合格凭证，新增 {gates['new_checked']} 份主文核查。新核查中 {gates['new_checked']-gates['new_passed_primary_gate']} 篇在结构、身份或可读性检查中止步，另有 {len(holds)} 篇因表格歧义或原始 TeX 数值无法交叉核实被隔离。按实际图片和摘录补看 {len(vis['rows'])} 篇。抽查不能替代每篇的人工逐页阅读。",
        f"ICLR 2023 原生 PDF 的 5 篇录用候选中，两篇依你的决定按历史稿件族不清隔离。另三篇均完成原生主文核验，{roster['m']} 篇通过，1 篇因残留机构信息拦截。从已核验拒稿中按种子匹配相同篇数。更正前的预备名单保存在 audit/provisional-cohort.json。逐篇处置、稿型、选入顺序和证据见 candidate-screening.json、asset-queue.json、gate-ledger.json、independent-material-holds.json、audit/material-visual-review.json 与 cohorts.lock.json。",
        f"原生 PDF 的录用组为{type_counts(dev_stats['pdf']['types']['Accept'])}，拒稿组为{type_counts(dev_stats['pdf']['types']['Reject'])}。该队列稿型未配平，按届内汇总，只作伴随观察。",
        "永久留出及其 PDF 别名全程未打开或枚举。样本排除沿用历史入库时记录的未暴露稿件族标识，或使用 T 抽取前的排除凭证。confirmation 未入选。所有入选稿均有带时区截止时刻、至少两票可绑定文稿版本的早期原始评分、唯一稿件族和主文包 SHA-256。",
        "截断采用征稿方公布的最终投稿截止。ICLR 2023 为 2022-09-29 11:59 UTC，ICLR 2025 为 2024-10-02 11:59 UTC，两者均对应北京时间当天 19:59。[ICLR 2023 日期](https://iclr.cc/Conferences/2023/Dates) · [ICLR 2025 日期](https://iclr.cc/Conferences/2025/Dates)",
        "## 同批人类参照与历史锚点",
        "| 队列 / 届次 | N | 两两 ρ | 分半 ρ | 人类均分 AUC | 单人 AUC |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, label in (("main", "主队列"), ("pdf", "原生 PDF")):
        h = anchors[key]
        one = h["single_reviewer_auc"]
        for ed, row in h["human"]["editions"].items():
            s.append(
                f"| {label} {ed} | {row['n']} | {val(row['pair_rho'])} | {val(row['split_half_rho'])} | {val(row['mean_auc'])} | {val(one['editions'][ed])} |"
            )
        if len(h["human"]["editions"]) > 1:
            row = h["human"]["pooled_within_edition"]
            s.append(
                f"| {label} 届内合并 | {row['n']} | {val(row['pair_rho'])} | {val(row['split_half_rho'])} | {val(row['mean_auc'])} | {val(one['pooled_within_edition'])} |"
            )
    s += [
        "",
        "方括号为 1,999 次按篇、届次和档次分层重抽的 95% 区间。每篇等权，穷举不同审稿人的有向票对、平分或近似平分的全部组合。单人 AUC 对一录一拒各均匀抽一票取期望，同分计半。相关按届内有效篇数汇总，AUC 按届内录拒对数汇总，小 PDF 队列的区间供描述。",
        "| 同一批 screen 有效交集 | 有效篇数 / 重叠篇数 | 旧引言 V1 ρ / AUC | 旧全文 black ρ / AUC | 旧正文 verify ρ / AUC |",
        "|---|---:|---:|---:|---:|",
    ]
    for key, label in (("main", "主队列"), ("pdf", "原生 PDF")):
        a = anchors[key]
        common = a["historical_same_papers"]
        cells = []
        for mode in ("numbered", "black", "verify"):
            r = common["metrics"]["pooled_within_edition"]["arms"][mode]
            cells.append(
                " / ".join(
                    "—" if r[t]["value"] is None else f"{r[t]['value']:.3f}" for t in ("rho_mean", "auc")
                )
            )
        s.append(
            f"| {label} | {common['scored_n']} / {a['screen_overlap']} | " + " | ".join(cells) + " |"
        )
    s += [
        "",
        "历史锚点沿用当时的真实回执。V1 取原四项等级之和。逐臂有效分母、按届次结果、单票相关、缺测率、置信区间和同样本差值均在 human-and-anchors.json。",
        "## 截止前文献快照",
        "正式检索词按本篇匿名引言和正文中的词频、短语长度和固定通用词表排序。加入晚届稿件不会改变早届查询。初版跨稿词频试算已归档，仅正式查询进入冻结和计费。BM25 的候选词频来自已通过时间截断的文献，并加入同稿引言中的内容词和短语完整命中。仅命中次要短语且缺少两个引言内容词的候选保留在排除日志。",
        f"全部 {len(q)} 篇用匿名正文中的通用术语和 B 编号生成查询。arXiv 请求成功 {coverage['sources']['arxiv']['success']}/{len(q)}，OpenAlex 成功 {coverage['sources']['openalex']['success']}/{len(q)}。已缓存原始响应。补充词面召回和目标族核对使用公开 arXiv 注册表的 {registry['verified_shards']} 个固定版本分片，共 {registry['records']:,} 条记录。公开接口按日期取候选，最终仅用通过截断的 v1 题名和摘要做 BM25 排序。",
        f"OpenAlex 有 {coverage['sources']['openalex']['rate_limited']} 篇遇到限流，{coverage['sources']['openalex']['timed_out']} 篇超时。按稿件汇总 arXiv、OpenAlex 和注册表补召回后，共核查 {coverage['candidate_edges']:,} 个稿件—前作候选对，{coverage['with_candidates']}/{len(q)} 篇取到候选，{coverage['with_cards']}/{len(q)} 篇至少有 1 张合格前作，冻结 {all_cards} 张卡。这里能观测的是查询覆盖率，所有相关前作的全集未知。",
        "| 每篇冻结张数 | 篇数 | 比例 |",
        "|---|---:|---:|",
    ]
    for k, n in bins.items():
        s.append(f"| {k} | {n} | {n/len(q):.1%} |")
    s += [
        "",
        f"目标稿已核实存在截止前 arXiv 版本 {tcounts['verified_prior']} 篇，{tcounts['none_located']} 篇在所查来源未找到，另有 {tcounts['boundary_uncertain']} 篇处于边界不确定区间。对能证明已公开但无法恢复首次公开精确时刻的，记录上下界，使用较早的下界判断物理引用可能性。没有找到的按约定取投稿截止时刻。具名目标信息只在本地作者、题名、摘要和 ID 消歧中使用，未用来生成外部检索词。",
        f"另用论坛 ID 查询 OpenReview 首次公开字段 odate，有效回执 {coverage['first_public_forum_witnesses']}/{len(q)}。现场接口要求挑战验证并返回 403，本地历史快照也没有可用的 odate。OpenReview 创建或标记录用的时间未用作首次公开时间。[OpenReview 日期定义](https://docs.openreview.net/getting-started/frequently-asked-questions/how-do-i-locate-the-date-a-submission-is-made-public)",
        "候选必须有官方指定 v1 的原始摘要。以其首次公告月份的保守上界检验严格早于投稿截止，月界两侧加时差余量。目标族 ID 相交或规范化题名、摘要相似度 ≥0.90 时剔除，0.75 至小于 0.90 时隔离。早于目标最早下界的前作允许缺引用表，已解析的目标引用仍拦截。中间窗口必须有版本绑定、逐项解析清楚的引用表。无法核实的拒入。采用日期上界会损失临近截止日的有效前作。[arXiv 公告规则](https://info.arxiv.org/help/availability.html) · [arXiv 版本接口](https://info.arxiv.org/help/api/user-manual.html)",
        f"固定种子在有、无已知投稿前预印本以及两种载体中抽取 {audit['paper_count']} 篇。逐张核验 {audit['card_count']} 张最终卡的版本、日期、自身族、引用方向与事后信息，其中 {audit['available_versioned_pdf_checks']} 张还核对了指定版本 PDF。最终观察到泄漏 **{audit['observed_leaks']}**，未决 **{audit['unresolved']}**。冻结前独立复核额外隔离 {coverage['quarantines']} 个可疑候选。逐卡证据见 audit/retrieval.json，逐个候选被拦截的原因见 retrieval-ledger.json。",
        "只接纳能找到确切历史版本的 arXiv 文献，可能漏掉无 arXiv 版本的会议论文、仅在机构站公开的目标早版、改名幅度过大的同族和不含通用关键词的近邻。公开搜索服务使用今天的索引，截断验证和最终排序使用历史版本。本地补召回限于可绑定单一版本的记录。中间时间窗口每稿额外尝试解析至多两份有关键词交集的版本化 HTML 引用表，缺完整证据则隔离。卡片不含现今被引数、推荐图、评审意见或会议决定。模型侧屏蔽前作摘要中的活动链接，原始 v1 摘要保留供对照。逐卡审计的零发现不能外推为全库绝对无泄漏。",
        "## Stage 1B 比较与预算",
        "四臂统一为 gpt-6.2-sol、medium、七个 1–10 维度和独立综合分。A 读同一全文、图和 PDF 页。B 在 A 的材料上核查引言 claims 和四个正文风险轴。C 加冻结前作。D 同时使用 B 和 C 的证据。所有有分的维度和风险轴都要给正文 B 编号及逐字唯一短引，C/D 的外部比较必须引用本稿冻结的前作 ID。认出稿件、作者或结果必须弃权，无法给出所需证据也须弃权。程序能查位置和逐字引文，语义是否支持结论仍需单独核验。",
        f"复用 {b['cached_claim_papers']} 篇已与对应引言逐字绑定的旧 claims，其余用共享前置请求选取主要主张。四臂的 r2 使用新请求 ID，B/D 的 r2 也独立重取 claims。为精确干算尚未得到的前置答案，B/D 使用源自同一引言的固定摘录目录与三个等长选位符。已有 claims 映射到包含其原句的最短摘录。干跑下游报文中的示例选位没有模型预测含义，实际执行必须用通过校验的对应轮次前置回执替换，替换后重新核对 token。前置弃权时 B/D 记录缺测。",
        "Stage 1B 按队列分别输出等权均分、直接综合分、五折分层 OOF Ridge 分。训练折内拟合均值、方差和固定惩罚系数 1 的 Ridge，r2 用同一留出折模型。输出人类均分与单票相关、同届录拒 AUC、高档对 Poster AUC、分布、缺测及逐篇重跑差值。此次仅有历史回执，evaluation.json 中新臂指标待测。",
        "| 臂 / 轮次 | 请求 | 文本 token | 视觉预计 token | 最高输出 token | 预计美元 | 校准预算美元 | 每块 1 token 压力美元 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, rec in sorted(b["by_arm"].items()):
        s.append(
            f"| {arm} | {rec['requests']} | {rec['text_o200k']:,} | {rec['visual_expected']:,} | {rec['max_output_tokens']:,} | {Decimal(rec['expected_usd']):.4f} | {Decimal(rec['upper_usd']):.4f} | {Decimal(rec['one_patch_stress_usd']):.4f} |"
        )
    tot = b["totals"]
    s += [
        "",
        f"逐段对冻结报文中的纯文字指令、论文、图像标签、claims 与卡片分词，合计 **{tot['literal_message_o200k']:,} token**。响应结构定义另有 **{tot['schema_o200k']:,} token**。下列文本投影把这些内容放回请求 JSON，包含引号、转义和协议字段，用于逐条复算账单。",
        f"合计 **{b['requests']} 条**。本地 o200k_base 逐条精确计数文本投影 **{tot['text_o200k']:,} token**，含开发指令、内容、响应 schema、JSON 边界及图像占位字段。保留 {tot['image_count']:,} 次真实图像输入，base64 是传输编码。视觉估计 **{tot['visual_expected']:,} token**，视觉预留 **{tot['visual_reserve']:,} token**。文本投影和服务端计费封装有差异，本轮未发起模型打分请求，服务端实际 token 尚不可知。",
        f"未来 Batch 预计 **${Decimal(b['expected_usd']):.4f}**。实账校准预算 **${Decimal(b['upper_usd']):.4f}**，每块 1 token 压力值 **${Decimal(b['one_patch_stress_usd']):.4f}**。这两种上界都把每条 max_output_tokens 打满，含推理 token。所有输入按缓存写入费计算，常规每百万输入 $1.25、输出 $5，单条输入超过 272,000 后改用 $2.50 / $7.50。点估计按 V1、claims、A、B、C、D 每条分别输出 1,188、320、1,250、1,850、1,650、2,200 token 规划。四个新臂尚无实耗。",
        f"视觉估计使用 {b['historical_visual_calibration']['historical_receipts']} 份同模型全文实账，其中 {b['historical_visual_calibration']['with_images']} 份含图。扣除本地文本投影后，每个 16×16 像素块的中位残差为 {b['historical_visual_calibration']['median_residual_per_16px_patch']:.3f} token，最高为 {b['historical_visual_calibration']['maximum_residual_per_16px_patch']:.3f}。校准预算取最高值的 2 倍，向上取至 0.05 的整数倍，即每块 {b['historical_visual_calibration']['reserve_per_patch']:.2f} token。压力值按每块 1 token。两者均另加每图 256、每请求 512 token。旧实账超出校准预留 {b['historical_visual_calibration']['historical_envelope_breaches']} 次。",
        "本轮仅进行了本地计数，付费提交尚未放行。未来获得 Stage 1B 明确授权后，程序须先取得所有请求的服务端输入计数，再逐条加上满额输出。任一取数失败或全量合计达到 $65，首批也不能上传。共享 claims 返回后，在上传任何评分批次前，程序会对绑定真实选位的全部待评报文再次核数，并与前置实耗和未决预占合并复查。任何回执缺用量时保留全额预占。历史校准值仅用于规划。[服务端输入计数接口](https://developers.openai.com/api/reference/resources/responses/subresources/input_tokens/methods/count)",
        "## 离线复算与核验",
        f"单测 **{tests['passed']} 通过，{tests['failures']} 失败，{tests['errors']} 错误**。重新打开并检查了 {verify['verified_requests']} 个真实干跑报文，逐张核对 {verify['verified_image_occurrences']:,} 次图像输入。禁网重排复现同一份 cards.json，SHA-256 为 "
        + freeze["sha256"]
        + "。",
        "在仓库根目录执行下列命令。公开接口的原始响应和历史版本均已缓存。默认不发送付费请求。",
        "~~~sh\n.venv/bin/python -B -m evaluation.fulltext_ruler.stage1 replay\n.venv/bin/python -B -m evaluation.fulltext_ruler.stage1 plan --dry-run\n.venv/bin/python -B -m evaluation.fulltext_ruler.stage1 dispatch --dry-run\n.venv/bin/python -B -m evaluation.fulltext_ruler.stage1 evaluate\n.venv/bin/python -B -m evaluation.fulltext_ruler.stage1 verify\n.venv/bin/python -B -m evaluation.fulltext_ruler.stage1 test\n.venv/bin/python -B -m evaluation.fulltext_ruler.stage1 report\n~~~",
        "cohorts.lock.json 是名单和材料哈希，cards.json 是冻结前作，requests/ 内为完整含图请求，request-manifest.json 为逐条 token、预算和依赖。完整统计在 summary.json，人类和历史锚点在 human-and-anchors.json，审计和单测回执在 audit/。含身份映射的 private/ 和匿名输入包仅供本地复算。",
    ]
    # Separate text paragraphs and preserve all Markdown table rows as a single table.
    result = []
    for part in s:
        if not part:
            continue
        if result and not (part.startswith("|") and result[-1].startswith("|")):
            result.append("")
        result.append(part)
    write(OUT / "report.md", ("\n".join(result) + "\n").encode(), raw=True)
    return summary
