"""Validate two complete independent ballots, then unblind and freeze the reference."""

if __name__ == "__main__" and not __package__:
    from _standalone import package

    __package__ = package()

import argparse
from pathlib import Path

from filelock import FileLock

from .common import (
    VERSIONS,
    WORK,
    add_work,
    dataset,
    key_for,
    read,
    save_once,
    verify_plan,
)
from .export_blind_pack import FIELDS, READERS, VERDICTS


def validate_ballot(ballot, data):
    if (
        set(ballot) != {"study_id", "reader_id", "pairs"}
        or ballot["reader_id"] not in READERS
        or ballot["study_id"] != data["study_id"]
        or set(ballot["pairs"]) != set(data["pairs"])
    ):
        raise ValueError("读者、论文名单或盲评批次不匹配")
    for code, entry in ballot["pairs"].items():
        if set(entry) != set(FIELDS) or entry["verdict"] not in VERDICTS:
            raise ValueError(f"{code} 缺有效五档判定")
        dims = entry["changed_dims"]
        if (
            not isinstance(dims, list)
            or any(type(d) != int or d not in range(1, 5) for d in dims)
            or len(set(dims)) != len(dims)
        ):
            raise ValueError(f"{code} changed_dims 应为 1–4 的无重复列表")
        for field in ("key_sentences", "remaining_gap"):
            entries = entry[field]
            if not isinstance(entries, list):
                raise TypeError(f"{code} 的 {field} 未填写，确无相应项请填 []")
            for note in entries:
                if not isinstance(note, dict) or set(note) != {
                    "version",
                    "dimension",
                    "excerpt_ids",
                    "reason",
                }:
                    raise ValueError(f"{code} 句子记录字段不符")
                slot, dim, ids = note["version"], note["dimension"], note["excerpt_ids"]
                if (
                    slot not in VERSIONS
                    or type(dim) != int
                    or dim not in range(1, 5)
                    or not isinstance(note["reason"], str)
                    or not note["reason"].strip()
                    or not isinstance(ids, list)
                    or not ids
                    or any(
                        not isinstance(k, str)
                        or k not in data["pairs"][code][slot]["blocks"]
                        for k in ids
                    )
                    or len(ids) != len(set(ids))
                    or (field == "key_sentences" and dim not in dims)
                ):
                    raise ValueError(f"{code} 句子、版本、维度或理由无效")
        if entry["verdict"] != "无法区分" and not entry["key_sentences"]:
            raise ValueError(f"{code} 判胜须给出具体变化句")


def agreement(pairs):
    n = len(pairs)
    observed = sum(abs(x - y) for x, y in pairs) / n
    expected = sum(abs(x - y) for x, _ in pairs for _, y in pairs) / (n * n)
    exact = sum(x == y for x, y in pairs)
    return {
        "n": n,
        "exact_n": exact,
        "exact_rate": exact / n,
        "linear_weighted_kappa": 1 - observed / expected if expected else None,
    }


def import_ballots(paths, work=WORK):
    data = dataset(work)
    verify_plan(work, data["study_id"], replay=True)
    key = key_for(work, data)
    ballots = [read(path) for path in paths]
    for ballot in ballots:
        validate_ballot(ballot, data)
    if len(ballots) != 2 or {b["reader_id"] for b in ballots} != set(READERS):
        raise ValueError("需要两位不同读者各自的填写表")
    pairs, votes = {}, []
    for code in data["pairs"]:
        ratings = {b["reader_id"]: b["pairs"][code] for b in ballots}
        orientation = 1 if key["pairs"][code]["new_slot"] == "B" else -1
        x, y = [
            (VERDICTS.index(ratings[r]["verdict"]) - 2) * orientation for r in READERS
        ]
        votes.append((x, y))
        if x == y == 0:
            label, magnitude = "no_change", "none"
        elif x * y > 0:
            label = "new_better" if x > 0 else "old_better"
            magnitude = "clear" if max(abs(x), abs(y)) == 2 else "slight"
        else:
            label, magnitude = "reader_disagreement", None
        pairs[code] = {
            "gold": label,
            "magnitude": magnitude,
            "ratings": ratings,
            "signed_ratings_new_minus_old": dict(zip(READERS, (x, y))),
        }
    result = {
        "study_id": data["study_id"],
        "agreement": agreement(votes),
        "pairs": pairs,
    }
    with FileLock(work / "human_gold.lock"):
        save_once(work / "human_gold.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_work(parser)
    parser.add_argument("ballots", type=Path, nargs=2)
    args = parser.parse_args()
    print(import_ballots(args.ballots, args.work)["agreement"])
