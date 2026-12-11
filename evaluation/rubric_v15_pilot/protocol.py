import gzip
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from evaluation.eda_report.__main__ import digest_json
from evaluation.eda_report.data import RATINGS, whitelisted
from evaluation.reliability_audit.cohorts import read
from evaluation.rubric_v2_pilot.materials import QUOTAS, stratum
from publication_review import rubric
from publication_review.model import canonical, sha
from publication_review.reader import request_for
from publication_review.storage import digest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "local/rubric-v15-pilot"
S1 = ROOT / "local/reliability-audit-v1"
S2 = ROOT / "local/rubric-v2-stage2a"
EDA = ROOT / "local/eda-report"
TYPES = {"method": 15, "theory": 16, "empirical": 15, "resource": 14}
DIMS = ("advance", "mechanism", "support", "leverage")
MARKERS = ("③ 结果选句与 1.5／2 边界", "① 1.5／2／2.5 锚点", "② 四类稿型的 2 分闭环")
FROZEN_MANIFEST = "da511024a6f1d35cc25d690150ee0f597625e0b094fc226cc814d3ed386e6dcc"


def rubric_pair():
    original = rubric.RUBRIC.read_text()
    new = (HERE / "rubric_v15.md").read_text()
    restored = new
    for m in MARKERS:
        pattern = r"\n\*\*" + re.escape(m) + r"\*\*。[^\n]+\n"
        matches = re.findall(pattern, restored)
        if len(matches) != 1 or "④" in matches[0] or "leverage" in matches[0]:
            raise ValueError("微调段落超出指定范围")
        restored = re.sub(pattern, "", restored, count=1)
    if original != restored:
        raise ValueError("三处增补以外的 V1 文字发生改变")
    return original, new


def make_request(blocks, custom_id, rubrics, expected_v1_hash):
    req = request_for("v1", {"introduction": blocks})
    body = req["body"]
    if sha(canonical(body)) != expected_v1_hash:
        raise ValueError("匿名引言、模型、Schema 或冻结 V1 请求不符")
    old, new = rubrics
    instructions = body["input"][0]["content"]
    if instructions.count(old) != 1:
        raise ValueError("冻结量表在产品请求中无法唯一定位")
    body["input"][0]["content"] = instructions.replace(old, new, 1)
    req["custom_id"] = custom_id
    return req


def human_means(roster, selected, checks):
    # Reproduce the EDA join signature from the dedicated screen ratings only.
    # No review prose, shared introduction archive or held-out data is needed.
    screen = {p["id"]: p["edition"] for p in roster if p["corpus"] == "screen"}
    with gzip.open(RATINGS, "rb") as f:
        rows = sorted(
            (
                r["blind_id"],
                r["note_id"],
                r["modified_ms"],
                r["text_sha256"],
                r["rating"] if r["status"] == "verified" else None,
            )
            for r in whitelisted(f, screen)
        )
    if digest_json(rows) != checks["whitelist_review_join_sha256"]:
        raise ValueError("早期人类评分与 EDA 已核实的回执版本不同")
    groups = defaultdict(list)
    for paper, _, _, _, rating in rows:
        if paper in selected and rating is not None:
            groups[paper].append(rating)
    return {p: {"mean": mean(v), "n_reviews": len(v)} for p, v in groups.items()}


def materials():
    lock = read(S2 / "results.lock.json")
    checks = read(EDA / "checks.json")
    originals = {}
    for name in ("papers.json", "v1.json", "request_plan.json"):
        h = digest((S2 / name).read_bytes())
        if (
            h != lock[name]
            or checks["dedicated_file_sha256"].get(f"local/rubric-v2-stage2a/{name}", h)
            != h
        ):
            raise ValueError(f"Stage 2A 封存文件指纹不符 {name}")
        originals[name] = h
    papers, v1, prior = (
        read(S2 / n) for n in ("papers.json", "v1.json", "request_plan.json")
    )
    if (
        len(papers) != 60
        or len({p["text_sha256"] for p in papers}) != 60
        or Counter(p["type"] for p in papers) != TYPES
        or Counter(stratum(p) for p in papers)
        != {k: v for q in QUOTAS.values() for k, v in q.items()}
    ):
        raise ValueError("Stage 2A 名单、独立论文、稿型或分层不符")
    source_lock = read(S1 / "results.lock.json")
    if (
        source_lock != prior["source_lock"]
        or digest((S1 / "papers.json").read_bytes()) != source_lock["papers_sha256"]
    ):
        raise ValueError("Stage 1 原文或切块上下文指纹不符")
    plan1 = read(S1 / "request_plan.json")
    if plan1["study_id"] != source_lock["study_id"]:
        raise ValueError("Stage 1 登记身份不符")
    frozen = {
        k: v
        for k, v in plan1["protocol_sha256"].items()
        if k.startswith("publication_review/")
    }
    manifest = rubric.STANDARD / "manifest.json"
    if digest(manifest.read_bytes()) != FROZEN_MANIFEST:
        raise ValueError("冻结 V1 标准清单与版本库不符")
    frozen[str(manifest.relative_to(ROOT))] = FROZEN_MANIFEST
    for k, h in read(rubric.STANDARD / "manifest.json")["sha256"].items():
        name = str((rubric.STANDARD / k).relative_to(ROOT))
        if frozen.setdefault(name, h) != h:
            raise ValueError("Stage 1 与冻结 V1 标准指纹不同")
    if any(digest((ROOT / k).read_bytes()) != h for k, h in frozen.items()):
        raise ValueError("产品代码或冻结 V1 文件指纹不符")
    full = {(p["corpus"], p["id"]): p for p in read(S1 / "papers.json")}
    slots1 = {(s["corpus"], s["paper_id"], s["slot"]): s for s in plan1["slots"]}
    context = {}
    samples = [{k: v for k, v in p.items() if k != "blocks"} for p in papers]
    if samples != prior["sample"] or len(v1) != 120:
        raise ValueError("2A 样本与基线回执槽位不符")
    for p in papers:
        c, i = p["corpus"], p["id"]
        src = full[c, i]
        if (
            sha(canonical(list(p["blocks"].items()))) != p["blocks_sha256"]
            or src["blocks"] != p["blocks"]
            or sha(src["text"]) != p["prepared_sha256"]
        ):
            raise ValueError(f"{i} 编号原文指纹不符")
        ctx = {
            "text": src["text"],
            "joined_tails": src["joined_tails"],
            "v1_body_sha256": {},
        }
        for rnd in ("r1", "r2"):
            slot = slots1[c, i, rnd]
            if v1[f"{c}/{i}/{rnd}"]["custom_id"] != slot["custom_id"]:
                raise ValueError("V1 回执身份与原登记不同")
            ctx["v1_body_sha256"][rnd] = slot["body_sha256"]
        context[f"{c}/{i}"] = ctx
    human = human_means(
        plan1["roster"], {p["id"] for p in papers if p["corpus"] == "screen"}, checks
    )
    return (
        papers,
        v1,
        context,
        human,
        {
            "stage2a": originals,
            "stage1": source_lock,
            "frozen_v1": frozen,
            "early_ratings_join": checks["whitelist_review_join_sha256"],
        },
    )
