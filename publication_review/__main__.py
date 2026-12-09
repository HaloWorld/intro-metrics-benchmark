"""python -m publication_review --input paper.md --mode full --out reports/my-paper"""

import argparse
import os
import sys
from pathlib import Path

from jsonschema import ValidationError
from .archive import SAMPLES, sample
from .review import review
from .render import save
from .source import load_input


def main(argv=None):
    p = argparse.ArgumentParser(description="从单篇匿名稿生成作者报告")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--input", type=Path, help="单篇 UTF-8 Markdown、TXT 引言或 JSON"
    )
    group.add_argument("--sample", choices=SAMPLES, help="离线核对并重建一个历史样板")
    p.add_argument("--mode", choices=("intro", "full"), default="intro")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cache", type=Path, help="产品 Batch 回执缓存")
    p.add_argument("--offline", action="store_true", help="只准使用已有回执")
    p.add_argument(
        "--source-cache",
        type=Path,
        default=os.environ.get("PUBLICATION_SOURCE_CACHE"),
        help="历史原稿 local 目录，仅用于 --sample",
    )
    p.add_argument(
        "--archive-root",
        type=Path,
        help="原答所在的本地 reports/reviewer_criteria 目录，与 --source-cache 合用",
    )
    args = p.parse_args(argv)
    try:
        result = (
            sample(
                args.sample,
                mode=args.mode,
                source_cache=args.source_cache,
                archive_root=args.archive_root,
            )
            if args.sample
            else review(
                load_input(args.input, args.mode),
                mode=args.mode,
                cache=args.cache,
                offline=args.offline,
            )
        )
        save(result, args.out)
    except (ValueError, OSError, ValidationError) as exc:
        print(
            "生成失败。"
            + (exc.message if isinstance(exc, ValidationError) else str(exc)),
            file=sys.stderr,
        )
        return 2
    print(args.out / "report.json")
    return (
        0
        if result["intro"]["status"] == "ready"
        and result["body"]["status"] != "withheld"
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
