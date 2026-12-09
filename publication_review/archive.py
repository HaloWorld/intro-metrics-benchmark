"""Replay the three named historical cases from original answers and verified source blocks."""

import gzip
import json
import os
from pathlib import Path

from scripts.reviewer_criteria.files import REPORT, checked
from .model import ROOT, sha, validate
from .source import Source, excerpts, mask, off
from .reader import billing, receipt
from .review import no_body, run_source

SAMPLES = ("cebdba6c", "6739e450", "6a0e7009")


def rows(path, expected, ident):
    with gzip.open(checked(path, expected), "rt") as f:
        return [
            r
            for line in f
            if ident in line and (r := json.loads(line))["blind_id"] == ident
        ]


def one(records, **where):
    matches = [r for r in records if all(r.get(k) == v for k, v in where.items())]
    if len(matches) != 1:
        raise ValueError("未找到唯一的归档记录")
    return matches[0]


class ArchiveReader:
    def __init__(self, answers, receipts):
        self.answers = answers
        self.original = receipts
        self.receipts = []

    def read(self, stage, payload):
        self.receipts.append(receipt(stage, self.original[stage], "archive"))
        return self.answers[stage]


def bundled_sample(prefix, mode):
    """Re-render an already verified sample without needing the research checkout."""
    path = ROOT / "examples/publication_review" / prefix / "report.json"
    report = validate(json.loads(path.read_bytes()))
    if mode == "intro":
        report["mode"] = mode
        report["body"] = no_body("not_requested", "本次只评引言")
        quality = report["quality"]
        quality["body"] = off()
        quality["citations"] = {
            "text_verified": sum(
                len(item["citations"]) for item in report["intro"]["items"].values()
            ),
            "figure_verified": 0,
            "failed": 0,
            "issues": [],
        }
        quality["billing"] = billing(
            [r for r in quality["billing"]["receipts"] if r["stage"] == "v1"]
        )
    return validate(report)


def sample(prefix, *, mode="full", source_cache=None, archive_root=None):
    """Load a shipped report, or recheck the named sample against explicitly supplied local sources."""
    if prefix not in SAMPLES or mode not in ("intro", "full"):
        raise ValueError("未知样板或模式")
    if source_cache is None:
        if archive_root:
            raise ValueError("重新核对原答还需指定 --source-cache")
        return bundled_sample(prefix, mode)
    root = Path(archive_root or os.environ.get("PUBLICATION_ARCHIVE_ROOT") or REPORT)
    v1_root = root / "sol_v2_history"
    v3_root = root / "v3_maintext"
    note = json.loads(
        (ROOT / "examples/publication_review/editorial-notes.json").read_bytes()
    )[prefix]
    ident = note["id"]
    local = Path(source_cache)
    w = local / "v3-maintext"
    lock = json.loads((v1_root / "screen-read-lock.json").read_bytes())["files"]
    records = rows(
        v1_root / "screen-read.jsonl.gz", lock["screen-read.jsonl.gz"], ident
    )
    answer = one(records, mode="numbered")
    original = one(
        rows(
            v1_root / "screen-read-usage.jsonl.gz",
            lock["screen-read-usage.jsonl.gz"],
            ident,
        ),
        mode="numbered",
    )
    if original["fingerprint"] != answer["fingerprint"]:
        raise ValueError("引言原答与用量回执不匹配")
    # The text is the exact original V1 input. V3's intro paragraph numbers were different.
    intro = json.loads((w / "raw-packets" / (ident + ".json")).read_bytes())["intro"]
    if sha(intro) != note["intro_sha"]:
        raise ValueError("引言来源指纹不符")
    roster = json.loads((v3_root / "cohort-lock.json").read_bytes())
    paper = one(rows(v3_root / "scoring-roster.jsonl.gz", roster["roster"], ident))
    if paper["reasons"]:
        raise ValueError("样板未通过归档全文材料门禁")
    ib = {f"I{i:04d}": mask(intro[a:b]) for i, (a, b) in enumerate(excerpts(intro), 1)}
    typ = paper["type"]
    v1 = answer["answer"] | dict(revisions=note["revisions"], paper_type=typ)
    answers = {"v1": v1}
    receipts = {"v1": original}
    qc = dict(
        anonymity="archive_verified",
        completeness="archive_verified",
        notes=[
            "已绑定归档匿名稿与材料门禁。分项及保留意见取自原答；样板的中文改写建议和核查问句由编辑整理。"
        ],
    )
    src = Source(ident, typ, ib, {}, {}, {}, qc, off())
    visuals = {}
    if mode == "full":
        pkt = json.loads(
            checked(
                w / "packets" / (ident + ".json"), paper["packet_sha256"]
            ).read_bytes()
        )
        src.targets = {"A" + b["id"][1:]: b["text"] for b in pkt["intro"]}
        src.body = {b["id"]: b["text"] for b in pkt["blocks"]}
        src.body_check = dict(
            anonymity="archive_verified",
            completeness="archive_verified",
            notes=[
                "同版全文及其配图已通过历史材料门禁。本次按原正文块号复核。逐字定位与判断是否正确分别核算。"
            ],
        )
        raw = one(
            rows(
                v3_root / "blind-reviews.jsonl.gz",
                "c6e25e128ed8b0b21dad41a21783279bc5e557e2fb88fc2f1fe93c8050cafc12",
                ident,
            )
        )
        usage = rows(
            v3_root / "usage.jsonl.gz",
            "6c1c8242a20d1ead26be6424c10127c60c82c11ed38bdc039eb56b3a486b53b3",
            ident,
        )
        for a, b in (("claims", "claims"), ("risks", "verify")):
            receipts[a] = one(usage, stage=b)
            if (
                raw[b]["status"] != "completed"
                or raw[b]["answer"]["status"] != "scored"
            ):
                raise ValueError("缺少完整的归档原答")
        answers["claims"] = dict(
            status="ready",
            claims=[
                dict(claim=c["claim"], quote=c["quote"], block="A" + c["block"][1:])
                for c in raw["claims"]["answer"]["claims"]
            ],
        )
        audits = raw["verify"]["answer"]["audits"]
        items = {}
        for axis, findings in note["items"].items():
            evidence = {c["block"]: c for c in audits[axis]["evidence"]}
            items[axis] = []
            for item in findings:
                refs = []
                for bid in item["blocks"]:
                    archival = evidence.get(bid)
                    if not archival and not (
                        item["level"] == "external"
                        and audits[axis]["external_detail_unavailable"]
                    ):
                        raise ValueError("编辑提示缺少原答来源")
                    quote = note["extra_quotes"].get(bid) or archival["quote"]
                    if archival and archival["kind"] == "visual":
                        rule = note["visuals"][bid]
                        if rule["label"] != quote:
                            raise ValueError("图像标签与原答不同")
                        images = [
                            (b["id"], v)
                            for b in pkt["blocks"]
                            for v in b["figures"]
                            if v["sha256"] == rule["sha"]
                        ]
                        if len(images) != 1 or images[0][0] != bid:
                            raise ValueError("图像未能定位至唯一正文块")
                        checked(local / images[0][1]["file"], rule["sha"])
                        visuals[bid, quote] = rule["sha"]
                    refs.append(dict(block=bid, quote=quote))
                items[axis].append(
                    {k: item[k] for k in ("level", "question", "action")}
                    | dict(references=refs)
                )
        answers["risks"] = dict(status="ready", items=items)
    result = run_source(src, mode, ArchiveReader(answers, receipts), visuals)
    if result["intro"]["status"] != "ready" or (
        mode == "full" and result["body"]["status"] != "ready"
    ):
        raise ValueError(
            "归档样板未通过证据核验："
            + str(result["quality"]["citations"]["issues"])
            + result["intro"]["reason"]
            + result["body"]["reason"]
        )
    return result
