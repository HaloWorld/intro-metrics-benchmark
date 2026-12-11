"""Read explicit local receipts. No dataset discovery, service clients or scoring code."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "local/eda-report"
S1 = ROOT / "local/reliability-audit-v1"
S2 = ROOT / "local/rubric-v2-stage2a"
PROSE = ROOT / "local/history-text-v2/release/early-reviews.jsonl.gz"
RATINGS = ROOT / "local/sol-v2-study-release/screen-human.jsonl.gz"
DIM = ("advance", "mechanism", "support", "leverage")
DNAME = ("① 相对前作的推进", "② 机制解释", "③ 主张与证据匹配", "④ 下游影响")
SHORT = ("①推进", "②机制", "③证据", "④影响")
TIERS = ("Reject", "Poster", "Spotlight", "Oral", "outside", "C", "B", "A")
TYPES = ("method", "theory", "empirical", "resource")
CARRIERS = ("initial_md_tex", "native_pdf", "transcript", "pdf_extracted_txt")
POP = ("联合", "screen", "ccf_dev")
NAME = dict(zip(TIERS, ("拒稿", "海报", "亮点", "口头", "目录外", "C", "B", "A")))
NAME.update(zip(TYPES, ("方法", "理论", "实证", "资源")))
NAME.update(zip(CARRIERS, ("初稿 MD/TeX", "原生 PDF", "转录本", "PDF 提取文本")))
NAME.update(
    screen="会议样本",
    ccf_dev="CCF 开发样本",
    valid="有效",
    recognized="认出弃权",
    citation_or_schema_fail="引文／格式失败",
    unusable="不可用",
    dependency_missing="上游缺测",
)
ED = ("ICLR-2022", "ICLR-2023", "ICLR-2025", "NeurIPS-2022")
ICLR = ("ICLR-2023", "ICLR-2025")
ITEMS = tuple(p + "_" + s for p in "AMSL" for s in ("B1", "B2", "S1", "S2"))
BLIND = re.compile(rb'(?<!\\)"blind_id"\s*:\s*"([a-f0-9]{24})"')
NAN = float("nan")


def read(path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            return json.load(stream)
    return json.loads(path.read_bytes())


def case_notes():
    from .guard import CASE_NOTES

    return read(ROOT / CASE_NOTES)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def whitelisted(lines, roster, decode=json.loads):
    """The key is in the header OR trailer, depending on the source edition."""
    for line in lines:
        edge = line if len(line) <= 512 else line[:256] + b"\n" + line[-256:]
        keys = BLIND.findall(edge)
        check(len(keys) == 1, "无法在记录首尾唯一定位盲号")
        key = keys[0].decode("ascii")
        if key not in roster:
            continue
        row = decode(line)
        check(row["blind_id"] == key and row["edition"] == roster[key], "白名单记录身份不符")
        yield row


def reviews_for(roster):
    check(len(roster) == 200, "评审关联必须先取得完整的 200 篇 screen 白名单")
    notes = {}
    with gzip.open(PROSE, "rb") as stream:
        for r in whitelisted(stream, roster):
            key = r["blind_id"], r["id"]
            check(key not in notes, "评语重复")
            check(hashlib.sha256(r["text"].encode()).hexdigest() == r["text_sha256"], "评语指纹不符")
            check(
                not r["first_author_reply_ms"] or r["modified_ms"] < r["first_author_reply_ms"],
                "评语晚于作者回复",
            )
            notes[key] = r
    seen = set()
    with gzip.open(RATINGS, "rb") as stream:
        for r in whitelisted(stream, roster):
            key = r["blind_id"], r["note_id"]
            check(key in notes and key not in seen, "数值评审错配或重复")
            n = notes[key]
            check(
                all(r[f] == n[f] for f in ("modified_ms", "source", "text_sha256")),
                "数值与正文版本不符",
            )
            seen.add(key)
            if r["status"] == "verified":
                check(type(r["rating"]) is int and 1 <= r["rating"] <= 10, "评分超界")
                n["rating"] = r["rating"]
    grouped = defaultdict(list)
    for (key, _), n in notes.items():
        grouped[key].append(n)
    check(set(grouped) == set(roster) and set(notes) == seen, "评语与白名单或数值回执覆盖不符")
    return grouped


@dataclass
class Paper:
    id: str
    corpus: str
    tier: str
    type: str
    edition: str
    carrier: str
    words: int
    blocks: int
    redacted: bool
    runs: dict = field(default_factory=dict)
    judges: dict = field(default_factory=dict)
    v2: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    cluster: int | None = None

    @property
    def good(self):
        return [r for r in self.runs.values() if r["status"] == "valid"]

    @property
    def vec(self):
        return np.mean([r["dims"] for r in self.good], axis=0) if self.good else np.full(4, np.nan)

    @property
    def score(self):
        # Each total is an exact multiple of 0.5. Average those directly to preserve
        # exact ties and inclusive cutoffs such as (8.5 + 9.5 + 9.0) / 3 == 9.
        rows = self.good
        return float(np.mean([r["total"] for r in rows])) if rows else NAN

    @property
    def hard(self):
        return int((self.vec < 2).sum()) if self.good else NAN

    @property
    def human(self):
        ratings = [r["rating"] for r in self.notes if "rating" in r]
        return np.mean(ratings) if ratings else NAN

    @property
    def spread(self):
        return np.ptp([r["total"] for r in self.good]) if len(self.good) >= 2 else NAN

    @property
    def sd(self):
        return np.std([r["total"] for r in self.good], ddof=1) if len(self.good) >= 2 else NAN

    @property
    def vgood(self):
        return [r for r in self.v2.values() if r["status"] == "valid"]

    def pair(self):
        rows = [self.runs[s] for s in ("r1", "r2")]
        return rows if all(r["status"] == "valid" for r in rows) else []

    def pairs(self):
        return list(combinations(self.good, 2))

    def item_vector(self, r):
        return np.array([float(r["items"][i]) for i in ITEMS])


def load():
    meta = read(S1 / "papers.json")
    papers = {
        r["id"]: Paper(
            **{k: r[k] for k in ("id", "corpus", "tier", "type", "edition", "carrier")},
            words=sum(
                len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", t)) for t in r["blocks"].values()
            ),
            blocks=len(r["blocks"]),
            redacted=bool(r["redaction_ids"]),
        )
        for r in meta
    }
    check(
        len(meta) == len(papers) == 320
        and Counter(p.corpus for p in papers.values()) == {"screen": 200, "ccf_dev": 120},
        "V1 名单错配",
    )
    for ident, notes in reviews_for(
        {p.id: p.edition for p in papers.values() if p.corpus == "screen"}
    ).items():
        papers[ident].notes = notes
    first = read(S1 / "step1-results.json")
    second = read(S1 / "step2-results.json")
    check(all(second.get(k) == v for k, v in first.items()), "第二步中的自由评分副本发生变化")
    for k, r in sorted(second.items(), key=lambda kv: kv[1]["slot"]):
        p = papers[r["paper_id"]]
        check(p.corpus == r["corpus"] and k == r["custom_id"], "V1 槽位错配")
        if r["status"] == "valid":
            check(
                len(r["dims"]) == 4
                and all(v in np.arange(0, 4.5, 0.5) for v in r["dims"])
                and sum(r["dims"]) == r["total"],
                "V1 四维不合法",
            )
        target = p.runs if k in first else p.judges
        check(r["slot"] not in target, "重复评分槽")
        target[r["slot"]] = r
    sub = read(S2 / "papers.json")
    stage2 = {r["id"] for r in sub}
    check(len(sub) == len(stage2) == 60, "V2 名单错配")
    by_id = {r["id"]: r for r in meta}
    for r in sub:
        check(
            all(
                r[k] == by_id[r["id"]][k]
                for k in ("edition", "tier", "type", "corpus", "carrier", "blocks_sha256")
            ),
            "V2 来源不一致",
        )
    for ident, r in read(S2 / "v1.json").items():
        c, i, s = ident.split("/")
        q = papers[i].runs[s]
        check(
            i in stage2
            and c == papers[i].corpus
            and all(q.get(k) == r.get(k) for k in ("response_id", "status", "total", "dims")),
            "V1 配对版本不符",
        )
    for r in sorted(read(S2 / "results.json").values(), key=lambda q: q["round"]):
        p = papers[r["paper_id"]]
        check(p.id in stage2 and p.corpus == r["corpus"] and r["round"] not in p.v2, "V2 槽位错配")
        if r["status"] == "valid":
            check(
                set(r["items"]) == set(ITEMS)
                and all(type(x) is bool for x in r["items"].values())
                and sum(r["items"].values()) == r["total"],
                "V2 判项不合法",
            )
        p.v2[r["round"]] = r
    for p in papers.values():
        check(set(p.runs) == ({"r1", "r2", "r3"} if p.corpus == "screen" else {"r1", "r2"}), "缺登记轮")
        check(not p.judges or set(p.judges) == {"e1_j1", "e1_j2", "e2_j1", "e2_j2"}, "冻结槽不齐")
        check(p.id not in stage2 or set(p.v2) == {"r1", "r2"}, "V2 登记不齐")
    aux = {
        "votes": read(S1 / "claim-review.json"),
        "summary": read(S2 / "summary.json"),
        "items": {r["id"]: r for r in read(ROOT / "evaluation/rubric_v2_pilot/checklist.json")},
        "grades": read(ROOT / "evaluation/calibration/grades.json.gz")["grades"],
        "repeat": read(ROOT / "local/archive-research-pr1/inputs/eda-repeat-summary.json")["summary"],
    }
    return list(papers.values()), aux


def raw_answers(papers, selected):
    """Read only the original groups behind these receipts, bound by two identifiers."""
    use = defaultdict(dict)
    for p in papers:
        for slot, r in p.runs.items():
            if p.id in selected and r["status"] == "valid":
                use[S1 / "groups" / f"{p.corpus}-{slot}" / "receipts.json"][r["custom_id"]] = r
        for slot, r in p.v2.items():
            if p.id in selected or r["status"] == "citation_or_schema_fail":
                use[S2 / "groups" / f"v2-{slot}" / "receipts.json"][r["custom_id"]] = r
    for path, wanted in use.items():
        group = read(path)
        for k, r in wanted.items():
            rec = group[k]
            check(
                k == rec["fingerprint"] and r["response_id"] == rec["response_id"],
                "原答与评分回执身份不符",
            )
            answer = rec["answer"]
            if "pack" in r:
                check([answer["judgments"][d]["level"] for d in DIM] == r["dims"], "原答分数不符")
            if "items" in r:
                check({i: v["met"] for i, v in answer["items"].items()} == r["items"], "原答判项不符")
            r["answer"] = answer
