"""Export one offline Markdown reading packet and one JSON ballot per reader."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

import argparse
from html import escape
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from publication_review.storage import write_bytes

from .common import (
    VERSIONS,
    WORK,
    add_work,
    dataset,
    protocol_hashes,
    save_once,
    save_text,
    verify_plan,
)

VERDICTS = ("A明显好", "A略好", "无法区分", "B略好", "B明显好")
READERS = ("reader-1", "reader-2")
FIELDS = ("verdict", "changed_dims", "key_sentences", "remaining_gap")
GUIDE = """# 引言独立盲评

请独立阅读两份引言，依据它们明确陈述的主张和证据填写 ballot.json。

- ① 相对前作的推进。看引言是否指出可比较的既有工作，以及本作具体改变了什么。
- ② 机制为何有效。看方法、论证或研究设计怎样产生所说的推进，以及它依赖哪些条件。
- ③ 主张与证据匹配。沿全文查找量词、假设与适用边界，核对所引结果究竟支撑了多大范围。
- ④ 推进的下游影响。看这项推进让谁可以在什么条件下做成什么，是否给出了通向该用途的依据。

verdict 填 A明显好、A略好、无法区分、B略好、B明显好 之一。changed_dims 填涉及的维度编号列表。key_sentences 填具体补清或删去哪项条件或证据。remaining_gap 填仍缺证据的主张或范围，指出该句的适用条件。两个字段均填记录列表，确无对应项填 []。每条记录使用原文编号，如 {"version":"A","dimension":3,"excerpt_ids":["I0001"],"reason":"写出具体条件与判断理由"}。判某版更好时至少给一条变化句和对应维度。两版各有得失时可以判无法区分并分别记录。
key_sentences 中每条记录的 dimension 必须同时填入 changed_dims。即使判“无法区分”，只要记录了双方得失，也要填相应维度。
"""


def export(work=WORK):
    data = dataset(work)
    plan = verify_plan(work, data["study_id"], replay=True)
    if plan and plan["protocol_sha256"] != protocol_hashes():
        # Already-issued ballots retain the guide under which the readers received them.
        for reader in READERS:
            directory = work / "blind_packs" / reader
            with ZipFile(directory.with_suffix(".zip")) as pack:
                if sorted(pack.namelist()) != ["ballot.json", "read.md"] or any(
                    pack.read(name) != (directory / name).read_bytes()
                    for name in pack.namelist()
                ):
                    raise ValueError("旧批次原读者包与存档不符")
        return
    for reader in READERS:
        directory = work / "blind_packs" / reader
        sections = [GUIDE]
        ballot = {"study_id": data["study_id"], "reader_id": reader, "pairs": {}}
        for code, pair in data["pairs"].items():
            sections.append(f"## {code}")
            ballot["pairs"][code] = dict.fromkeys(FIELDS)
            for slot in VERSIONS:
                sections.append(f"### Version {slot}")
                for ident, original in pair[slot]["blocks"].items():
                    # Plain code blocks prevent manuscript Markdown from loading remote media.
                    sections.append(f"**{ident}**\n\n<pre>{escape(original)}</pre>")
        save_once(directory / "ballot.json", ballot)
        save_text(directory / "read.md", "\n\n".join(sections) + "\n")
        archive = BytesIO()
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as pack:
            for name in ("read.md", "ballot.json"):
                pack.writestr(
                    ZipInfo(name),
                    (directory / name).read_bytes(),
                    compress_type=ZIP_DEFLATED,
                )
        write_bytes(directory.with_suffix(".zip"), archive.getvalue())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_work(parser)
    work = parser.parse_args().work
    export(work)
    print(work / "blind_packs")
