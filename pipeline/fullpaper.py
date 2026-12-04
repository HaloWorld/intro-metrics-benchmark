"""Label-free Stage 5 scoring and evidence packets. Offline evaluations live in scripts/."""

from collections import defaultdict
import json

import numpy as np
from scipy.stats import rankdata

from . import backtest_stats, fullpaper_protocol as spec, fulltext, sentence_semantics, sources
from .models import sha256_json
from scripts.analyze_stage2 import SEEN
from scripts import stage4_features


def ir_rows(cohort):
    ids = set(fulltext.roster(cohort))
    if cohort == "dev":
        ids -= SEEN
    path = stage4_features.matrix_path(cohort, neural=False)
    if not path.exists():
        raise ValueError(f"missing Stage 4 IR-only matrix: {path.name}")
    rows = {r["doc_id"]: r for r in sources.rows(path)}
    if len(rows) != len(ids) or rows.keys() != ids:
        raise ValueError("IR matrix does not match the registered manuscripts")
    return rows


def clean_scores(row):
    matrix = np.array([row["scores"][k] for k in spec.CLEAN], dtype=float)
    if not np.isfinite(matrix).all() or matrix.shape[1] != len(row["sentences"]):
        raise ValueError("invalid IR columns")
    return (rankdata(matrix, axis=1).mean(axis=0) - 0.5) / matrix.shape[1]


def top_ids(key, sids, scores, k):
    return sorted(
        sids,
        key=lambda sid: (-scores[sid], sentence_semantics.digest([backtest_stats.SEED, key, sid])),
    )[:k]


def manuscript(cohort, row, *, page_only_captions=False):
    key = row["doc_id"]
    if key not in fulltext.roster(cohort):
        raise ValueError("unregistered manuscript")
    directory = (sources.ROOT / row["bundle"]).resolve()
    if directory.parent != (sources.LOCAL / f"corpus-{cohort}/docs" / key).resolve():
        raise ValueError("IR outside registered paper")
    ir = sources.read(directory / "ir.json")
    content = sources.read(directory / "content.json")
    if (
        ir["doc_id"] != key
        or ir["parser_meta"]["content_sha256"] != row["content_sha256"]
        or content["doc_id"] != key
        or sha256_json(content) != row["content_sha256"]
    ):
        raise ValueError("IR source fingerprint differs")
    sids = [s["sid"] for s in row["sentences"]]
    by_sid = {s["sid"]: s for s in ir["layer1_structure"]["sentences"]}
    caps = {
        p["asset_id"]
        for p in content["asset_positions"]
        if (
            p.get("in_intro_pages")
            if page_only_captions
            else p["placement"] in {"in_intro_source", "in_intro_pages"}
        )
    }
    captions = [
        fulltext.clean_line(a["caption"])
        for kind in ("tables", "figures")
        for a in ir["layer1_structure"]["assets"][kind]
        if a["id"] in caps and a.get("caption")
    ]
    packet = dict(
        sentences=[
            [sid, by_sid[sid]["block_id"], fulltext.clean_line(by_sid[sid]["text"])] for sid in sids
        ],
        captions=[c for c in captions if c],
    )
    cross = {r["id"]: r for r in ir["layer2_entities"]["crossrefs"]}
    query = {}
    for s in ir["layer3_syntax"]:
        if s["sid"] not in by_sid:
            continue
        refs, words = [], []
        for t in s["tokens"]:
            if t["kind"] == "crossref" and (r := cross.get(t["node_ref"])) and r.get("number"):
                refs.append(f"{r['ref_type']}:{str(r['number']).lower()}")
            if t["pos"] in {"NOUN", "PROPN"}:
                words.append(t["lemma"])
        query[s["sid"]] = (refs, words)
    return packet, query


def safe_intro(packet):
    return dict(
        sentences=[
            [sid, block, fulltext.without_metadata(t)] for sid, block, t in packet["sentences"]
        ],
        captions=[clean for t in packet["captions"] if (clean := fulltext.without_metadata(t))],
    )


def has_metadata(packet):
    texts = [s[2] for s in packet.get("sentences", [])] + packet.get("captions", [])
    for section, _, text in packet.get("body", {}).values():
        texts.extend((section, text))
    return any(fulltext.without_metadata(text) != text for text in texts)


def excerpt(text, query, limit):
    words = text.split()
    if len(words) <= limit:
        return text
    relevant = set(fulltext.terms(query))
    weights = [len(set(fulltext.terms(word)) & relevant) for word in words]
    sums = np.r_[0, np.cumsum(weights)]
    start = int(np.argmax(sums[limit:] - sums[:-limit]))
    return (
        ("… " if start else "")
        + " ".join(words[start : start + limit])
        + (" …" if start + limit < len(words) else "")
    )


def verify_packet(row, intro, queries, ranking, chunks):
    key = row["doc_id"]
    sentences = {s[0]: s[2] for s in intro["sentences"]}
    coarse = dict(zip(sentences, clean_scores(row), strict=True))
    risks = {sid: 0.0 for sid in sentences}
    for v in ranking:
        risks[v["sid"]] = max(risks[v["sid"]], v["risk_score"])
    pool = set(top_ids(key, sentences, coarse, 5)) | set(top_ids(key, sentences, risks, 5))
    index = fulltext.BodyIndex(chunks)
    links, evidence, use = {}, {}, defaultdict(list)
    for sid, text in sentences.items():
        if sid not in pool:
            continue
        picked = index.retrieve(text, *queries[sid])
        links[sid] = [c["chunk_id"] for c in picked]
        for c in picked:
            evidence[c["chunk_id"]] = c
            use[c["chunk_id"]].append(text)
    limitation = next((c for c in chunks if c["kind"] == "limitation"), None)
    if limitation:
        cid = limitation["chunk_id"]
        evidence[cid] = limitation
        for sid, refs in links.items():
            if cid not in refs:
                refs.append(cid)
        use[cid].extend(sentences[sid] for sid in links)
    # Preserve the introduction; share one bounded, verbatim excerpt for each unique hit.
    intro_chars = sum(len(s[2]) for s in intro["sentences"]) + sum(map(len, intro["captions"]))
    budget = min(spec.EVIDENCE_WORDS, max(650, (20500 - intro_chars) // 6))
    limit = max(16, budget // len(evidence))
    extracts = {
        cid: [c["section"], c["page_or_lines"], excerpt(c["text"], " ".join(use[cid]), limit)]
        for cid, c in evidence.items()
    }
    return dict(**intro, candidates=links, body=extracts)


def request(arm, packet, *, original_format=False):
    if arm == "intro":
        prompt = spec.INTRO_PROMPT
        schema = spec.intro_schema([s[0] for s in packet["sentences"]])
    elif arm == "verify":
        prompt = spec.VERIFY_PROMPT
        schema = (spec.verify_schema if original_format else spec.constrained_verify_schema)(
            packet["candidates"]
        )
    else:
        raise ValueError("unknown LLM arm")
    return dict(
        model=spec.MODEL,
        instructions=prompt,
        reasoning=dict(effort=spec.EFFORT),
        input=json.dumps(packet, ensure_ascii=False, separators=(",", ":")),
        text=dict(
            format=dict(type="json_schema", name=f"stage5_{arm}", strict=True, schema=schema)
        ),
        store=False,
        max_output_tokens=spec.OUTPUT_TOKENS,
    )


def validate(arm, req, result):
    from jsonschema import Draft202012Validator

    if not Draft202012Validator(req["text"]["format"]["schema"]).is_valid(result):
        raise ValueError("SCHEMA_INVALID")
    if arm == "intro":
        ranked = result["ranking"]
        scores = [r["risk_score"] for r in ranked]
        if any(not np.isfinite(s) for s in scores) or any(not r["reason"].strip() for r in ranked):
            raise ValueError("RANKING_INVALID")
        return
    for v in verdicts(result).values():
        severity, verdict = v["severity"], v["verdict"]
        if (
            bool(v["actionable_fix"].strip()) != (severity >= 50)
            or verdict not in spec.ADVERSE
            and (severity > 25 or v["mismatch_type"] != "none")
            or v["body_evidence_ref"] == spec.NO_EVIDENCE
            and severity >= 50
        ):
            raise ValueError("VERDICT_INVALID")


def verdicts(result):
    # Both wire formats decode to exactly the registered fields; no score is transformed.
    decoded = {}
    for sid, v in result.items():
        if "verdict" in v:
            decoded[sid] = v
        else:
            item = next(iter(v.values()))
            decoded[sid] = dict(**item["assessment"], body_evidence_ref=item["body_evidence_ref"])
    return decoded
