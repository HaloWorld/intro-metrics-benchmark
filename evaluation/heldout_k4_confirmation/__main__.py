import argparse

from .protocol import WORK, preflight


def main():
    parser = argparse.ArgumentParser(description="冻结 V1 留出验收")
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("dry-run", "submit", "analyze"):
        mode.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        plan, *_ = preflight()
        print((WORK / "dry-run.txt").read_text(), end="")
        if plan["status"] != "ready":
            raise SystemExit(2)
    elif args.submit:
        from .runner import execute

        execute()
        print(WORK / "report.md")
    else:
        from .analysis import analyze

        analyze()
        print(WORK / "report.md")


if __name__ == "__main__":
    main()
