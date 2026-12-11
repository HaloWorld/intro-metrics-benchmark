import argparse
from pathlib import Path

from .cohorts import WORK
from .runner import execute, stage0


def main():
    parser = argparse.ArgumentParser(description="冻结 V1 引言评分可靠性体检")
    parser.add_argument("--work", type=Path, default=WORK)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--dry-run",
        action="store_true",
        help="只检查语料、封存清单并输出熔断决定（默认）",
    )
    action.add_argument(
        "--submit", action="store_true", help="先核准三项门槛，再分步执行并收齐 Batch"
    )
    action.add_argument(
        "--analyze", action="store_true", help="从本批已保存的回执离线重建报告"
    )
    args = parser.parse_args()
    if args.analyze:
        from .report import analyze

        analyze(args.work)
    elif args.submit:
        state = execute(args.work)
        if state.get("status") == "halted":
            print("\n".join(state["reasons"]))
    else:
        result = stage0(args.work)
        print(
            (args.work / "dry-run.txt").read_text()
            if not result["fingerprint_errors"]
            else (args.work / "stage0.md").read_text()
        )
    print(args.work / "report.md")


if __name__ == "__main__":
    main()
