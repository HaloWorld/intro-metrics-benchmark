"""Prepare same-format local sources and seal the private orientation once."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

import argparse
import hashlib
import hmac
import json
import re
import secrets
from pathlib import Path

from filelock import FileLock

from publication_review.inputs import load_input
from publication_review.model import REDACTION
from publication_review.source import blocked, prepare
from publication_review.storage import digest

from .common import KINDS, ROOT, TYPES, WORK, add_work, fingerprint, read, save_once

FIELDS = {
    "pair_id",
    "paper_id",
    "paper_type",
    "pair_kind",
    "format",
    "old_source",
    "new_source",
}


def extract(path, fmt, work):
    if (
        not path.is_file()
        or fmt not in ("txt", "tex", "pdf")
        or path.suffix.lower() != "." + fmt
    ):
        raise ValueError(f"同一对须使用声明格式的本地文件：{path}")
    raw = path.read_bytes()
    if (raw.lstrip()[:5] == b"%PDF-") != (fmt == "pdf"):
        raise ValueError(f"扩展名与 PDF 文件头不符：{path}")
    if fmt == "txt":
        plain = raw.decode("utf-8-sig").lstrip()
        if plain.startswith("{") or re.search(
            r"\\(?:documentclass|begin\{document\}|section\{Introduction\})", plain
        ):
            raise ValueError("txt 输入应为纯文本，不能嵌入 JSON 或 LaTeX 稿件")
    paper = load_input(path, "intro", work / "cache", offline=True)
    source = prepare(paper, "intro", anonymity="author")
    unusable_blocks = []
    for ident, block in source.intro.items():
        match = REDACTION.search(block)
        if match:
            snippet = block[max(0, match.start() - 45) : match.end() + 45]
            unusable_blocks.append(f"{ident} …{snippet}…")
    if unusable_blocks:
        raise ValueError(
            f"{path.name} 有含脱敏占位符的不可引块：\n" + "\n".join(unusable_blocks)
        )
    if blocked(source.intro_check):
        raise ValueError(f"{path.name} 未通过输入检查：{source.intro_check['notes']}")
    if re.search(
        r"(?im)^\s*(?:old version|new version|旧版引言|新版引言|revision history)\s*[:：]|"
        r"\bin (?:this|our) revised (?:version|manuscript)\b|\\(?:added|deleted|replaced)\{",
        source.intro_text,
    ):
        raise ValueError(f"{path.name} 含显式修订标记，无法盲评")
    view = {
        "text": source.intro_text,
        "blocks": source.intro,
        "text_sha256": digest(source.intro_text.encode()),
        "blocks_sha256": fingerprint(list(source.intro.items())),
    }
    return view, digest(raw)


def prepare_pilot(manifest, work=WORK, seed=None):
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    with FileLock(work / "prepare.lock"):
        key_path = work / "blind_key.json"
        if key_path.exists():
            previous = read(key_path)
            if seed is not None and seed != previous["seed"]:
                raise ValueError("已有盲评密钥使用不同种子")
            seed = previous["seed"]
        if seed is None:
            seed = secrets.token_hex(32)

        def blind_hash(purpose, value):
            return hmac.new(
                seed.encode(), (purpose + "\0" + value).encode(), hashlib.sha256
            ).hexdigest()

        rows = [
            json.loads(line)
            for line in manifest.read_text().splitlines()
            if line.strip()
        ]
        if not rows:
            raise ValueError("manifest 为空")
        for row in rows:
            if set(row) != FIELDS or not all(
                isinstance(v, str) and v.strip() for v in row.values()
            ):
                raise ValueError("manifest 字段不齐或有空值")
            if row["paper_type"] not in TYPES or row["pair_kind"] not in KINDS:
                raise ValueError("稿型或改稿类型无效")
        for field in ("paper_id", "pair_id"):
            if len({r[field] for r in rows}) != len(rows):
                raise ValueError(f"{field} 重复，每篇论文只能入组一次")

        views, keys, owners = {}, {}, {}
        for kind in KINDS:
            group = sorted(
                (r for r in rows if r["pair_kind"] == kind),
                key=lambda r: blind_hash("order", r["pair_id"]),
            )
            offset = int(blind_hash("offset", kind), 16) % 2
            for i, row in enumerate(group):
                old, new = ("A", "B") if (i + offset) % 2 == 0 else ("B", "A")
                code = "P" + blind_hash("participant", row["pair_id"])[:16]
                pair, raw_hashes = {}, {}
                for src, slot in (("old_source", old), ("new_source", new)):
                    path = (manifest.parent / row[src]).resolve()
                    view, raw_hashes[src] = extract(path, row["format"], work)
                    owner = owners.setdefault(view["text_sha256"], code)
                    if owner != code:
                        raise ValueError("不同论文编号共用了同一份引言")
                    pair[slot] = view
                identical = pair["A"]["text"] == pair["B"]["text"]
                if identical != (kind == "exact_same_null"):
                    raise ValueError(f"{row['pair_id']} 的类型与送评引言是否相同不符")
                if kind == "exact_same_null" and len(set(raw_hashes.values())) != 1:
                    raise ValueError("完全相同对照要求原始文件也逐字节相同")
                views[code] = {s: pair[s] for s in ("A", "B")}
                keys[code] = {
                    k: row[k]
                    for k in (
                        "pair_id",
                        "paper_id",
                        "paper_type",
                        "pair_kind",
                        "format",
                    )
                }
                keys[code].update(new_slot=new, source_sha256=raw_hashes)
        preparation = {
            name: digest((ROOT / "publication_review" / name).read_bytes())
            for name in ("source.py", "inputs.py", "latex.py")
        }
        views = dict(sorted(views.items()))
        study_id = fingerprint([preparation, views])
        key = {
            "study_id": study_id,
            "seed": seed,
            "pairs": keys,
            "mapping_sha256": fingerprint([seed, keys]),
        }
        save_once(key_path, key)
        key_path.chmod(0o600)
        data = {"study_id": study_id, "preparation": preparation, "pairs": views}
        save_once(work / "prepared.json", data)
        return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_work(parser)
    parser.add_argument(
        "--manifest", type=Path, help="默认读取所选工作目录的 manifest.jsonl"
    )
    args = parser.parse_args()
    data = prepare_pilot(args.manifest or args.work / "manifest.jsonl", args.work)
    print(f"已准备 {len(data['pairs'])} 篇独立论文。研究目录 {args.work}")
