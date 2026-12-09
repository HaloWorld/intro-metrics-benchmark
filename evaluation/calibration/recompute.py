"""Rebuild all six profiles from anonymous grade vectors without private sources."""

import argparse
import gzip
import json
from pathlib import Path

from study import RANKS, dev_papers, measured_profiles

HERE = Path(__file__).resolve().parent


def rebuild():
    data = json.loads(gzip.decompress((HERE / "grades.json.gz").read_bytes()))
    groups = data.pop("grades")
    counts = {k: len(v) for k, v in groups.items()}
    if counts != {
        "accepted": 254,
        "rejected": 78,
        "A": 27,
        "B": 29,
        "C": 29,
        "outside": 28,
    }:
        raise ValueError("参考组分母已变")
    if len(list(dev_papers(HERE))) != 120:
        raise ValueError("开发集原件未通过指纹核验")
    for key in RANKS:
        states = data["dev_measurement"]["by_group"][key]
        if sum(states.values()) != 30 or states["valid"] != counts[key]:
            raise ValueError("开发集缺测计数不符")
    return {
        "dimension_order": data.pop("dimension_order"),
        "profiles": measured_profiles(groups),
        **data,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "standard", type=Path, help="需要比对的冻结 reference_profiles.json"
    )
    args = parser.parse_args()
    if rebuild() != json.loads(args.standard.read_bytes()):
        parser.exit(1, "参考线与冻结版本不同\n")
    print("6 组参考线及来源记录全部一致，已核对 120 篇开发集原件。")
