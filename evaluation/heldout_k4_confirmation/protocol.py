import gzip
import json
from decimal import Decimal
from pathlib import Path

from evaluation.reliability_audit.cohorts import (
    ID_PREFIX,
    TIERS,
    TYPES,
    prepare_row,
    read,
    seal,
)
from evaluation.reliability_audit.protocol import VOCAB_FILE, VOCAB_SHA, price
from publication_review import batch
from publication_review.model import canonical, sha
from publication_review.reader import request_for
from publication_review.storage import digest, dump, write_bytes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "local/heldout-k4-confirmation"
RELEASE = ROOT / "local/history-text-v2/release"
DEV = ROOT / "local/reliability-audit-v1"
ROSTER_HASH = "c1c72646be922b263f046de8bc7cf91e1d0918646b587c3f320c7055a2b0f78a"
FROZEN = "da511024a6f1d35cc25d690150ee0f597625e0b094fc226cc814d3ed386e6dcc"
CAP = Decimal(60)
SLOTS = tuple(f"{wave}{n}" for wave in "ab" for n in range(1, 5))
WAVES = {"a": SLOTS[:4], "b": SLOTS[4:]}
DIMS = ("advance", "mechanism", "support", "leverage")
REASONS = ("valid", "recognized", "unusable", "citation_or_schema_fail", "api_error")
DEPENDENCIES = (
    "evaluation/reliability_audit/cohorts.py",
    "evaluation/reliability_audit/protocol.py",
    "evaluation/reliability_audit/statistics.py",
    "evaluation/rubric_v2_pilot/runner.py",
    "evaluation/rubric_v15_pilot/models.py",
    "evaluation/rubric_v2_pilot/analysis.py",
    "evaluation/eda_report/sections.py",
    "evaluation/eda_report/data.py",
    "evaluation/eda_report/stats.py",
    "evaluation/revision_pilot/run_regrade.py",
)


def materials(release=RELEASE):
    path = release / "confirmation.jsonl.gz"
    if (
        digest(path.read_bytes()) != ROSTER_HASH
        or read(release / "manifest.json")["files"][path.name] != ROSTER_HASH
    ):
        raise ValueError("confirmation release 名单指纹不符")
    with gzip.open(path, "rb") as f:
        roster = [json.loads(line) for line in f if line.strip()]
    allowed = {m["blind_id"]: m for m in roster}
    if (
        len(roster) != 200
        or len(allowed) != 200
        or len({m["id"] for m in roster}) != 200
        or len({m["introduction_sha256"] for m in roster}) != 200
        or any(m["tier"] not in TIERS or m["type"] not in TYPES for m in roster)
    ):
        raise ValueError("200 篇独立论文、稿型或档次不符")
    with gzip.open(release / "intros.jsonl.gz", "rb") as stream:
        papers = select_intros(stream, allowed)
    if len(papers) != 200 or len({p["blocks_sha256"] for p in papers}) != 200:
        raise ValueError("缺少唯一的 200 篇编号引言")
    return papers


def select_intros(lines, allowed):
    papers = {}
    for line in lines:
        header = ID_PREFIX.match(line, 0, 180)
        if not header:
            raise ValueError("共享原文无法先筛盲号")
        i = header[1].decode()
        if i not in allowed:
            continue
        meta = allowed[i]
        r = json.loads(line)
        h = meta["introduction_sha256"]
        if (
            i in papers
            or r["blind_id"] != i
            or r["edition"] != meta["edition"]
            or r["introduction_sha256"] != h
            or sha(r["introduction"]) != h
        ):
            raise ValueError(f"{i} 原文或匹配身份不符")
        paper = prepare_row(
            {
                "id": i,
                "corpus": "confirmation",
                "source_sha256": h,
                **{
                    k: meta[k]
                    for k in ("edition", "tier", "type", "carrier", "review_count")
                },
            },
            r["introduction"],
        )
        papers[i] = paper
    if papers.keys() != allowed.keys():
        raise ValueError("白名单原文未完整取回")
    return [papers[i] for i in sorted(papers)]


def hashes():
    product = ROOT / "publication_review"
    manifest = product / "standards/v1/manifest.json"
    if digest(manifest.read_bytes()) != FROZEN:
        raise ValueError("冻结 V1 manifest 不符")
    original = read(DEV / "request_plan.json")["protocol_sha256"]
    for path, h in original.items():
        if (
            path.startswith("publication_review/")
            and digest((ROOT / path).read_bytes()) != h
        ):
            raise ValueError("产品与 Stage 1 冻结版本不同")
    for file, h in read(manifest)["sha256"].items():
        if digest((manifest.parent / file).read_bytes()) != h:
            raise ValueError("冻结量表文件不符")
    files = [
        *product.glob("*.py"),
        *manifest.parent.glob("*.json"),
        manifest.parent / "rubric.md",
        *(ROOT / n for n in DEPENDENCIES),
    ]
    files += list(HERE.glob("*.py")) + [
        HERE / "cluster_reference.json",
        HERE / "README.md",
        HERE / "rules.json",
    ]
    return {
        str(p.relative_to(ROOT)): digest(p.read_bytes())
        for p in sorted(files)
        if not p.name.startswith("test_")
    }


def request(p, slot, study):
    r = request_for("v1", {"introduction": p["blocks"]})
    body = r["body"]
    if (
        body["model"] != "gpt-6.2-sol"
        or body["reasoning"]["effort"] != "medium"
        or body["max_output_tokens"] != 4000
        or r["url"] != "/v1/responses"
    ):
        raise ValueError("冻结的产品请求不符")
    return {**r, "custom_id": f"k4-{study[:16]}-{sha(p['id'])[:18]}-{slot}"}


def preflight(work=WORK):
    from filelock import FileLock

    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    with FileLock(work / "prepare.lock"):
        papers = materials()
        code = hashes()
        rules = read(HERE / "rules.json")
        scan = {
            "papers": len(papers),
            "hit_papers": sum(bool(p["redaction_ids"]) for p in papers),
            "hit_blocks": sum(len(p["redaction_ids"]) for p in papers),
            "input_blocked": sum(p["input_blocked"] for p in papers),
            "hits": {p["id"]: p["redaction_ids"] for p in papers if p["redaction_ids"]},
        }
        vocab = work / "tokenizer" / VOCAB_FILE
        raw = (DEV / "tokenizer" / VOCAB_FILE).read_bytes()
        if digest(raw) != VOCAB_SHA:
            raise ValueError("离线词表指纹不符")
        if not vocab.exists():
            write_bytes(vocab, raw)
        if digest(vocab.read_bytes()) != VOCAB_SHA:
            raise ValueError("本批词表指纹不符")
        roster = [
            {
                k: p[k]
                for k in (
                    "id",
                    "edition",
                    "tier",
                    "type",
                    "carrier",
                    "source_sha256",
                    "prepared_sha256",
                    "blocks_sha256",
                )
            }
            for p in papers
        ]
        study = sha(
            canonical(
                ["heldout-k4-confirmation", str(CAP), ROSTER_HASH, roster, rules, code]
            )
        )
        slots = []
        groups = {r: [] for r in SLOTS}
        for p in papers:
            row = request(p, SLOTS[0], study)
            body = row["body"]
            h = sha(canonical(body))
            reservation = price(body, vocab.parent)
            for slot in SLOTS:
                req = {
                    **row,
                    "custom_id": f"k4-{study[:16]}-{sha(p['id'])[:18]}-{slot}",
                }
                groups[slot].append(req)
                slots.append(
                    {
                        "paper_id": p["id"],
                        "slot": slot,
                        "custom_id": req["custom_id"],
                        "body_sha256": h,
                        **reservation,
                    }
                )
        if len({r["custom_id"] for r in slots}) != 1600:
            raise ValueError("独立槽位不符")
        waves = {
            w: {
                k: str(sum(Decimal(s[k]) for s in slots if s["slot"] in group))
                for k in ("reserve_usd", "estimated_usd")
            }
            for w, group in WAVES.items()
        }
        ready = scan["hit_papers"] <= 20 and Decimal(waves["a"]["reserve_usd"]) <= CAP
        status = "ready" if ready else "halted_scan_or_budget"
        plan = {
            "study_id": study,
            "cap_usd": str(CAP),
            "status": status,
            "scan": scan,
            "hashes": code,
            "rules": rules,
            "roster_sha256": ROSTER_HASH,
            "roster": roster,
            "waves": waves,
            "model": batch.MODEL,
            "effort": "medium",
            "slots": slots,
        }
        seal(work / "papers.json", papers)
        seal(work / "request_plan.json", plan)
        with FileLock(work / "budget.lock"):
            lp = work / "budget.json"
            if not lp.exists():
                if (work / "batch-cache").exists() or (work / "groups").exists():
                    raise ValueError("已有远端任务却缺少账本")
                dump(
                    lp,
                    {
                        "study_id": study,
                        "cap_usd": str(CAP),
                        "peak_usd": "0",
                        "groups": {},
                        "waves": {},
                    },
                )
            ledger = read(lp)
            if ledger["study_id"] != study or Decimal(ledger["cap_usd"]) != CAP:
                raise ValueError("预算与登记身份不同")
        lines = [
            f"{s['slot']} {s['custom_id']} {s['body_sha256']} {s['estimated_usd']} {s['reserve_usd']}"
            for s in slots
        ]
        conclusion = f"200 篇原文指纹通过。REDACTION {scan['hit_papers']}/200 篇，{scan['hit_blocks']} 块。两波各 800 个请求；每波预留 US${waves['a']['reserve_usd']}，预计合计 US${sum(Decimal(w['estimated_usd']) for w in waves.values())}。上限 US${CAP}。{status}"
        write_bytes(
            work / "dry-run.txt", ("\n".join(lines + [conclusion]) + "\n").encode()
        )
        return plan, groups, papers
