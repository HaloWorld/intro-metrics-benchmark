"""Command line for the single-manuscript review."""

import argparse
import sys
from pathlib import Path

from jsonschema import ValidationError

from . import review, save
from .model import SCHEMA_VERSION
from .progress import cli_progress


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="publication-review",
        description="单篇论文投稿前诊断，默认评引言并检查正文。",
        allow_abbrev=False,
    )
    p.add_argument(
        "manuscript",
        help="稿件路径、论文链接、arXiv/OpenReview ID 或引言文字",
    )
    p.add_argument("--intro-only", action="store_true", help="只评引言，跳过正文检查")
    p.add_argument(
        "-q", "--quiet", action="store_true", help="隐藏进度，仍显示缺测和错误原因"
    )
    p.add_argument(
        "-o",
        "--out",
        type=Path,
        default=Path("publication-review-report"),
        help="报告输出目录（默认 %(default)s）",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {SCHEMA_VERSION}")
    args = p.parse_args(argv)
    try:
        with cli_progress(sys.stderr, args.quiet) as progress:
            result = review(
                args.manuscript,
                mode="intro" if args.intro_only else "full",
                progress=progress,
            )
            progress.start("写入报告")
            save(result, args.out)
    except (ValueError, OSError, ValidationError) as exc:
        print(
            "生成失败。"
            + (exc.message if isinstance(exc, ValidationError) else str(exc)),
            file=sys.stderr,
        )
        return 2
    print(args.out / "report.html")
    for module in ("intro", "body"):
        if result[module]["status"] == "withheld":
            print(f"{module} 缺测。{result[module]['reason']}", file=sys.stderr)
    return (
        0
        if result["intro"]["status"] == "ready"
        and result["body"]["status"] != "withheld"
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
