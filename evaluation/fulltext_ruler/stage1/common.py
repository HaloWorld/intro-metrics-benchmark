import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile

from ..data import LOCAL, ROOT, guarded

OUT = LOCAL / "fulltext-ruler-stage1a"
RUN = LOCAL / "fulltext-ruler-stage1b"
SEED = "fulltext-stage1a-20261211-v1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False)


def order(key, tag):
    return sha((SEED + "|" + tag + "|" + key).encode())


def write(path, value, *, raw=False):
    path = guarded(path)
    if not any(path.is_relative_to(root) for root in (OUT, RUN)):
        raise ValueError("Stage 1 output path required")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (
        value
        if raw
        else (
            json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode()
    )
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        tmp = Path(f.name)
    tmp.replace(path)
    return sha(data)


def read(p):
    p = guarded(p)
    with gzip.open(p, "rt") if p.suffix == ".gz" else p.open() as f:
        return json.load(f)


def rows(p):
    with gzip.open(guarded(p), "rt") as f:
        return [json.loads(l) for l in f]


def eligible_sources():
    s = read(LOCAL / "fulltext-ruler-stage0/summary.json")
    family_ex = read(LOCAL / "dataset-mr/data/benchmark/sampling/historical-exclusions.json")
    excluded_titles = set(family_ex["title_sha256"])
    known_forums = set(family_ex["known_forum_ids"])
    import unicodedata

    public = {r["blind_id"]: r for r in rows(LOCAL / "history-text-v2/release/inventory.jsonl.gz")}
    base = {}
    for a in s["paper_inventory"]:
        if (
            a["edition"] not in ("ICLR-2023", "ICLR-2025")
            or a["role"] == "confirmation"
            or a["source_bound_votes"] < 2
        ):
            continue
        p = public[a["blind_id"]]
        normalized = "".join(
            c for c in unicodedata.normalize("NFKD", p["title"]).casefold() if c.isalnum()
        )
        proof = (
            "archived_non_exposed_family"
            if not p["prior_family"]
            else (
                "excluded_before_T_draw"
                if sha(normalized.encode()) in excluded_titles or p["id"] in known_forums
                else None
            )
        )
        base[a["blind_id"]] = p | {
            "bound_scores": [r["score"] for r in a["rating_records"] if r["source_version_bound"]],
            "deadline": a["deadline_utc"],
            "gate": a["fulltext_gate"],
            "t_clearance": proof,
        }
    return base


def main_pool(p):
    return p["edition"] == "ICLR-2023" and p["carrier"] == "initial_md_tex"


def anonymous_inputs():
    import subprocess

    papers = eligible_sources()
    wanted = {p["id"] for p in papers.values() if p["t_clearance"]}
    meta = {}
    for y in (2023, 2025):
        path = guarded(LOCAL / f"historical400/work/cp-iclr{y}.zst")
        out = subprocess.check_output(["zstd", "-qdc", str(path)])
        for line in out.splitlines():
            r = json.loads(line)
            if r["id"] in wanted:
                meta[r["id"]] = {
                    k: r.get(k, "")
                    for k in (
                        "title",
                        "abstract",
                        "author",
                        "aff",
                        "aff_domain",
                        "supplementary_material",
                    )
                }
    intro = {
        r["blind_id"]: r["introduction"]
        for r in rows(LOCAL / "history-text-v2/release/intros.jsonl.gz")
        if r["blind_id"] in papers and papers[r["blind_id"]]["t_clearance"]
    }
    for k, p in papers.items():
        if p["t_clearance"]:
            p.update(meta=meta[p["id"]], intro=intro[k])
    return papers
