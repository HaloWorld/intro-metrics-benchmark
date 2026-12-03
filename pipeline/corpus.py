"""Build the four indexes from materialized bundles and check source and view integrity."""

import json
import re

from .models import (
    run_bundle_qa,
    block_plain_text,
    render_intro_md,
    render_plain_prose,
    sha256_json,
    validate_against_schema,
)
from .sources import DATA, ROOT, digest, read, rows

NODE_TABLE = {
    "citation": "citations",
    "equation": "equations",
    "crossref": "crossrefs",
    "footnote_ref": "footnotes",
}


def put(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def jsonl(path, records):
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
        encoding="utf-8",
    )


def pieces(directory):
    content = read(directory / "content.json")
    nodes = {t: read(directory / "nodes" / (t + ".json")) for t in NODE_TABLE.values()}
    tables, figures = (
        [read(f) for f in sorted((directory / k).glob("*.json"))]
        for k in ("tables", "figures")
    )
    return content, nodes, tables, figures


def file_hashes(directory):
    return {
        p.relative_to(directory).as_posix(): digest(p)
        for p in sorted(directory.rglob("*"))
        if p.is_file() and p.name not in {"manifest.json", "ir.json"}
    }


def anchor(directory, quote):
    content = read(directory / "content.json")
    # Keep offsets into the rendered block, including when the PDF adds spacing.
    form = lambda s: re.sub(r"\s+", "", s).casefold()
    wanted = form(quote)
    matches = []
    for block in content["blocks"]:
        text = block_plain_text(block)
        chars = []
        indices = []
        for i, char in enumerate(text):
            if not char.isspace():
                folded = char.casefold()
                chars.extend(folded)
                indices.extend([i] * len(folded))
        normalized = "".join(chars)
        start = normalized.find(wanted)
        if start >= 0:
            if normalized.find(wanted, start + 1) >= 0:
                raise ValueError(f"ambiguous annotation within {block['block_id']}")
            a, b = indices[start], indices[start + len(wanted) - 1] + 1
            matches.append(
                dict(
                    block_id=block["block_id"],
                    char_span=[a, b],
                    surface=text[a:b],
                    source_spans=block["source_spans"],
                )
            )
    if len(matches) != 1:
        raise ValueError(
            f"{directory}: annotation has {len(matches)} locations: {quote[:65]}"
        )
    return matches[0]


def annotations(directory, manifest):
    key = manifest["doc_id"]
    records = []
    for r in read(ROOT / "rounds/01/regressions.json"):
        if r["paper"] == key:
            records.append(
                dict(
                    ann_id="r01:" + r["id"],
                    quote=r["quote"],
                    judgment=r["review"],
                    should_prompt=r["should_prompt"],
                    judge_provenance={"source": "round01_codex_reading"},
                )
            )
    if key == "cCFqcrq0d8" or manifest.get("peer_review"):
        source = manifest.get("peer_review") or read(
            DATA / "pilot/markdown-source.json"
        )
        records.append(
            dict(
                ann_id="openreview:" + source["review"]["note_id"],
                quote=source["quote"],
                review=source["review"],
                judge_provenance={
                    "source": "official_reviewer",
                    "source_url": source["review"]["url"],
                },
            )
        )
    for record in records:
        record.update(
            doc_id=key,
            extraction_id=manifest["extraction_id"],
            content_sha256=manifest["content_sha256"],
            **anchor(directory, record["quote"]),
        )
    return records


def identity(work):
    import unicodedata

    ids = {
        k: str(v).casefold()
        for k, v in work.get("external_ids", {}).items()
        if v
        and k
        in {
            "doi",
            "dblp_key",
            "arxiv",
            "arxiv_revision",
            "openreview_forum",
            "historical_id",
        }
    }
    if "arxiv_revision" in ids:
        ids["arxiv"] = re.sub(r"v\d+$", "", ids.pop("arxiv_revision"))
    if "doi" in ids:
        ids["doi"] = ids["doi"].removeprefix("https://doi.org/")
    title = "".join(
        c
        for c in unicodedata.normalize("NFKC", work["title"]).casefold()
        if c.isalnum()
    )
    return ids, title


def reconcile_work(work, registered):
    ids, title = identity(work)
    candidates = set()
    ambiguous_title = False
    authors, year = work.get("authors"), work.get("year")
    for candidate in registered:
        other, other_title = identity(candidate)
        shared = ids.keys() & other.keys()
        agree = any(ids[k] == other[k] for k in shared)
        disagree = any(ids[k] != other[k] for k in shared)
        if disagree and (candidate["work_id"] == work["work_id"] or agree):
            raise ValueError("conflicting external IDs for " + work["work_id"])
        by_title = (
            title == other_title
            and authors
            and authors == candidate.get("authors")
            and year is not None
            and year == candidate.get("year")
        )
        if (
            candidate["work_id"] != work["work_id"]
            and title == other_title
            and not (by_title or agree or disagree)
            and not (
                authors and candidate.get("authors") and authors != candidate["authors"]
            )
            and not (year and candidate.get("year") and year != candidate["year"])
        ):
            ambiguous_title = True
        if (
            candidate["work_id"] == work["work_id"]
            or agree
            or (by_title and not disagree)
        ):
            candidates.add(candidate["work_id"])
    if len(candidates) > 1:
        raise ValueError("ambiguous work identity: " + work["title"])
    if ambiguous_title and not candidates:
        raise ValueError("ambiguous normalized title across work IDs: " + work["title"])
    return {**work, "work_id": next(iter(candidates), work["work_id"])}


def indexes(root):
    works, documents, labels = {}, {}, []
    for path in sorted((root / "docs").glob("*/*/manifest.json")):
        m = read(path)
        wid, key = m["work_id"], m["doc_id"]
        work = m["work"]
        if reconcile_work(work, works.values())["work_id"] != wid:
            raise ValueError(f"duplicate work identity under different work IDs: {wid}")
        if wid in works:
            works[wid]["external_ids"].update(
                {k: v for k, v in work["external_ids"].items() if v}
            )
        else:
            works[wid] = {**work, "external_ids": dict(work["external_ids"])}
        row = documents.setdefault(
            key,
            dict(
                doc_id=key,
                work_id=wid,
                version_role=m["version_role"],
                parent_doc_id=m.get("parent_doc_id"),
                version_sha256=m["version_sha256"],
                split=m.get("split"),
                extractions=[],
            ),
        )
        if (
            row["work_id"] != wid
            or work["work_id"] != wid
            or row["version_sha256"] != m["version_sha256"]
            or row["version_role"] != m["version_role"]
            or row["parent_doc_id"] != m.get("parent_doc_id")
        ):
            raise ValueError("same document ID points to different versions: " + key)
        row["extractions"].append(
            dict(
                extraction_id=m["extraction_id"],
                route=m["ingest_route"],
                bundle_dir=path.parent.relative_to(root).as_posix(),
                content_sha256=m["content_sha256"],
                clean_word_count=m["qa"]["clean_word_count"],
                qa_status=m["qa"]["status"],
            )
        )
    for row in documents.values():
        best = next(
            (e for e in row["extractions"] if e["route"] == "latex"),
            row["extractions"][0],
        )
        row["primary_extraction_id"] = best["extraction_id"]
        directory = root / best["bundle_dir"]
        labels.extend(annotations(directory, read(directory / "manifest.json")))
    slices = {}
    for split in ("dev", "test"):
        membership = [r["id"] for r in rows(DATA / "benchmark" / (split + ".jsonl"))]
        slices[f"stratified_{split}_{len(membership)}"] = dict(
            frozen=split == "test", registered_doc_ids=membership
        )
    papers = read(DATA / "papers.json")
    for name, select in (
        ("calibration_30", lambda p: p["group"] == "校准"),
        ("historical_holdout_70", lambda p: p["group"] == "留出"),
        ("revision_pairs_56", lambda p: bool(p.get("edited_sha256"))),
    ):
        slices[name] = dict(
            frozen=True, registered_doc_ids=[p["id"] for p in papers if select(p)]
        )
    from .sources import PILOT

    slices["pilot"] = dict(frozen=False, registered_doc_ids=list(PILOT))
    slices["reviewer_grounded_45"] = dict(
        frozen=True, registered_doc_ids=read(DATA / "pilot/reviewer-ids.json")
    )
    if (root / "slices.json").exists():
        for key, value in read(root / "slices.json").items():
            slices.setdefault(key, value)
    # External annotations are user data. Keep an exact anchor or abort the update.
    auto_ids = {a["ann_id"] for a in labels}
    if (root / "annotations.jsonl").exists():
        for a in rows(root / "annotations.jsonl"):
            if a["ann_id"] in auto_ids:
                continue
            row = documents.get(a["doc_id"], {})
            item = next(
                (
                    e
                    for e in row.get("extractions", [])
                    if e["extraction_id"] == a["extraction_id"]
                ),
                None,
            )
            if (
                not item
                or a["content_sha256"] != item["content_sha256"]
                or not a.get("judge_provenance")
            ):
                raise ValueError(
                    "external annotation requires re-anchoring: " + a["ann_id"]
                )
            content = read(root / item["bundle_dir"] / "content.json")
            block = next(
                (b for b in content["blocks"] if b["block_id"] == a["block_id"]), None
            )
            lo, hi = a["char_span"]
            if (
                not block
                or not 0 <= lo < hi <= len(block_plain_text(block))
                or block_plain_text(block)[lo:hi] != a["surface"]
            ):
                raise ValueError("invalid external annotation: " + a["ann_id"])
            labels.append(a)
    if len(labels) != len({a["ann_id"] for a in labels}):
        raise ValueError("duplicate annotation ID")
    return list(works.values()), list(documents.values()), slices, labels


def write_indexes(root):
    works, docs, slices, labels = indexes(root)
    jsonl(root / "works.jsonl", works)
    jsonl(root / "documents.jsonl", docs)
    put(root / "slices.json", slices)
    jsonl(root / "annotations.jsonl", labels)


def verify(root):
    works, docs, slices, labels = indexes(root)
    if (works, docs, slices, labels) != (
        rows(root / "works.jsonl"),
        rows(root / "documents.jsonl"),
        read(root / "slices.json"),
        rows(root / "annotations.jsonl"),
    ):
        raise ValueError("corpus indexes or annotation anchors differ from the bundles")
    by_id = {r["doc_id"]: r for r in docs}
    for row in docs:
        seen = {row["doc_id"]}
        parent = row["parent_doc_id"]
        while parent:
            if parent not in by_id or by_id[parent]["work_id"] != row["work_id"]:
                raise ValueError("missing parent version of the same work: " + parent)
            if parent in seen:
                raise ValueError("cycle in document versions: " + parent)
            seen.add(parent)
            parent = by_id[parent]["parent_doc_id"]
        for extraction in row["extractions"]:
            directory = root / extraction["bundle_dir"]
            m = read(directory / "manifest.json")
            if (
                directory.parent.name != row["doc_id"]
                or directory.name != m["ingest_route"]
                or m["extraction_id"] != f"{row['doc_id']}/{directory.name}"
            ):
                raise ValueError(f"{directory}: misplaced extraction")
            content, nodes, tables, figures = pieces(directory)
            errors = validate_against_schema(content, "bundle_content.schema.json")
            if (
                errors
                or content["doc_id"] != row["doc_id"]
                or sha256_json(content) != m["content_sha256"]
            ):
                raise ValueError(f"{directory}: invalid content {errors[:1]}")
            if file_hashes(directory) != m["file_sha256"]:
                raise ValueError(
                    f"{directory}: derived file inventory or checksum changed"
                )
            if (directory / "prose_lines.txt").read_text() != render_plain_prose(
                content
            ) or (directory / "intro.md").read_text() != render_intro_md(
                content, nodes, tables, figures
            ):
                raise ValueError(f"{directory}: views differ from content")
            from .quality import assess

            check = dict(
                m,
                qa=run_bundle_qa(
                    content, nodes, tables, figures, m["qa"]["baseline_word_count"]
                ),
            )
            assess(
                directory,
                check,
                {"doc_id": m["doc_id"], "mentions": m.get("registered_mentions", [])},
            )
            if check["qa"] != m["qa"]:
                raise ValueError(
                    f"{directory}: stored QA does not match the source checks"
                )
            blocks = {b["block_id"] for b in content["blocks"]}
            if len(blocks) != len(content["blocks"]):
                raise ValueError("duplicate block ID")
            assets = {a["id"] for a in tables + figures}
            placed = [p["asset_id"] for p in content["asset_positions"]]
            if (
                set(placed) != assets
                or len(placed) != len(assets)
                or any(
                    p.get("after_block") not in blocks | {None}
                    for p in content["asset_positions"]
                )
            ):
                raise ValueError(f"{directory}: asset placement mismatch")
            for a in tables + figures:
                if a.get("png_relpath") and m["file_sha256"].get(
                    a["png_relpath"]
                ) != a.get("png_sha256"):
                    raise ValueError(f"{directory}: asset image mismatch")
            for b in content["blocks"]:
                if not b.get("source_spans"):
                    raise ValueError(f"{directory}: block has no origin")
                for seg in b["segments"]:
                    if seg.get("kind") in NODE_TABLE and seg["ref"] not in {
                        r["id"] for r in nodes[NODE_TABLE[seg["kind"]]]
                    }:
                        raise ValueError(f"{directory}: dangling node {seg['ref']}")
            if bool(m.get("ir_sha256")) != (directory / "ir.json").exists():
                raise ValueError(f"{directory}: missing or unregistered IR")
            if (directory / "ir.json").exists():
                if digest(directory / "ir.json") != m["ir_sha256"]:
                    raise ValueError(f"{directory}: IR checksum mismatch")
                ir = read(directory / "ir.json")
                if (
                    validate_against_schema(ir, "ir.schema.json")
                    or ir["parser_meta"]["content_sha256"] != m["content_sha256"]
                    or ir["doc_id"] != m["doc_id"]
                    or ir["parser_meta"].get("bundle_sha256")
                    != sha256_json(m["file_sha256"])
                ):
                    raise ValueError(f"{directory}: stale or invalid IR")
                source = {
                    b["block_id"]: b["text"] for b in ir["layer1_structure"]["blocks"]
                }
                if set(source) != blocks:
                    raise ValueError(f"{directory}: IR block identities changed")
                for syntax in ir["layer3_syntax"]:
                    tokens = syntax["tokens"]
                    for i, token in enumerate(tokens):
                        a, b = token["char_start"], token["char_end"]
                        if (
                            token["i"] != i
                            or token["text"] != source[syntax["block_id"]][a:b]
                            or not -1 <= token["head"] < len(tokens)
                            or any(c < 0 or c >= len(tokens) for c in token["children"])
                        ):
                            raise ValueError(
                                f"{directory}: invalid dependency or token offsets"
                            )
                for edge in ir["layer4_graph"]["edges"]:
                    if edge["type"] == "REFERS_TO_ASSET" and edge["dst"] not in assets:
                        raise ValueError(f"{directory}: unresolved IR asset edge")
                sentences = {s["sid"]: s for s in ir["layer1_structure"]["sentences"]}
                for sen in sentences.values():
                    lo, hi = sen["char_span"]
                    if source[sen["block_id"]][lo:hi] != sen["text"]:
                        raise ValueError(f"{directory}: sentence offset mismatch")
                for quantity in ir["layer2_entities"]["quant_values"]:
                    sentence = sentences.get(quantity["sid"])
                    a, b = quantity["char_start"], quantity["char_end"]
                    if (
                        not sentence
                        or sentence["block_id"] != quantity["block_id"]
                        or not sentence["char_span"][0]
                        <= a
                        < b
                        <= sentence["char_span"][1]
                        or source[quantity["block_id"]][a:b] != quantity["text"]
                    ):
                        raise ValueError(f"{directory}: quantity offset mismatch")
    return len(docs), sum(len(r["extractions"]) for r in docs)
