"""Run from the repository root: .venv/bin/python -B -m evaluation.eda_report"""

import hashlib
import json
import sys
from xml.etree import ElementTree as ET

from .guard import DEPS, FILES, OUT, ROOT, install


def digest_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def main():
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(DEPS))
    opened = install()
    from .analysis import analyze
    from .cases import show_cases
    from .data import PROSE, RATINGS, check, load, raw_answers
    from .document import Document
    from .figures import make
    from .sections import (
        intro,
        distributions,
        structure,
        clustering,
        noise,
        missingness,
        decisions,
        method_end,
    )

    papers, aux = load()
    notes = sorted(
        (p.id, n["id"], n["modified_ms"], n["text_sha256"], n.get("rating"))
        for p in papers
        for n in p.notes
    )
    join_digest = digest_json(notes)
    # Hash only the authorized joined rows from the review streams. The other
    # inputs are dedicated receipts for the enrolled papers or aggregate references.
    review_streams = {str(path.relative_to(ROOT)) for path in (PROSE, RATINGS)}
    hashes = {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in sorted(FILES - review_streams)
    }
    source_digest = digest_json({**hashes, "screen:verified_join": join_digest})
    check(
        source_digest == "4f27adc3d80979e30419a83a1f9faf3379fbbb662a53985cc5fd1dd3b94de269",
        "本地回执与已逐篇核对的报告版本不同，请复核案例和结论后再生成",
    )
    d = analyze(papers, aux)
    cases = d["cases"][0]
    raw_answers(papers, {p.id for grp in cases for p in grp})
    figdir = OUT / "figures"
    figdir.mkdir(exist_ok=True, parents=True)
    figs = make(papers, d, figdir)
    doc = Document(figs)
    intro(doc, papers, d)
    distributions(doc, papers, d, aux)
    structure(doc, d, aux)
    clustering(doc, papers, d, aux)
    noise(doc, papers, d, aux)
    missingness(doc, papers, d, aux)
    doc.section("m6", "六　逐篇还原错例与分歧")
    show_cases(doc, d)
    decisions(doc, papers, d, aux)
    method_end(doc, papers)
    doc.render(OUT)
    md = (OUT / "report.md").read_text()
    html = (OUT / "report.html").read_text()
    svg_ns = "{http://www.w3.org/2000/svg}"
    for k in figs:
        svg = (figdir / (k + ".svg")).read_text()
        root = ET.fromstring(svg)
        check(root.tag == svg_ns + "svg" and root.find(svg_ns + "title") is not None, "SVG 结构不完整")
        check(svg in html and f"(figures/{k}.svg)" in md, "两版报告图表不齐")
    v2 = [p for p in papers if p.v2]
    checks = dict(
        registered=len(papers),
        v1_valid_papers=sum(bool(p.good) for p in papers),
        v1_valid_slots=sum(len(p.good) for p in papers),
        screen_three_complete=len(d["human"][0]),
        frozen_registered=len(d["evidence"][0]),
        v2_registered=len(v2),
        v2_four_complete=sum(bool(p.pair()) and len(p.vgood) == 2 for p in v2),
        human_papers=sum(bool(p.notes) for p in papers),
        human_notes=len(notes),
        version_matched_ratings=sum(r[-1] is not None for r in notes),
        whitelist_review_join_sha256=join_digest,
        frozen_sources_sha256=source_digest,
        dedicated_file_sha256=hashes,
        v1_inclusive_7_to_9=sum(7 <= p.score <= 9 for p in papers),
        case_counts=[len(g) for g in cases],
        figures=list(figs),
        registered_input_files_read=sorted(opened),
        paid_api_calls=0,
        network="denied by audit hook",
        seed=20261210,
    )
    check(opened == FILES, "输入清单与本次读取不符")
    check(
        checks["v2_four_complete"] == aux["summary"]["paired_four_valid"],
        "四回执共同样本与冻结汇总不符",
    )
    check(
        all(4 <= len(g) <= 5 for g in cases) and len(figs) == 15 and len(notes) == 594,
        "报告验收数量不符",
    )
    (OUT / "checks.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False) + "\n")
    print(
        f"{OUT}/report.html · {len(papers)} 篇登记 · {len(figs)} 图 · {sum(map(len, cases))} 个案例 · 0 次模型调用"
    )


if __name__ == "__main__":
    main()
