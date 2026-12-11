import argparse

from publication_review.storage import dump

from .protocol import WORK
from .runner import execute, preflight


def main():
    parser = argparse.ArgumentParser(description="V1.5 靶向边界快筛")
    mode = parser.add_mutually_exclusive_group()
    for flag in ("dry-run", "submit", "analyze"):
        mode.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    if args.analyze:
        from .analysis import analyze

        analyze()
    elif args.submit:
        if execute().get("status") == "halted_budget":
            raise SystemExit("预算熔断")
    else:
        try:
            plan, *_ = preflight()
        except (ValueError, KeyError, OSError) as exc:
            dump(
                WORK / "preflight-failure.json",
                {"status": "halted", "reason": str(exc)},
            )
            raise SystemExit(f"核验未通过。{exc}") from exc
        print((WORK / "dry-run.txt").read_text(), end="")
        if plan["status"] != "ready":
            raise SystemExit(2)
        return
    print(WORK / "report.md")


if __name__ == "__main__":
    main()
