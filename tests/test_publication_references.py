"""Offline author-facing comparisons, calibration and local evidence controls."""

import json
import re
from copy import deepcopy
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

import pytest

from examples.publication_review.reproduce import sample
from publication_review import references
from publication_review.batch import BATCH
from publication_review.model import AXES, INTRO
from publication_review.reader import request_for
from publication_review.render import (
    citation_text, delta_text, finding_text, html_report, markdown, split_title, standards, target_numbers, top_three,
)


def test_measured_populations_and_ties():
    data = json.loads(references.PROFILE_PATH.read_bytes())
    profiles = {p["id"]: p for p in references.read_profiles()}
    assert {k: p["n"] for k, p in profiles.items()} == {
        "accepted": 254,
        "rejected": 78,
        "A": 27,
        "B": 29,
        "C": 29,
        "outside": 28,
    }
    assert {p["id"] for p in profiles.values() if p["default_on"]} == {
        "accepted",
        "rejected",
    }
    for p in profiles.values():
        h = p["total_histogram"]
        assert sum(h) == p["n"] and sum(i * n / 2 for i, n in enumerate(h)) / p[
            "n"
        ] == pytest.approx(p["total_mean"], abs=1e-6)
        assert sum(p["dims"]) == pytest.approx(p["total_mean"], abs=3e-6)
    accepted = profiles["accepted"]
    assert references.standing(0, accepted)[0] == 0
    below, tied, n = references.standing(9.5, accepted)
    assert below < 0.9 * n <= below + tied and accepted["total_quantiles"]["90"] == 9.5
    receipt = data["dev_measurement"]
    assert receipt["attempted"] == 120
    assert all(sum(grade.values()) == 30 for grade in receipt["by_group"].values())
    assert BATCH.cost(receipt["usage"]) == Decimal(receipt["usd"])


def test_extra_profile_needs_only_configuration(tmp_path, monkeypatch):
    data = json.loads(references.PROFILE_PATH.read_bytes())
    extra = {
        **data["profiles"][2],
        "id": "added-profile",
        "label": "追加参考 <实例>",
        "source_note": "本地 <测试> | *实测*",
        "model": "reader<2>|v",
        "default_on": False,
    }
    extra.pop("total_histogram")
    extra.pop("total_quantiles")
    data["profiles"].append(extra)
    data["profiles"][0]["source_note"] = "单独提供的录用稿来源 <甲>"
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(data))
    monkeypatch.setattr(references, "PROFILE_PATH", path)
    rendered = html_report(sample("6a0e7009"))
    assert (
        'data-profile="added-profile"' in rendered
        and 'id="line-added-profile" class="ref-layer" hidden' in rendered
    )
    assert (
        'id="note-added-profile" hidden' in rendered
        and "追加参考 &lt;实例&gt;" in rendered
    )
    dialog = rendered.split('<dialog id="standards"')[1].split("</dialog>")[0]
    folded = markdown(sample("6a0e7009")).split("<summary>公开评分标准与实证依据</summary>")[1]
    assert '<th scope="col">模型</th>' in dialog
    assert "| 参考组 | 有效篇数 | 总分均值 | 模型 | 样本来源 |" in folded
    assert "reader&lt;2&gt;|v" in dialog and r"reader&lt;2&gt;\|v" in folded
    assert "本地 &lt;测试&gt; | *实测*" in dialog and r"本地 &lt;测试&gt; \| \*实测\*" in folded
    for output in (dialog, folded):
        assert "单独提供的录用稿来源 &lt;甲&gt;" in output
    data["profiles"][-1]["id"] = 'bad" onclick="alert(1)'
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        references.read_profiles()


class Elements(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tags = []
        self.text = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)


def highlighted_bar_labels(markup):
    figures = re.findall(r'<figure class="evidence-chart">.*?</figure>', markup, re.S)
    return [
        re.findall(r'<div class="bar-row active"><span class="bar-label">([^<]*)</span>', figure)
        for figure in figures
    ]


def test_methodology_sections_and_reader_steps_match_across_formats():
    profiles = references.read_profiles()
    accepted = next(p for p in profiles if p["id"] == "accepted")
    h, m = (standards(profiles, accepted, md=md) for md in (False, True))
    sections = ["一、我们测什么", "二、我们怎么评", "三、凭什么认为有效", "四、已知边界与使用注意"]
    assert re.findall(r"<h3>(.*?)</h3>", h) == re.findall(r"^### (.+)$", m, re.M) == sections
    evidence_h = h.split("<h3>" + sections[2] + "</h3>")[1].split("<h3>")[0]
    evidence_m = m.split("### " + sections[2])[1].split("\n### ")[0]
    subheads = ["1. 用匿名初稿区分顶会录用与拒稿", "2. 用参考样本检验分数梯度", "3. 独立抽查原句能否支撑判断"]
    assert re.findall(r"<h4\b[^>]*>(.*?)</h4>", evidence_h) == re.findall(r"^#### (.+)$", evidence_m, re.M) == subheads

    config = request_for("v1", {"introduction": {}})["body"]
    required = [
        ("首页署名与单位", "致谢和参考文献", "邮箱和项目链接", "I 为引言，B 为正文", "认出特定论文", "弃权", "缺测"),
        (config["model"], config["reasoning"]["effort"], "冻结的 V1 量表", "看不到正文", "核心主张", "保留意见", "选原句、写理由、定档", "SOTA"),
        ("1–3 条核心承诺", "每条绑定原句", "看不到引言分数"),
        ("逐字、唯一定位", "字符区间", "脱敏替换符", "半分须另附一句说明", "主张范围", "2 分及以上还须引结果", "引文编号", "缺测原因", "引言输入"),
    ]
    steps_h = h.split('<ol class="method-steps">')[1].split("</ol>")[0]
    items = re.findall(r"<li>(.*?)</li>", steps_h)
    steps = re.findall(r"^(\d+)\. \*\*(.+?)\*\*　(.+)$", m, re.M)
    assert len(items) == len(steps) == len(required)
    for i, (item, (number, label, text), facts) in enumerate(zip(items, steps, required), 1):
        assert number == str(i) and "".join(Elements(item).text) == label + "　" + text
        assert all(fact in label + text for fact in facts)
    for output in (h, m):
        assert all(name in output for name in (*AXES.values(), "高风险 / 次要提醒 / 主文未展开 / 未见缺口"))
        assert all(name in output for name in ("① 前作推进", "② 作用机制", "③ 证据匹配", "④ 问题分量", "8/16", "本项 0–4 分判定标准"))


def test_standards_figures_references_and_limits_agree_across_formats():
    profiles = references.read_profiles()
    accepted = next(p for p in profiles if p["id"] == "accepted")
    h, m = (standards(profiles, accepted, md=md) for md in (False, True))
    tags = Elements(h).tags
    assert sum(tag == "figure" and a.get("class") == "evidence-chart" for tag, a in tags) == 2
    assert sum(tag == "figcaption" for tag, _ in tags) == 2
    assert highlighted_bar_labels(h) == [["引言四项（本报告）"], ["引言单项评分", "正文风险判断"]]
    assert h.count('class="chance-line"') == 4 and h.count("50% 随机") == 1
    assert h.split("<h3>四、已知边界与使用注意</h3>")[1].count("<strong>") == 3
    assert re.search(r"\*\*[^*\n]+[：。]\*\*", m) is None
    assert "<th scope=\"col\">模型</th>" not in h and "| 模型 |" not in m
    assert all(word not in m for word in ("点图", "图中", "每张卡片"))

    evidence_doc = (Path(__file__).resolve().parents[1] / "docs" / "evidence.md").read_text()
    iclr = re.search(r"^\| ICLR 2026，(\d+) 篇 \| ([\d.]+%) \|", evidence_doc, re.M)
    assert iclr, "The ICLR cohort and rubric result must be verifiable in docs/evidence.md"
    below, ties, n = references.standing(accepted["total_quantiles"]["90"], accepted)
    for output in (h, m):
        assert all(word in output for word in (
            "四种评分方法把录用稿排在前面的比例", "所引原句能支撑判断的比例",
            "引言四项（本报告）", "正文风险加总（旧版）", "两批历史盲测合并样本",
            "111 篇", "420 对", "72.3%", "71.2%", "66.9%", "65.4%", "67.1%", "50%",
            "顶会录用稿的均值为 7.86 分，高于拒稿的 6.78 分", "CCF-A 8.24 → CCF-B 7.71 → CCF-C 7.19 → 目录外 6.16",
            "90.6%", "174/192", "89.0%", "170/191", "12.5%", "6/48", "约一成",
            "每档送评 30 篇", "gpt-6.2-astra", "ICLR 2026", f"{iclr[1]} 篇", iclr[2], "Oral", "Poster",
            f"{accepted['total_mean']:.2f}/16", f"{accepted['total_quantiles']['90']:g}/16",
            f"{n} 篇中有 {below} 篇", f"{ties} 篇同分", f"高于 {100 * below / n:.1f}%",
        ))
        assert output.count("gpt-6.2-sol") == 1
        assert "开发集" not in output and "独立模型请求复核" not in output
    for p in profiles:
        assert f"<td>{p['n']}</td><td>{p['total_mean']:.2f}</td>" in h
        assert f"| {p['n']} | {p['total_mean']:.2f} |" in m


def test_standards_reads_updated_chart_values_and_preserves_unknown_labels(tmp_path, monkeypatch):
    from publication_review import render

    evidence = json.loads((render.STANDARD / "validation.json").read_bytes())
    outcomes = evidence["outcomes"]
    outcomes["series"][0][1] = 74.8
    outcomes["series"][1][1] = 77.4
    outcomes["series"][3][1] = 78.6
    outcomes["series"].reverse()
    outcomes["note"] = outcomes["note"].replace("111", "123").replace("420", "456").replace("67.1", "63.7")
    evidence["quote_support"] = {
        "title": "自定义 <图题>", "series": [["新方法 <x>", 53.2], ["正文核查引用", 64.8]], "note": "自定义 <说明>",
    }
    (tmp_path / "validation.json").write_text(json.dumps(evidence))
    monkeypatch.setattr(render, "STANDARD", tmp_path)
    profiles = references.read_profiles()
    accepted = next(p for p in profiles if p["id"] == "accepted")
    for md in (False, True):
        out = standards(profiles, accepted, md=md)
        if not md:
            assert highlighted_bar_labels(out) == [["引言四项（本报告）"], ["新方法 &lt;x&gt;"]]
        for expected in ("123 篇", "456 对", "63.7%", "自定义 &lt;图题&gt;", "新方法 &lt;x&gt;", "53.2%", "自定义 &lt;说明&gt;"):
            assert expected in out
        visible = out if md else " ".join(Elements(out).text)
        assert "仅凭引言四项就排对 74.8%" in visible and "录用与拒稿配对中排对 74.8%" in visible
        assert "直接读全文排对 77.4%" in visible and "正文风险加总法排对 78.6%" in visible
        assert all(stale not in visible for stale in ("72.3%", "65.4%", "均低于引言四项", "约一成"))


def test_methodology_describes_only_observed_reference_gradients():
    profiles = references.read_profiles()
    groups = {p["id"]: p for p in profiles}
    accepted, rejected = groups["accepted"], groups["rejected"]
    ccf_a, ccf_b = groups["A"], groups["B"]
    ccf_a["id"], ccf_b["id"] = ccf_b["id"], ccf_a["id"]
    ccf_a["label"], ccf_b["label"] = ccf_b["label"], ccf_a["label"]
    rejected["model"] = "另一位读者"
    for md in (False, True):
        out = standards(profiles[::-1], accepted, md=md)
        assert "顶会录用稿和拒稿的均值分别为 7.86 分和 6.78 分" in out
        assert "CCF-A 7.71 → CCF-B 8.24" in out and "均值逐档降低" not in out
    ccf_a["model"] = "另一位读者"
    out = standards(profiles, accepted, md=True)
    assert "发表场所各档使用的模型不同" in out and "均值逐档降低" not in out


def test_methodology_keeps_custom_outcome_note_and_reads_quote_rates(tmp_path, monkeypatch):
    from publication_review import render

    evidence = json.loads((render.STANDARD / "validation.json").read_bytes())
    evidence["outcomes"] = {
        "title": "排对 <比较>", "series": [["方法 <甲>", 59.0], ["方法乙", 62.0]], "note": "留出 <样本> | 附注",
    }
    quote = evidence["quote_support"]
    quote["series"] = [["直接读引言（黑盒）", 20], ["正文核查引用", 50], ["引言分项原句", 75]]
    quote["note"] = "另一次独立抽查"
    (tmp_path / "validation.json").write_text(json.dumps(evidence))
    monkeypatch.setattr(render, "STANDARD", tmp_path)
    profiles = references.read_profiles()
    accepted = next(p for p in profiles if p["id"] == "accepted")
    h, m = (standards(profiles, accepted, md=md) for md in (False, True))
    assert highlighted_bar_labels(h) == [["方法 &lt;甲&gt;"], ["正文风险判断", "引言单项评分"]]
    for out in (h, m):
        assert "留出 &lt;样本&gt;" in out and "排对 &lt;比较&gt;" in out and "另一次独立抽查" in out
        assert "75.0% 的引言单项评分和 50.0% 的正文风险判断" in out and "直接读引言给总分的一组为 20.0%" in out
        assert all(old not in out for old in ("72.3%", "67.1%", "111 篇", "90.6%", "174/192", "约一成"))


@pytest.mark.parametrize(
    "key,high", [("cebdba6c", True), ("6739e450", False), ("6a0e7009", True)]
)
def test_report_details_summary_and_priority(key, high):
    full = sample(key)
    h = html_report(full)
    tags = Elements(h).tags
    levels = [
        a["data-level"] for tag, a in tags if tag == "article" and "data-level" in a
    ]
    assert levels == sorted(levels, key=("high", "minor", "external", "clear").index)
    priority = h.split('<ol class="priorities">')[1].split("</ol>")[0]
    urgent = [a["href"][1:] for tag, a in Elements(priority).tags if tag == "a"]
    assert len(urgent) == 3
    assert all(any(a.get("id") == target for _, a in tags) for target in urgent)
    assert urgent[0].startswith("risk-" if high else "intro-")
    assert not any(a.get("data-level") == "clear" for tag, a in tags if tag == "article")
    assert h.count('class="mini-plot"') == 4 and h.count('class="weak-label"') == 1
    assert sum(
        a.get("class") == "drawer citations" and "open" in a for _, a in tags
    ) == levels.count("high")
    assert sum(a.get("aria-current") == "true" for _, a in tags) == 4
    assert len([a for tag, a in tags if tag == "dialog"]) == 1
    openers = [a for tag, a in tags if tag == "button" and "data-standards" in a]
    assert [a.get("data-standards-target") for a in openers] == [None, "why-body-unscored"]
    assert all(a["aria-controls"] == "standards" for a in openers)
    assert any(tag == "h4" and a.get("id") == "why-body-unscored" and a.get("tabindex") == "-1" for tag, a in tags)
    assert all(
        "src" not in a and ("href" not in a or a["href"].startswith("#"))
        for tag, a in tags
    )
    assert all(
        x in h
        for x in (
            "I=引言段 · B=正文段",
            "174/192",
            "170/191",
            "6/48",
            "50% 随机",
            "60.8%",
        )
    )
    assert f'<title>作者改稿报告 · {full["source_id"][:8]}</title>' in h
    assert "Schema v" in h.split("</header>")[0] and "雷达图" not in h
    document = " ".join(Elements(h.split("</nav>")[1].split('<details class="audit"')[0]).text)
    assert not any(
        x in document
        for x in ("编号 V1", "V3", "引言立靶", "Schema v", "tokens", "正文四项")
    )
    from publication_review import review

    short = html_report(review({"introduction": ""}, offline=True))
    assert (
        'id="priorities"' in short and "正文未检查" in short
        and 'id="body-heading"' not in short
        and 'class="counts"' not in short
    )
    assert 'id="intro-heading"' in short
    no_grade = deepcopy(full)
    no_grade["intro"] = {
        "status": "withheld",
        "reason": "原句无法核对",
        "claim": "",
        "items": None,
        "total": None,
        "paper_type": "unknown",
        "mechanism_tip": "",
    }
    assert 'class="score"' not in html_report(no_grade)


# Anonymous questions from the full theory report, independent of local report files.
THEORY_CASES = [
    (
        'robustness',
        'clear',
        'I0085 的高置信等价是否同时覆盖两种噪声模型和两种停止成本？所给证明分别处理了完整停止记录和在确定上限处截断的记录，从而给出高斯期望成本与停止分位数的下界；条件次高斯验证器给出两种鲁棒成本的上界。两侧使用同一准确度和失败概率。',
        'I0085 的高置信等价是否同时覆盖两种噪声模型和两种停止成本？',
    ),
    (
        'robustness',
        'clear',
        'I0114 的失真下界是否靠在不同置信度更换参考矩阵才成立？附录 C.2 在同一矩阵上固定 M=k、ε=σ=1，只改变 L；两端点对任意仿射函数在中点的插值施加约束。上界则适用于所有交互秩至多为 r 的参考矩阵，两者的量词一致。',
        'I0114 的失真下界是否靠在不同置信度更换参考矩阵才成立？',
    ),
    (
        'rigor',
        'minor',
        'Theorem 2.2 的信息量上界推导有一处不等号方向的文字错误：去掉失效条件会扩大事件，非负信息量乘以事件指示后的期望只能增大，而不是减小。后续计算确实使用了扩大事件来取上界，因此这里是描述与计算不一致。',
        'Theorem 2.2 的信息量上界推导有一处不等号方向的文字错误',
    ),
    (
        'rigor',
        'clear',
        'I0106 的两个成本项是否分别有下界，又能由同一个整数设计同时实现？附录 A.1 用未采样活跃单元无法排除的违例建立覆盖下界，用行列偏移建立精度下界；上界把各偏离的分配相加后，在每个活跃单元只取整一次。因此下包络不是把两个独立优化的最小值相加。',
        'I0106 的两个成本项是否分别有下界，又能由同一个整数设计同时实现？',
    ),
    (
        'comparators_cost',
        'minor',
        '固定证书与自适应策略是在同一全局正确性要求下比较的，但验证器的候选对和阈值可针对参考矩阵预先设定。若把结果读成未知实例上的端到端算法保证，就会漏掉发现证书的查询成本和求解证书的计算成本。',
        None,
    ),
    (
        'comparators_cost',
        'clear',
        '随机静态设计是否构成在相同实际错误保证下更便宜的基线？两行例子对比的是似然加权松弛的目标值与鲁棒策略成本；前者在有界成本下可行，并不意味着它能以该成本运行一个全局 δ 正确的策略。',
        '随机静态设计是否构成在相同实际错误保证下更便宜的基线？',
    ),
    (
        'promise_match',
        'minor',
        '附录 F 的实验支持哪些引言主张？单个 5×5 高斯实例、单个 δ 下，表中的参考矩阵查询数与第一阶段计数一致，说明两种预设策略对的验证成本可明显不同。但没有改变 δ，也没有估计最优自适应成本；所用 δ=1/16 还高于该维度下 Theorem 1.1 的 J⁻² 门槛。因此实验并未检验置信度切换或高置信等价，不过也不与理论结论冲突。',
        '附录 F 的实验支持哪些引言主张？',
    ),
    (
        'promise_match',
        'minor',
        '“Θ(1+r) 的乘性失真”在文中指允许整体缩放后的上下包络常数之比 c+/c−，不是单个对称乘性误差。附录说明在对称定义下最坏因子是 Θ(√(1+r))；只读结论中的“因子”可能会误读所承诺的指数。',
        None,
    ),
]


@pytest.mark.parametrize("axis,level,question,title", THEORY_CASES)
def test_theory_question_titles(axis, level, question, title):
    actual, rest = split_title(question)
    assert actual == title
    if title is None:
        assert rest == question
        assert finding_text(axis, {"question": question}) == (AXES[axis], question)
    else:
        assert rest == question[len(title):].removeprefix("：")
        assert finding_text(axis, {"question": question}) == (title, rest)


@pytest.mark.parametrize(("question", "expected"), [
    ("说明。接下文", ("说明", "接下文")),
    ("先问？随后：再述。", ("先问？", "随后：再述。")),
    ("甲" * 39 + "？正文", ("甲" * 39 + "？", "正文")),
    ("甲" * 40 + "？正文", (None, "甲" * 40 + "？正文")),
    ("没有切点", (None, "没有切点")),
])
def test_title_boundary(question, expected):
    assert split_title(question) == expected
    assert finding_text("rigor", {"title": "作者给定的标题", "question": question}) == ("作者给定的标题", question)


def test_top_three_fixed_rules_and_ties():
    accepted = references.read_profiles()[0]
    intro = {"status": "ready", "items": {d: {"score": n} for d, n in zip(INTRO, (3, 2.5, 3, 2))}}
    body = {"status": "ready", "items": {axis: [] for axis in AXES}}
    for axis, level, question, _ in THEORY_CASES:
        body["items"][axis].append({"level": level, "question": question, "action": ""})
    first, second, third = top_three(intro, body, accepted)
    assert (first.anchor, first.title, first.basis) == ("intro-leverage", "④ 问题分量 2/4", "比录用均值高 0.02")
    assert (second.anchor, second.title, second.basis) == ("risk-rigor-1", THEORY_CASES[2][3], "次要提醒 · 推导与设计严谨性")
    assert (third.title, third.basis) == ("② 作用机制 2.5/4", "比录用均值高 0.63")
    body["items"]["rigor"][1]["level"] = "high"
    assert [r.anchor for r in top_three(intro, body, accepted)] == ["risk-rigor-2", "intro-leverage", "intro-mechanism"]
    for fs in body["items"].values():
        for f in fs:
            f["level"] = "high"
    assert [r.anchor for r in top_three(intro, body, accepted)] == ["risk-robustness-1", "risk-robustness-2", "risk-rigor-1"]
    for fs in body["items"].values():
        for f in fs:
            f["level"] = "external"
    body["items"]["rigor"][0]["level"] = "minor"
    assert [r.anchor for r in top_three({"status": "withheld"}, body, accepted)] == ["risk-rigor-1"]
    tied = {"dims": [3, 2.5, 3, 2]}
    for status in ("not_requested", "withheld"):
        assert [r.anchor for r in top_three(intro, {"status": status}, tied)] == ["intro-advance", "intro-mechanism", "intro-support"]
        assert not top_three({"status": "withheld"}, {"status": status}, tied)
    assert [delta_text(Decimal(x)) for x in ("-0.30", "0.00499", "-0.005", "0.80")] == [
        "比录用均值低 0.30", "与录用均值持平", "比录用均值低 0.01", "比录用均值高 0.80",
    ]


def test_target_links_match_whole_block_or_explicit_targets():
    targets = [{"citation": {"block": k}} for k in ("I0085", "I0106", "I0114")]
    finding = {"question": "见I0085和 I01140", "action": "保留 I0106；另见 XI0114。"}
    assert target_numbers(finding, targets) == [1, 2]
    assert target_numbers(dict(finding, targets=[]), targets) == []
    assert target_numbers(dict(finding, targets=["I0114", 1]), targets) == [1, 3]


def test_audit_parity_offsets_and_exact_fees():
    r = sample("6a0e7009")
    shared = "共同检查一句。"
    r["quality"]["introduction"]["notes"] = [shared + "引言说明。"]
    r["quality"]["body"]["notes"] = ["正文说明。" + shared, shared]
    c = r["intro"]["items"]["advance"]["citations"][0]
    c.update(kind="text", quote="line one  \n  line two", start=1047, end=1068)
    bill = r["quality"]["billing"]
    bill["receipts"][0]["usd"] = "0.004123"
    bill.update(status="incomplete", new_usd=None)
    h, m = html_report(r), markdown(r)
    for text in (h, m):
        assert text.count(shared) == 1
        assert text.index(shared) < text.index("正文说明。")
        assert "line one line two" in text and "金额待核" in text
        assert 'title="$0.004123"' in text and "&lt;$0.01" in text
    assert "<th" in h and "| 阶段 | 来源 | 模型 | 输入 tokens | 输出 tokens | 费用 |" in m
    assert 'title="字符 1047–1068"' in h and "字符 1047" not in m
    block_type = {"A": "归档引言段", "I": "引言段", "B": "正文段"}[c["block"][0]]
    assert f'title="{block_type}"' in h


def test_fold_whitespace_across_highlight_boundaries():
    context = "before  \n   hit  \n after"
    quote = " hit "
    assert citation_text({"context": context, "quote": quote}, str) == "before<mark> hit </mark>after"


def test_priority_summary_and_navigation_when_body_withheld():
    r = sample("6739e450")
    r["body"] = {"status": "withheld", "reason": "未能核对正文引文", "items": None, "targets": []}
    h = html_report(r)
    for rendered in (h, markdown(r)):
        assert "正文核查未完成" in rendered and "正文未发现高风险问题" not in rendered
        assert "未能核对正文引文" in rendered
    nav = h.split('<nav class="section-nav"')[1].split("</nav>")[0]
    assert '#body-heading' not in nav
    priorities = h.split('<ol class="priorities">')[1].split("</ol>")[0]
    assert priorities.count('href="#intro-') == 3
