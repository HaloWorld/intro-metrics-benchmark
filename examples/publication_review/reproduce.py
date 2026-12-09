"""Render the three verified V1 samples without a model, credentials or research data."""

import argparse
import json
from pathlib import Path

from publication_review import save, validate

SAMPLES = ("cebdba6c", "6739e450", "6a0e7009")
SOURCE = Path(__file__).resolve().parent


def sample(key):
    if key not in SAMPLES:
        raise ValueError("未知样板")
    return validate(json.loads((SOURCE / key / "report.json").read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="写入三个样板的目标目录")
    args = parser.parse_args()
    if args.out.resolve() == SOURCE:
        parser.error("请选择不同于原始样板的输出目录")
    for key in SAMPLES:
        target = args.out / key
        save(sample(key), target)
        for name in ("report.html", "report.md", "report.json"):
            if (target / name).read_bytes() != (SOURCE / key / name).read_bytes():
                raise ValueError(f"{key}/{name} 与冻结样板有差异")
        print(target / "report.html")


if __name__ == "__main__":
    main()
