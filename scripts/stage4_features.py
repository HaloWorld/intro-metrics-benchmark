"""Build label-free sentence features for the two registered development sources."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import (
    alpha_factors,
    factors,
    sentence_alpha as alpha,
    sentence_semantics as sem,
    sources,
)
from scripts.analyze_stage2 import SEEN


def bundles(universe):
    if universe == "historical400":
        roster = {
            r["forum_id"]: r
            for r in sources.rows(sources.LOCAL / "historical400/results/manuscripts.jsonl")
        }
        root, count = sources.LOCAL / "corpus-historical400", 132
    elif universe == "dev":
        roster = {r["id"]: r for r in sources.rows(sources.DATA / "benchmark/dev.jsonl")}
        root, count = sources.LOCAL / "corpus-dev", 120
    else:
        raise ValueError("unregistered cohort")
    docs = sources.rows(root / "documents.jsonl")
    if len(roster) != count or len(docs) != count or {d["doc_id"] for d in docs} != roster.keys():
        raise ValueError(f"{universe}: unexpected primary roster")
    for directory, doc, meta in factors.primary_bundles(root):
        key = doc["doc_id"]
        if universe == "dev" and key in SEEN:
            continue
        if not directory.resolve().is_relative_to((root / "docs").resolve()):
            raise ValueError("unexpected bundle path")
        manifest = sources.read(directory / "manifest.json")
        if universe == "historical400":
            expected = roster[key]["binary_sha256" if meta["route"] == "pdf_layout" else "sha256"]
            if doc["version_role"] != "submitted" or doc["version_sha256"] != expected:
                raise ValueError(f"{key}: submitted version mismatch")
        ir = sources.read(directory / "ir.json")
        content = sources.read(directory / "content.json")
        if (
            ir["doc_id"] != key
            or content["doc_id"] != key
            or ir["parser_meta"]["content_sha256"] != manifest["content_sha256"]
        ):
            raise ValueError(f"{key}: inconsistent primary extraction")
        yield directory, ir, content


def rows(universe, neural=True, llm=False):
    for directory, ir, content in bundles(universe):
        sentences = sem.inputs(ir, content)[0]
        tokens = {s["sid"]: len(s["tokens"]) for s in ir["layer3_syntax"]}
        old = alpha_factors.evaluate(ir, content)
        result = {k: old[k] for k in alpha.OLD}
        result.update(alpha.evaluate_ir(ir, content))
        if neural:
            result.update(sem.evaluate_neural(ir, content))
        if llm:
            result.update(sem.evaluate_llm(ir, content))
        scores = {"char_len": [len(s["text"]) for s in sentences]}
        for k, factor in result.items():
            by_sid = {span["sid"]: span["score"] for span in factor.span_scores}
            # Old factors without a measurable incoming transition or subject rank last.
            scores[k] = [by_sid.get(s["sid"], -1.0) for s in sentences]
        yield dict(
            doc_id=ir["doc_id"],
            content_sha256=ir["parser_meta"]["content_sha256"],
            bundle=str(directory.relative_to(sources.ROOT)),
            sentences=[{k: s[k] for k in ("sid", "block_id", "char_span")} for s in sentences],
            tokens=[tokens[s["sid"]] for s in sentences],
            scores=scores,
        )


def matrix_path(universe, neural=True, llm=False):
    layer = "llm" if llm else "neural" if neural else "ir"
    return sources.LOCAL / f"stage4-{universe}-{layer}.jsonl"


def build(universe, neural=True, llm=False):
    path = matrix_path(universe, neural, llm)
    temp = path.with_suffix(".partial")
    with temp.open("w") as out:
        n = 0
        for n, row in enumerate(rows(universe, neural, llm), 1):
            out.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
            if n % 10 == 0:
                print(f"{universe}: {n} papers", flush=True)
    if n != (132 if universe == "historical400" else 112):
        raise ValueError("incomplete cohort")
    temp.replace(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("universe", choices=["models", "historical400", "dev"])
    parser.add_argument("--ir-only", action="store_true")
    parser.add_argument("--llm", action="store_true")
    args = parser.parse_args()
    if args.ir_only and args.llm:
        parser.error("Tier E includes neural scores")
    if args.universe == "models":
        from huggingface_hub import snapshot_download

        for name, revision in (sem.EMBED, sem.NLI):
            print(
                snapshot_download(
                    name,
                    revision=revision,
                    cache_dir=sources.LOCAL / "hf-models",
                    token=False,
                    allow_patterns=[
                        "config.json",
                        "tokenizer*.json",
                        "special_tokens_map.json",
                        "added_tokens.json",
                        "vocab.txt",
                        "spm.model",
                        "model.safetensors",
                    ],
                )
            )
    else:
        print(build(args.universe, not args.ir_only, args.llm))
