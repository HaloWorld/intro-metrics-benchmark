import argparse

from publication_review.storage import dump

from .materials import WORK
from .runner import execute, preflight


def main():
    parser = argparse.ArgumentParser(description="Stage 2A V2 客观核查清单快筛")
    mode = parser.add_mutually_exclusive_group()
    for flag in ("dry-run", "submit", "analyze"):
        mode.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    if args.analyze:
        from .analysis import analyze

        analyze()
    elif args.submit:
        info = execute()
        if info.get("status") == "halted_budget":
            raise SystemExit(f"已熔断。保守预留 US${info['reserve_usd']} 超过 US$10。")
    else:
        try:
            plan, _, _ = preflight()
        except (ValueError, OSError, KeyError) as error:
            dump(
                WORK / "preflight-failure.json",
                {"status": "halted", "error": str(error)},
            )
            raise SystemExit(f"离线核验未通过。{error}") from error
        print((WORK / "dry-run.txt").read_text(), end="")
        if plan["status"] != "ready":
            raise SystemExit(2)
        return
    print(WORK / "report.md")


if __name__ == "__main__":
    main()
