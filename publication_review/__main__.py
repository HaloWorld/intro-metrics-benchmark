"""Command line for the single-manuscript review."""

import argparse
import sys
from pathlib import Path

from jsonschema import ValidationError

from . import review, save


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="publication-review", description="单篇论文投稿前诊断"
    )
    p.add_argument(
        "manuscript",
        nargs="?",
        help="本地 PDF、Markdown、TXT、JSON，或论文链接、arXiv/OpenReview ID",
    )
    p.add_argument("--input", dest="input_option", help=argparse.SUPPRESS)
    p.add_argument(
        "--mode",
        choices=("intro", "full"),
        default="intro",
        help="只评引言（默认），或同时检查正文",
    )
    p.add_argument(
        "--anonymity",
        choices=("author", "strict"),
        default="author",
        help="作者自查（默认），或严格双盲拦截",
    )
    p.add_argument(
        "--transport",
        choices=("sync", "batch"),
        default="sync",
        help="同步请求（默认），或低成本 Batch",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path("publication-review-report"),
        help="报告输出目录",
    )
    p.add_argument("--cache", type=Path, help="覆盖用户缓存目录")
    p.add_argument(
        "--offline", action="store_true", help="只读本地稿件或已缓存的下载与回执"
    )
    p.add_argument(
        "--reselect-citations",
        action="store_true",
        help="复用已有全文回执，只重选缺测的正文引文，最多新增一次模型请求",
    )
    p.add_argument("--version", action="version", version="%(prog)s 1.0.1")
    args = p.parse_args(argv)
    if bool(args.manuscript) == bool(args.input_option):
        p.error("请提供一篇稿件")
    try:
        result = review(
            args.manuscript or args.input_option,
            mode=args.mode,
            anonymity=args.anonymity,
            transport=args.transport,
            cache=args.cache,
            offline=args.offline,
            reselect_citations=args.reselect_citations,
        )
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
            if (
                module == "body"
                and result[module]["reason"].startswith("B")
                and "短引" in result[module]["reason"]
                and not args.reselect_citations
            ):
                print(
                    "可用 --mode full --reselect-citations 复用原评审，只重选失败引文。",
                    file=sys.stderr,
                )
    return (
        0
        if result["intro"]["status"] == "ready"
        and result["body"]["status"] != "withheld"
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
