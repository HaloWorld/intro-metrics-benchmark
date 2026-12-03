"""Run source-page acceptance checks independently of schema validity."""

import re
from . import corpus
from .models import block_plain_text
from .sources import DATA, read


def normalized(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def assess(directory, manifest, spec):
    content, nodes, tables, figures = corpus.pieces(directory)
    checks = read(DATA / "pilot/page-checks.json").get(spec["doc_id"])
    block_texts = [normalized(block_plain_text(b)) for b in content["blocks"]]
    text = "".join(block_texts)
    qa = manifest["qa"]
    observations = {}
    warnings = qa["warnings"]
    if manifest["ingest_route"] == "plaintext":
        warnings.append(
            "plaintext_only: layout, figures and equation typography unavailable"
        )
    if checks:
        cursor = 0
        missing = []
        for phrase in checks["in_order"]:
            needle = normalized(phrase)
            index = text.find(needle, cursor)
            if index < 0:
                missing.append(phrase)
            else:
                cursor = index + len(needle)
        observations["missing_or_out_of_order"] = missing
        if checks.get("same_block"):
            observations["split_passages"] = [
                phrases
                for phrases in checks["same_block"]
                if not any(
                    all(normalized(p) in body for p in phrases) for body in block_texts
                )
            ]
        unexpected = [p for p in checks.get("exclude", []) if normalized(p) in text]
        observations["unexpected_prose"] = unexpected
        got = {a["id"] for a in tables + figures}
        expected = set(checks["assets"])
        observations["missing_assets"] = sorted(expected - got)
        observations["unexpected_assets"] = sorted(got - expected)
        if (
            checks.get("list_items") is not None
            and qa["block_counts"]["list_item"] != checks["list_items"]
        ):
            observations["expected_list_items"] = checks["list_items"]
        if "inline_equations" in checks:
            count = sum(e["mode"] == "inline" for e in nodes["equations"])
            if count != checks["inline_equations"]:
                observations["inline_equation_nodes"] = {
                    "expected": checks["inline_equations"],
                    "observed": count,
                }
        table_map = {t["id"]: t for t in tables}
        gold = checks.get("reference_column")
        if gold:
            table = table_map.get(gold["id"], {})
            actual = [
                sorted(int(x) for x in re.findall(r"\d+", row[gold["index"]]))
                if len(row) > gold["index"]
                else []
                for row in table.get("rows", [])
            ]
            if actual != gold["rows"]:
                observations["reference_column_mismatch"] = {
                    "expected": gold["rows"],
                    "observed": actual,
                }
        grid = checks.get("table_cells")
        if grid and any(
            table_map.get(grid["id"], {}).get(k) != grid[k] for k in ("rows", "headers")
        ):
            observations["table_cells_mismatch"] = grid["id"]
        if any(observations.values()):
            warnings.append("source_page_checks_need_review")
    if any(t.get("printed_cell_corrections") for t in tables):
        warnings.append("native_cells_reassigned_from_reviewed_pdf_region")
    required = {
        k.replace("figure:", "fig_").replace("table:", "table_")
        for k in spec.get("mentions", [])
    }
    absent = sorted(required - {a["id"] for a in tables + figures})
    if absent:
        warnings.append("missing_registered_assets: " + ", ".join(absent))
    if any(e.get("notation") == "pdf_text" for e in nodes["equations"]):
        warnings.append("display_equation_is_pdf_text; check original typography")
    qa["source_page_checks"] = observations if checks else None
    if warnings and qa["status"] != "fail":
        qa["status"] = "warn"
