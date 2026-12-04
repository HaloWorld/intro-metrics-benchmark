"""Build the four indexes and verify the document and IR contracts."""

import json
import re
from collections import defaultdict

from .models import (
    block_plain_text,
    sha256_json,
    validate_against_schema,
)
from .sources import DATA, ROOT, read, rows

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


def anchor(directory, quote):
    content = read(directory / "content.json")
    # Keep offsets into the rendered block, including when the PDF adds spacing.
    form = lambda s: re.sub(r"\s+", "", s).casefold()
    matches = []
    for block in content["blocks"]:
        surface_quote = quote.strip()
        marker = block.get("list_marker")
        if marker and surface_quote.startswith(marker + " "):
            surface_quote = surface_quote[len(marker) :].lstrip()
        # Only hyphens at an actual line break in the source quotation may
        # disappear in the clean reading view. Preserve numbers and punctuation.
        parts = re.split(r"(?<=\w)-\s+(?=\w)", surface_quote)
        wanted = re.compile("-?".join(re.escape(form(part)) for part in parts))
        text = block_plain_text(block)
        chars = []
        indices = []
        for i, char in enumerate(text):
            if not char.isspace():
                folded = char.casefold()
                chars.extend(folded)
                indices.extend([i] * len(folded))
        normalized = "".join(chars)
        match = wanted.search(normalized)
        if match and match.end() > match.start():
            if wanted.search(normalized, match.start() + 1):
                raise ValueError(f"ambiguous annotation within {block['block_id']}")
            a, b = indices[match.start()], indices[match.end() - 1] + 1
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


class WorkIndex:
    def __init__(self, works=()):
        self.by_key = defaultdict(set)
        self.records = []
        for work in works:
            self.add(work)

    def add(self, work):
        ids, title = identity(work)
        for key in [("work_id", work["work_id"]), ("title", title), *ids.items()]:
            self.by_key[key].add(len(self.records))
        self.records.append(work)

    def candidates(self, work, ids, title):
        matches = set()
        for key in [("work_id", work["work_id"]), ("title", title), *ids.items()]:
            matches.update(self.by_key.get(key, ()))
        return (self.records[i] for i in matches)


def reconcile_work(work, registered):
    ids, title = identity(work)
    if not isinstance(registered, WorkIndex):
        registered = WorkIndex(registered)
    candidates = set()
    ambiguous_title = False
    authors, year = work.get("authors"), work.get("year")
    for candidate in registered.candidates(work, ids, title):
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


def version_identity(record):
    return tuple(
        record.get(k)
        for k in ("work_id", "version_sha256", "version_role", "parent_doc_id")
    )


def route_priority(route):
    return (route != "latex", route)


def indexes(root, updated_labels=None):
    works, documents, labels = {}, {}, []
    identities = WorkIndex()
    for path in sorted((root / "docs").glob("*/*/manifest.json")):
        m = read(path)
        wid, key = m["work_id"], m["doc_id"]
        work = m["work"]
        if reconcile_work(work, identities)["work_id"] != wid:
            raise ValueError(f"duplicate work identity under different work IDs: {wid}")
        if wid in works:
            works[wid]["external_ids"].update(
                {k: v for k, v in work["external_ids"].items() if v}
            )
        else:
            works[wid] = {**work, "external_ids": dict(work["external_ids"])}
        identities.add(works[wid])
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
        if work["work_id"] != wid or version_identity(row) != version_identity(m):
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
        best = min(row["extractions"], key=lambda e: route_priority(e["route"]))
        row["primary_extraction_id"] = best["extraction_id"]
        primary_labels = (updated_labels or {}).get(best["extraction_id"])
        if primary_labels is None:
            directory = root / best["bundle_dir"]
            primary_labels = annotations(directory, read(directory / "manifest.json"))
        labels.extend(primary_labels)
    slices = {}
    dev = [r["id"] for r in rows(DATA / "benchmark/dev.jsonl")]
    # The frozen registry reserves five numbered slots per development stratum.
    # Materializing the slot IDs does not require opening any held-out record.
    frozen = [f"T-{cell}-{n:02d}" for cell in dev for n in range(1, 6)]
    for split, membership in (("dev", dev), ("test", frozen)):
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
    if len(labels) != len({a["ann_id"] for a in labels}):
        raise ValueError("duplicate annotation ID")
    return list(works.values()), list(documents.values()), slices, labels


def write_indexes(root, updated_labels=None):
    works, docs, slices, labels = indexes(root, updated_labels)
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
            for view in ("intro.md", "prose_lines.txt"):
                if not (directory / view).is_file():
                    raise ValueError(f"{directory}: missing {view}")
            content, nodes, tables, figures = pieces(directory)
            errors = validate_against_schema(content, "bundle_content.schema.json")
            if (
                errors
                or content["doc_id"] != row["doc_id"]
                or sha256_json(content) != m["content_sha256"]
            ):
                raise ValueError(f"{directory}: invalid content {errors[:1]}")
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
            for asset in tables + figures + nodes["equations"]:
                image = asset.get("png_relpath")
                if image and not (directory / image).is_file():
                    raise ValueError(f"{directory}: missing referenced image {image}")
            node_ids = {
                kind: {n["id"] for n in nodes[table]}
                for kind, table in NODE_TABLE.items()
            }
            for b in content["blocks"]:
                for seg in b["segments"]:
                    if (
                        seg.get("kind") in node_ids
                        and seg["ref"] not in node_ids[seg["kind"]]
                    ):
                        raise ValueError(f"{directory}: dangling node {seg['ref']}")
            if (directory / "ir.json").exists():
                ir = read(directory / "ir.json")
                if (
                    validate_against_schema(ir, "ir.schema.json")
                    or ir["parser_meta"]["content_sha256"] != m["content_sha256"]
                    or ir["doc_id"] != m["doc_id"]
                ):
                    raise ValueError(f"{directory}: stale or invalid IR")
                source = {
                    b["block_id"]: "".join(
                        s.get("v", s.get("surface", "")) for s in b["segments"]
                    )
                    for b in content["blocks"]
                }
                if source != {
                    b["block_id"]: b["text"] for b in ir["layer1_structure"]["blocks"]
                }:
                    raise ValueError(
                        f"{directory}: IR blocks differ from the source text"
                    )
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
