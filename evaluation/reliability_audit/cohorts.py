"""Read only the two approved populations. Keep sample metadata off the wire."""

import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from evaluation.calibration import study as calibration
from publication_review.model import REDACTION, canonical, sha
from publication_review.references import PROFILE_PATH
from publication_review.source import blocked, prepare
from publication_review.storage import dump

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "local/reliability-audit-v1"
RELEASE = ROOT / "local/history-text-v2/release"
DEV = ROOT / "evaluation/calibration"
CCF_TYPES = ROOT / "local/archive-research-pr1/inputs/ccf_types.tsv"
TYPES = ("method", "theory", "empirical", "resource")
TIERS = ("Reject", "Poster", "Spotlight", "Oral")
CCF = ("outside", "C", "B", "A")
SEED = 20261210
ID_PREFIX = re.compile(
    rb'^\{\s*"edition"\s*:\s*"[^"]+"\s*,\s*"blind_id"\s*:\s*"([a-z0-9]+)"\s*,'
)


def read(path):
    return json.loads(path.read_bytes())


def seal(path, value):
    if path.exists():
        if read(path) != value:
            raise ValueError(f"封存内容有变动：{path.name}")
    else:
        dump(path, value)


def screen_inputs():
    with gzip.open(RELEASE / "screen.jsonl.gz", "rt", encoding="utf-8") as handle:
        roster = [json.loads(line) for line in handle if line.strip()]
    wanted = {r["blind_id"]: r for r in roster}
    if (
        len(wanted) != 200
        or len({r["id"] for r in roster}) != 200
        or Counter(r["tier"] for r in roster) != dict(zip(TIERS, (40, 112, 26, 22)))
        or any(
            r["type"] not in TYPES
            or r["carrier"] not in ("initial_md_tex", "native_pdf", "transcript")
            for r in roster
        )
    ):
        raise ValueError("screen 名单、档次或稿型不符")
    seen = set()
    # The text archive is shared. Inspect only the leading blind ID; never decode,
    # hash, retain, or log an introduction outside the screen allowlist.
    with gzip.open(RELEASE / "intros.jsonl.gz", "rb") as handle:
        for line in handle:
            m = ID_PREFIX.match(line, 0, 180)
            if not m:
                raise ValueError("共享引言流缺少可先行筛选的编号")
            ident = m[1].decode()
            if ident not in wanted:
                continue
            meta, record = wanted[ident], json.loads(line)
            if (
                ident in seen
                or record["edition"] != meta["edition"]
                or record["blind_id"] != ident
                or sha(record["introduction"]) != meta["introduction_sha256"]
                or record["introduction_sha256"] != meta["introduction_sha256"]
            ):
                raise ValueError(f"screen/{ident} 名单与引言指纹不符")
            seen.add(ident)
            yield (
                {
                    "corpus": "screen",
                    "id": ident,
                    "edition": meta["edition"],
                    "tier": meta["tier"],
                    "type": meta["type"],
                    "carrier": meta["carrier"],
                    "type_source": "screen roster",
                    "source_sha256": meta["introduction_sha256"],
                },
                record["introduction"],
            )
    if seen != set(wanted):
        raise ValueError("screen 缺少引言：" + ", ".join(sorted(wanted.keys() - seen)))


def dev_inputs():
    reference = read(PROFILE_PATH)["dev_measurement"]
    if (
        reference["manifest_sha256"] != calibration.MANIFEST
        or reference["request_sha256"] != calibration.FROZEN_REQUESTS
        or reference["attempted"] != 120
    ):
        raise ValueError("CCF 开发集与产品参考分布的来源指纹不符")
    manifest = calibration.lock_read(
        DEV / "data/benchmark/dev.jsonl", reference["manifest_sha256"]
    )
    roster = [json.loads(line) for line in manifest.splitlines()]
    with CCF_TYPES.open(encoding="utf-8") as f:
        labels = {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}
    if len(labels) != 120 or set(labels) != {r["id"] for r in roster}:
        raise ValueError("CCF 稿型标注与名单不符")
    for meta, (paper, rank) in zip(roster, calibration.dev_papers(DEV), strict=True):
        ident = meta["id"]
        lab = labels[ident]
        if (
            lab["type"] not in TYPES
            or lab["text_sha256"] != paper["blind_id"]
            or rank != meta["rank"]
            or sha(paper["introduction"]) != paper["blind_id"]
        ):
            raise ValueError(f"ccf_dev/{ident} 原文、标注或分区指纹不符")
        yield (
            {
                "corpus": "ccf_dev",
                "id": ident,
                "edition": str(meta["year"]),
                "tier": rank,
                "type": lab["type"],
                "carrier": "pdf_extracted_txt",
                "type_source": "offline contribution coding",
                "type_anchor": lab["anchor"],
                "source_sha256": meta["txt_sha256"],
            },
            paper["introduction"],
        )


def prepare_row(meta, text):
    source = prepare({"introduction": text}, "intro", anonymity="author")
    if "type_anchor" in meta and meta["type_anchor"] not in source.intro:
        raise ValueError(f"{meta['id']} 离线稿型标注的引言块不存在")
    return {
        **meta,
        "text_sha256": sha(text),
        "prepared_sha256": sha(source.intro_text),
        "blocks_sha256": sha(canonical(list(source.intro.items()))),
        "blocks": source.intro,
        "text": source.intro_text,
        "joined_tails": source.joined_tails,
        "input_blocked": blocked(source.intro_check),
        "input_notes": source.intro_check["notes"]
        if blocked(source.intro_check)
        else [],
        "redaction_ids": [i for i, v in source.intro.items() if REDACTION.search(v)],
    }


def load_papers():
    papers = [
        prepare_row(m, t) for source in (screen_inputs, dev_inputs) for m, t in source()
    ]
    if len(papers) != 320 or len({r["text_sha256"] for r in papers}) != 320:
        raise ValueError("预定的 320 篇引言有重复或缺失")
    return sorted(papers, key=lambda p: (p["corpus"], p["id"]))


def subset(papers):
    selected = []
    for typ in TYPES:
        pool = [p for p in papers if p["corpus"] == "screen" and p["type"] == typ]
        if len(pool) < 10:
            raise ValueError(f"{typ} 不足十篇")
        tiers, carriers, cells = Counter(), Counter(), Counter()
        for _ in range(10):

            def priority(p, tiers=tiers, carriers=carriers, cells=cells):
                t, c = p["tier"], p["carrier"]
                return (tiers[t] + carriers[c], cells[t, c], sha(f"{SEED}/{p['id']}"))

            p = min(pool, key=priority)
            pool.remove(p)
            tiers[p["tier"]] += 1
            carriers[p["carrier"]] += 1
            cells[p["tier"], p["carrier"]] += 1
            selected.append(p["id"])
    return selected


def scan(papers):
    groups = defaultdict(list)
    for p in papers:
        for key in [
            "all",
            p["corpus"],
            "type/" + p["type"],
            p["corpus"] + "/type/" + p["type"],
            p["corpus"] + "/tier/" + p["tier"],
        ]:
            groups[key].append(p)
    return {
        k: {
            "papers": len(v),
            "hit_papers": sum(bool(p["redaction_ids"]) for p in v),
            "rate": sum(bool(p["redaction_ids"]) for p in v) / len(v),
            "hit_blocks": sum(len(p["redaction_ids"]) for p in v),
            "input_blocked": sum(p["input_blocked"] for p in v),
        }
        for k, v in sorted(groups.items())
    }
