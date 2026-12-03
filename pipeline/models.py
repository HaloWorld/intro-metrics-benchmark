"""Core data models, normalization, Markdown rendering, and QA checks for Bundle v1."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import jsonschema

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schema"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(obj: Any) -> str:
    return sha256_bytes(
        json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )


def clean_ws(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    # Remove invisible soft hyphens and zero-width chars, normalize weird spaces
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\u00a0", " ")
    # Fix common ligature remnants / spacing
    text = re.sub(r"[ \t\r\n]+", " ", text)
    return text


COMPOUND_PREFIXES = {
    "state",
    "of",
    "the",
    "non",
    "cross",
    "multi",
    "pre",
    "post",
    "self",
    "two",
    "three",
    "long",
    "short",
    "low",
    "high",
    "fine",
    "coarse",
    "real",
    "end",
    "in",
    "out",
    "on",
    "off",
    "spatio",
    "time",
    "problem",
    "data",
    "task",
    "class",
    "layer",
    "node",
    "edge",
    "path",
    "feature",
    "subgraph",
    "graph",
    "auto",
    "semi",
    "inter",
    "intra",
    "sub",
    "super",
    "large",
    "small",
    "medium",
    "well",
    "open",
    "closed",
    "full",
    "half",
    "single",
    "double",
    "zero",
    "one",
    "first",
    "second",
    "best",
    "worst",
    "top",
    "bottom",
    "left",
    "right",
    "near",
    "far",
    "deep",
    "wide",
    "fast",
    "slow",
    "hard",
    "soft",
    "strong",
    "weak",
    "gpu",
    "cpu",
    "pm",
    "nvm",
    "cxl",
    "ai",
    "ml",
    "cv",
    "nlp",
    "sota",
    "k",
    "n",
    "l",
}


def join_wrapped_lines(lines: list[str]) -> str:
    """Join hard-wrapped PDF lines into a single clean paragraph string."""
    parts: list[str] = []
    for raw in lines:
        val = clean_ws(raw).strip()
        if not val:
            continue
        if not parts:
            parts.append(val)
            continue
        prev = parts[-1]
        if (
            prev.endswith("-")
            and len(prev) >= 2
            and prev[-2].isalpha()
            and val[0].islower()
        ):
            m = re.search(r"([A-Za-z0-9-]+)-$", prev)
            prefix = m.group(1).lower() if m else ""
            if "-" not in prefix and prefix not in COMPOUND_PREFIXES:
                parts[-1] = prev[:-1] + val
            else:
                parts[-1] = prev + val
        else:
            parts.append(" " + val)
    return "".join(parts)


INTEGRAL_PREP_RE = re.compile(
    r"(?:\b(?:in|by|of|from|see|cf\.|following|unlike|as\s+in|than|over|upon|to|with|against|versus|vs\.)\s*$)",
    re.IGNORECASE,
)
INTEGRAL_VERB_AFTER_RE = re.compile(
    r"^\s*(?:show(?:s|ed|n)?|propos(?:e[ds]?|ing)|demonstrat(?:e[ds]?|ing)|introduc(?:e[ds]?|ing)|"
    r"present(?:s|ed)?|prov(?:e[ds]?|ing)|studi(?:e[ds]?)|investigat(?:e[ds]?)|argu(?:e[ds]?)|"
    r"find(?:s)?|found|observ(?:e[ds]?)|extend(?:s|ed)?|tackl(?:e[ds]?)|address(?:es|ed)?|"
    r"adopt(?:s|ed)?|achieves?|achieved|uses?|used|was|were|is|are|has|have|had)\b",
    re.IGNORECASE,
)


def classify_citation_role(
    preceding_text: str,
    following_text: str,
    surface: str,
    cite_macro: str | None = None,
) -> str:
    """Distinguish grammatical integral citations from parenthetical adjunct citations."""
    if cite_macro:
        macro_l = cite_macro.lower()
        if any(k in macro_l for k in ("citet", "textcite", "citeauthor", "citealp")):
            return "integral"
        if any(k in macro_l for k in ("citep", "parencite")):
            return "paren"

    s = surface.strip()
    # Author (Year) without leading '(' -> integral (e.g. "Natarajan (1995)", "Hoefler et al. (2021)")
    if not s.startswith(("(", "[")) and re.search(r"\((?:19|20)\d{2}[a-z]?\)", s):
        return "integral"

    prev_s = preceding_text.rstrip()
    # Preceded by preposition requiring NP object: "in [28]", "method of [12]", "proposed by [5]"
    if INTEGRAL_PREP_RE.search(prev_s):
        # Exception: "et al. [54]" or "Work [54]" already has a head noun before [54]
        return "integral"

    # Sentence-initial numeric citation acting as subject: "[28] showed that..."
    if (
        not prev_s or prev_s.endswith((".", "!", "?", ";", ":"))
    ) and INTEGRAL_VERB_AFTER_RE.match(following_text):
        return "integral"

    return "paren"


RELATION_OPS_RE = re.compile(
    r"(?:=|\\leq|\\geq|\\le|\\ge|\\neq|\\approx|\\equiv|\\subset|\\subseteq|\\in\b|\\notin\b|<|>|\\to\b|\\rightarrow|\\mapsto)"
)


def classify_equation_role(latex: str, mode: str) -> str:
    if mode == "display":
        return "standalone"
    s = latex.strip()
    # Strip outer $ if any
    s = s.strip("$").strip()
    # Simple inequality/percentage like "> 50%", "~ 3%" or short subscript bound
    if re.fullmatch(
        r"(?:[><~≈≤≥\\sim\\approx\\ge\\le]+\s*)?\{?\d+(?:\.\d+)?\}?\s*(?:\\%|%|\\times|×)?",
        s,
    ):
        return "term"
    if len(s) > 4 and RELATION_OPS_RE.search(s):
        # Check if it's a pure math function signature or subscripted term like L_p(0<p<1)
        if re.match(r"^[A-Za-z_\\{}0-9]+\([^)]*\)$", s):
            return "term"
        return "clause"
    return "term"


TEX_CMD_RE = re.compile(r"\\[A-Za-z]+")


def extract_math_symbols(latex: str) -> list[str]:
    """Extract lightweight identifier symbols from LaTeX math for notation tracking."""
    cleaned = re.sub(
        r"\\(?:text|mathrm|operatorname|mathbf|mathcal|mathbb|hat|widehat|bar|tilde)\{([^{}]+)\}",
        r" \1 ",
        latex,
    )
    # Keep greek letter commands as symbols
    greek = re.findall(
        r"\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|phi|varphi|chi|psi|omega|"
        r"Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)\b",
        cleaned,
    )
    without_cmds = TEX_CMD_RE.sub(" ", cleaned)
    latin = re.findall(r"\b[A-Za-z](?:_[A-Za-z0-9]+)?\b", without_cmds)
    seen: list[str] = []
    for sym in latin + greek:
        if sym not in seen:
            seen.append(sym)
    return seen


def block_plain_text(block: dict[str, Any], include_paren_cites: bool = True) -> str:
    parts: list[str] = []
    for seg in block["segments"]:
        if seg["t"] == "text":
            parts.append(seg["v"])
        else:
            if (
                seg["kind"] == "citation"
                and seg["role"] == "paren"
                and not include_paren_cites
            ):
                continue
            parts.append(seg["surface"])
    return "".join(parts).strip()


def block_markdown_line(
    block: dict[str, Any], eq_map: dict[str, dict[str, Any]]
) -> str:
    parts: list[str] = []
    for seg in block["segments"]:
        if seg["t"] == "text":
            parts.append(seg["v"])
        elif seg["kind"] == "equation":
            eq = eq_map.get(seg["ref"], {})
            if eq.get("png_relpath"):
                parts.append(f"![Equation {seg['ref']}]({eq['png_relpath']})")
                continue
            latex = (eq.get("latex") or seg["surface"]).strip("$")
            if eq.get("mode") == "display":
                parts.append(f"$$\n{latex}\n$$")
            else:
                parts.append(f"${latex}$")
        elif seg["kind"] == "footnote_ref":
            parts.append(f"[^{seg['ref']}]")
        else:
            parts.append(seg["surface"])
    text = re.sub(r"[ \t]+", " ", "".join(parts)).strip()
    text = re.sub(r" +([.,;:!?])", r"\1", text)
    btype = block["type"]
    if btype == "heading":
        lvl = block.get("level") or 1
        return f"{'#' * min(max(lvl, 1), 6)} {text}"
    if btype == "list_item":
        marker = block.get("list_marker") or "-"
        markdown_marker = "-" if marker in {"·", "•", "●", "▪", "◦"} else marker
        return f"{markdown_marker} {text}"
    return text


def render_intro_md(
    content: dict[str, Any],
    nodes: dict[str, list[dict[str, Any]]],
    tables: list[dict[str, Any]],
    figures: list[dict[str, Any]],
) -> str:
    """Render human-readable Markdown: 1 paragraph/item = 1 line, with tables & figures."""
    eq_map = {e["id"]: e for e in nodes.get("equations", [])}
    table_map = {t["id"]: t for t in tables}
    fig_map = {f["id"]: f for f in figures}

    assets_after: dict[str | None, list[dict[str, Any]]] = {}
    for pos in content.get("asset_positions", []):
        assets_after.setdefault(pos.get("after_block"), []).append(pos)

    lines: list[str] = []
    rendered_assets: set[str] = set()

    def emit_asset(pos: dict[str, Any]) -> None:
        aid = pos["asset_id"]
        if aid in rendered_assets:
            return
        rendered_assets.add(aid)
        if pos["kind"] == "table" and aid in table_map:
            t = table_map[aid]
            lines.append(
                f"<!-- asset:{aid} placement:{pos.get('placement', 'in_intro')} -->"
            )
            if t.get("caption"):
                lines.append(f"**{t['caption']}**")
            if t.get("markdown"):
                lines.append(t["markdown"].strip())
            if t.get("png_relpath"):
                lines.append(f"*(Visual crop: [{aid}]({t['png_relpath']}))*")
        elif pos["kind"] == "figure" and aid in fig_map:
            f = fig_map[aid]
            lines.append(
                f"<!-- asset:{aid} placement:{pos.get('placement', 'in_intro')} -->"
            )
            cap = f.get("caption", aid)
            if f.get("png_relpath"):
                lines.append(f"![{cap}]({f['png_relpath']})")
            if cap:
                lines.append(f"*{cap}*")

    for block in content["blocks"]:
        lines.append(block_markdown_line(block, eq_map))
        for pos in assets_after.get(block["block_id"], []):
            emit_asset(pos)

    for pos in assets_after.get(None, []):
        emit_asset(pos)

    # Append footnotes at bottom if any
    footnotes = nodes.get("footnotes", [])
    if footnotes:
        lines.append("---")
        for fn in footnotes:
            lines.append(f"[^{fn['id']}]: {fn['text']}")

    return "\n\n".join(lines) + "\n"


def render_plain_prose(content: dict[str, Any]) -> str:
    """Strictly 1 block per line (newline = paragraph/item break), zero intra-paragraph wraps."""
    return "\n".join(block_plain_text(b) for b in content["blocks"]) + "\n"


def render_table_markdown(headers: list[str], rows: list[list[str]]) -> str:
    if not headers and rows:
        headers = rows[0]
        rows = rows[1:]
    if not headers:
        return ""
    ncols = max([len(headers)] + [len(r) for r in rows])

    def pad(r: list[str]) -> list[str]:
        return [clean_ws(c).replace("|", "\\|").strip() for c in r] + [""] * (
            ncols - len(r)
        )

    h = pad(headers)
    out = [
        "| " + " | ".join(h) + " |",
        "| " + " | ".join(["---"] * ncols) + " |",
    ]
    for r in rows:
        out.append("| " + " | ".join(pad(r)) + " |")
    return "\n".join(out)


def validate_against_schema(obj: dict[str, Any], schema_name: str) -> list[str]:
    schema = json.loads((SCHEMA_DIR / schema_name).read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    return [f"{list(err.path)}: {err.message}" for err in validator.iter_errors(obj)]


def run_bundle_qa(
    content: dict[str, Any],
    nodes: dict[str, list[dict[str, Any]]],
    tables: list[dict[str, Any]],
    figures: list[dict[str, Any]],
    baseline_words: int | None = None,
    *,
    mentions=(),
    plaintext: bool = False,
) -> dict[str, Any]:
    schema_errors = validate_against_schema(content, "bundle_content.schema.json")
    prose = render_plain_prose(content)
    clean_words = len(prose.split())
    warnings: list[str] = []

    word_ratio: float | None = None
    if baseline_words and baseline_words > 0:
        word_ratio = round(clean_words / baseline_words, 3)
        if not (0.75 <= word_ratio <= 1.25):
            warnings.append(
                f"word_count_drift: clean={clean_words} vs baseline={baseline_words} (ratio={word_ratio})"
            )

    broken_starts = []
    broken_ends = []
    for i, b in enumerate(content["blocks"]):
        if b["type"] not in ("paragraph", "list_item"):
            continue
        txt = block_plain_text(b)
        if (
            b["type"] == "paragraph"
            and txt
            and (
                txt[0].islower()
                or txt[0] in ",;，；"
                or re.match(r"^\[\s*\d[\d,;\s–—-]*\]\s*[,;]", txt)
            )
        ):
            broken_starts.append({"block_id": b["block_id"], "preview": txt[:60]})
        following = content["blocks"][i + 1 : i + 2]
        if txt.endswith((",", ";", "，", "；")) and (
            not following or following[0]["type"] == "paragraph"
        ):
            broken_ends.append({"block_id": b["block_id"], "preview": txt[-60:]})
    if broken_starts:
        warnings.append(f"suspect_paragraph_starts: {len(broken_starts)}")
    if broken_ends:
        warnings.append(f"dangling_block_ends: {len(broken_ends)}")

    # Check crossref asset closure
    table_ids = {t["id"] for t in tables}
    fig_ids = {f["id"] for f in figures}
    unresolved_assets = []
    for ref in nodes.get("crossrefs", []):
        if ref["ref_type"] in ("table", "figure"):
            tid = ref.get("target_id")
            if not tid or (tid not in table_ids and tid not in fig_ids):
                unresolved_assets.append(ref["surface"])
    if any(not a.get("png_relpath") for a in tables + figures):
        warnings.append("asset_image_missing")
    if any(not t.get("rows") for t in tables):
        warnings.append("table_cells_unavailable")
    if any(not e.get("latex") for e in nodes.get("equations", [])):
        warnings.append("equation_text_unavailable")
    if unresolved_assets:
        warnings.append(
            f"assets_not_in_bundle_or_outside_intro: {sorted(set(unresolved_assets))}"
        )
    expected_assets = {
        k.replace("figure:", "fig_").replace("table:", "table_") for k in mentions
    }
    missing = sorted(expected_assets - (table_ids | fig_ids))
    if missing:
        warnings.append("missing_registered_assets: " + ", ".join(missing))
    if any(t.get("printed_cell_corrections") for t in tables):
        warnings.append("native_cells_reassigned_from_reviewed_pdf_region")
    if any(e.get("notation") == "pdf_text" for e in nodes.get("equations", [])):
        warnings.append("display_equation_is_pdf_text; check original typography")
    if plaintext:
        warnings.append(
            "plaintext_only: layout, figures and equation typography unavailable"
        )

    status = "fail" if schema_errors else ("warn" if warnings else "pass")
    return {
        "status": status,
        "schema_errors": schema_errors,
        "warnings": warnings,
        "clean_word_count": clean_words,
        "baseline_word_count": baseline_words,
        "word_ratio": word_ratio,
        "block_counts": {
            t: sum(1 for b in content["blocks"] if b["type"] == t)
            for t in ("heading", "paragraph", "list_item", "display_equation")
        },
        "node_counts": {k: len(v) for k, v in nodes.items()},
        "asset_counts": {"tables": len(tables), "figures": len(figures)},
        "broken_starts": broken_starts,
        "broken_ends": broken_ends,
    }


def write_bundle(
    bundle_dir: Path,
    manifest: dict[str, Any],
    content: dict[str, Any],
    nodes: dict[str, list[dict[str, Any]]],
    tables: list[dict[str, Any]],
    figures: list[dict[str, Any]],
) -> None:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / "nodes").mkdir(exist_ok=True)
    (bundle_dir / "tables").mkdir(exist_ok=True)
    (bundle_dir / "figures").mkdir(exist_ok=True)

    (bundle_dir / "content.json").write_text(
        json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for kind in ("citations", "equations", "crossrefs", "footnotes"):
        (bundle_dir / "nodes" / f"{kind}.json").write_text(
            json.dumps(nodes.get(kind, []), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    for t in tables:
        tid = t["id"]
        if t.get("markdown"):
            md_body = (
                (f"<!-- {t['caption']} -->\n\n" if t.get("caption") else "")
                + t["markdown"]
                + "\n"
            )
            (bundle_dir / "tables" / f"{tid}.md").write_text(md_body, encoding="utf-8")
        (bundle_dir / "tables" / f"{tid}.json").write_text(
            json.dumps(t, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    for f in figures:
        fid = f["id"]
        (bundle_dir / "figures" / f"{fid}.json").write_text(
            json.dumps(f, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    intro_md = render_intro_md(content, nodes, tables, figures)
    (bundle_dir / "intro.md").write_text(intro_md, encoding="utf-8")
    (bundle_dir / "prose_lines.txt").write_text(
        render_plain_prose(content), encoding="utf-8"
    )

    manifest["content_sha256"] = sha256_json(content)
    (bundle_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
