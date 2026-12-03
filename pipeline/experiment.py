"""Compare two readers on identical original prose, scoring just the selected claim."""

import argparse
from bisect import bisect_right
from pathlib import Path
import tempfile

from metrics.comparator import comparisons
from run import ABBREVIATION, STOPS
from scripts import corpus as historical
from . import corpus, sources
from .comparator_experiment import analyze_comparative_claims
from .ir_builder import build_intro_ir
from .models import block_plain_text, write_bundle
from .route_markdown import tokenize_inline_nodes


def experiment_inputs(root):
    papers = {p["id"]: p for p in sources.read(sources.DATA / "papers.json")}
    sections = historical.sections()
    archive = sources.read(sources.DATA / "recovery.json")["text_archive"]["papers"]
    for case in sources.read(sources.ROOT / "rounds/01/regressions.json"):
        key = case["paper"]
        quote = case["quote"]
        directory = root / "docs" / key / "pdf_layout"
        if directory.is_dir():
            anchor = corpus.anchor(directory, quote)
            block = next(
                b
                for b in sources.read(directory / "content.json")["blocks"]
                if b["block_id"] == anchor["block_id"]
            )
            text = block_plain_text(block)
            lo, hi = anchor["char_span"]
            location = dict(block_id=block["block_id"], spans=anchor["source_spans"])
        else:
            passage = historical.extract(papers[key], sections[key], archive)
            start = passage.text.index(quote)
            boundaries = (
                [0]
                + [
                    m.end()
                    for m in STOPS.finditer(passage.text)
                    if not ABBREVIATION.search(
                        passage.text[max(0, m.start() - 12) : m.start()]
                    )
                ]
                + [len(passage.text)]
            )
            ix = bisect_right(boundaries, start) - 1
            last = bisect_right(boundaries, start + len(quote) - 1)
            # Preserve the full sentence. No paragraph relationship is inferred from archived line runs.
            offset = boundaries[ix]
            text = passage.text[offset : boundaries[last]].strip()
            lo, hi = start - offset, start - offset + len(quote)
            if text[lo:hi] != quote:
                raise ValueError("historical quote boundary changed: " + case["id"])
            location = dict(original=passage.location(start, start + len(quote)))
        yield dict(
            case=case["id"],
            paper=key,
            cohort="calibration",
            expected=case["should_prompt"],
            source=location,
            text=text,
            claim=[lo, hi],
        )
    for case in sources.read(sources.DATA / "pilot/dev-readings.json"):
        key = case["paper"]
        lines = (
            (sources.DATA / "benchmark/dev" / (key + ".txt")).read_text().splitlines()
        )
        lo, hi = case["lines"]
        context = historical.join_lines(
            (1, i, lines[i - 1]) for i in range(lo, hi + 1)
        ).text
        a = context.index(case["start"])
        b = context.index(case["end"], a) + len(case["end"])
        text = context[a:b]
        predicate = case["predicate"]
        if text.count(predicate) != 1:
            raise ValueError("development predicate has no unique location: " + key)
        yield dict(
            case="dev-" + key,
            paper=key,
            cohort="development",
            expected=case["should_prompt"],
            source=dict(txt_lines=[lo, hi]),
            text=text,
            claim=[0, len(text)],
            predicate_offset=text.index(predicate),
        )


def evaluate(root):
    import spacy

    nlp = spacy.load("en_core_web_trf", exclude=["ner"])
    observations = []
    with tempfile.TemporaryDirectory() as tmp:
        for case in experiment_inputs(root):
            work = Path(tmp) / case["case"]
            nodes = {k: [] for k in corpus.NODE_TABLE.values()}
            segs = tokenize_inline_nodes(
                case["text"],
                nodes,
                {"equation": 0, "citation": 0, "crossref": 0},
                parse_latex_math=False,
            )
            content = dict(
                schema_version="bundle-v1",
                doc_id=case["paper"],
                asset_positions=[],
                stripped_noise=[],
                blocks=[
                    dict(
                        block_id="b01",
                        type="paragraph",
                        segments=segs,
                        source_spans=[case["source"]],
                    )
                ],
            )
            # These excerpts use the same plain text for both methods and do not enter the corpus.
            manifest = {}
            write_bundle(work, manifest, content, nodes, [], [])
            manifest["file_sha256"] = corpus.file_hashes(work)
            corpus.put(work / "manifest.json", manifest)
            ir = build_intro_ir(work, nlp, "en_core_web_trf")
            a, b = case["claim"]
            plain = block_plain_text(content["blocks"][0])
            if plain != case["text"]:
                raise ValueError(
                    "experiment changed claim coordinates: " + case["case"]
                )
            lo = case.get("predicate_offset", a)
            hi = lo + 1 if "predicate_offset" in case else b
            old = any(
                h["status"] == "generic_alert" and lo <= h["start"] < hi
                for h in comparisons(plain)
            )
            findings = [
                f
                for f in analyze_comparative_claims(ir)
                if lo <= f["predicate_offset"] < hi
            ]
            observed = any(f["should_prompt"] for f in findings)
            observations.append(
                {
                    **{k: v for k, v in case.items() if k not in ("text", "claim")},
                    "quote": plain[a:b],
                    "prose_prompt": old,
                    "syntax_prompt": observed,
                    "evidence": [
                        {
                            k: f.get(k)
                            for k in (
                                "predicate",
                                "comparator_np",
                                "resolution",
                                "should_prompt",
                            )
                        }
                        for f in findings
                    ],
                }
            )
    return observations


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=sources.DATA / "corpus")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    observations = evaluate(args.corpus)
    if args.output:
        corpus.put(args.output, observations)
    for cohort in ("calibration", "development"):
        cases = [
            r
            for r in observations
            if r["cohort"] == cohort and r["expected"] is not None
        ]
        print(
            cohort,
            len(cases),
            "judged",
            {
                k: sum(r[k] == r["expected"] for r in cases)
                for k in ("prose_prompt", "syntax_prompt")
            },
        )
