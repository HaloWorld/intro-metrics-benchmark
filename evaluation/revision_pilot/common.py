import json
from pathlib import Path

from publication_review.model import INTRO, canonical, sha
from publication_review.storage import digest, dump, write_bytes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "local" / "revision-pilot"
KINDS = ("real_revision", "paraphrase_null", "exact_same_null")
TYPES = ("theory", "method", "empirical", "resource")
VERSIONS = ("A", "B")
DIMS = tuple(INTRO)


def add_work(parser):
    parser.add_argument("--work", type=Path, default=WORK, help="本批次的独立工作目录")


def read(path):
    return json.loads(path.read_bytes())


def fingerprint(value):
    return sha(canonical(value))


def save_text(path, text):
    write_bytes(path, text.encode("utf-8"))


def save_once(path, value):
    if path.exists():
        if read(path) != value:
            raise ValueError(f"已封存文件与当前输入不同：{path}")
    else:
        dump(path, value)


def dataset(work=WORK):
    data = read(work / "prepared.json")
    if data["study_id"] != fingerprint([data["preparation"], data["pairs"]]):
        raise ValueError("盲化材料指纹不符")
    return data


def key_for(work, data):
    key = read(work / "blind_key.json")
    if key["study_id"] != data["study_id"] or set(key["pairs"]) != set(data["pairs"]):
        raise ValueError("盲评密钥与本批材料不匹配")
    if key["mapping_sha256"] != fingerprint([key["seed"], key["pairs"]]):
        raise ValueError("盲评映射指纹不符")
    return key


def protocol_hashes():
    files = [
        HERE / name
        for name in (
            "common.py",
            "prepare_pilot.py",
            "import_human.py",
            "export_blind_pack.py",
            "methods.py",
            "pairwise.schema.json",
            "runner.py",
            "run_regrade.py",
            "analyze_pilot.py",
        )
    ]
    files.extend(
        ROOT / "publication_review" / name
        for name in (
            "reader.py",
            "rubric.py",
            "review.py",
            "source.py",
            "model.py",
            "batch.py",
            "standards/v1/rubric.md",
            "standards/v1/scoring.json",
        )
    )
    return {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in files}


SMOKE_PROTOCOL = "4e2789118a813ed49b31a71997016eb177495bf6c3939d7f51b4c3457600bc71"


def verify_plan(work, study_id, *, replay=False):
    path = work / "request_plan.json"
    if path.exists():
        plan = read(path)
        hashes = plan["protocol_sha256"]
        archived = replay and fingerprint(hashes) == SMOKE_PROTOCOL
        if plan["study_id"] != study_id or (
            not archived and hashes != protocol_hashes()
        ):
            raise ValueError("研究材料或判读规则与首次主试请求清单不符")
        return plan
