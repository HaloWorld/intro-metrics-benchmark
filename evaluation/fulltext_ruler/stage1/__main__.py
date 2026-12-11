import argparse
from .bootstrap import environment


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "action",
        nargs="?",
        default="plan",
        choices=(
            "assets",
            "gate",
            "cohort",
            "metadata",
            "identity",
            "queries",
            "retrieve",
            "freeze",
            "audit",
            "snapshot",
            "replay",
            "plan",
            "dispatch",
            "evaluate",
            "verify",
            "report",
            "test",
        ),
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    ap.add_argument("--authorize-paid-stage1b", action="store_true")
    ap.add_argument("--receipts")
    ap.add_argument("--shard")
    args = ap.parse_args()
    if args.action in ("plan", "dispatch", "test", "verify", "evaluate", "report") and not args.receipts:
        import sys
        from ..stage1b import main as stage1b

        return stage1b(sys.argv[1:])
    if (args.execute or args.authorize_paid_stage1b) and args.action != "dispatch":
        ap.error("explicit execution flags require dispatch")
    environment()
    if args.action in (
        "gate",
        "cohort",
        "queries",
        "identity",
        "plan",
        "evaluate",
        "report",
        "verify",
        "test",
        "replay",
    ) or (args.action == "dispatch" and not args.execute):
        import os
        from ..data import defend_offline

        os.environ["FULLTEXT_SNAPSHOT_OFFLINE"] = "1"
        defend_offline()
    if args.action == "test":
        import pytest
        from xml.etree import ElementTree
        from .common import ROOT, OUT, write

        path = OUT / "audit/tests.xml"
        path.parent.mkdir(parents=True, exist_ok=True)
        code = pytest.main(
            [
                "-q",
                "-p",
                "no:cacheprovider",
                "--junitxml=" + str(path),
                str(ROOT / "evaluation/fulltext_ruler"),
            ]
        )
        suite = ElementTree.parse(path).getroot().find("testsuite")
        fields = {k: int(suite.get(k, 0)) for k in ("tests", "skipped", "errors", "failures")}
        write(
            OUT / "audit/tests.json",
            fields
            | {
                "passed": fields["tests"] - sum(fields[k] for k in ("skipped", "errors", "failures")),
                "exit_code": int(code),
            },
        )
        raise SystemExit(code)
    if args.action in ("assets", "gate", "cohort"):
        from . import cohorts

        getattr(cohorts, args.action)()
    elif args.action in ("metadata", "identity", "queries", "retrieve", "freeze"):
        from . import literature

        if args.action == "identity":
            literature.identity(args.shard)
        else:
            getattr(literature, args.action)()
    elif args.action in ("audit", "snapshot", "replay"):
        from . import literature_audit

        getattr(literature_audit, args.action)()
    elif args.action == "dispatch":
        from .dispatch import launch

        result = launch(execute=args.execute, authorized=args.authorize_paid_stage1b)
        if not args.execute:
            print(
                "Dry run. Expected USD", result["expected_usd"], "conservative USD", result["upper_usd"]
            )
    elif args.action == "plan":
        from .experiment import plan

        plan()
    elif args.action == "evaluate":
        from .evaluation import evaluate

        evaluate(args.receipts)
    elif args.action == "verify":
        from .verify import verify

        verify()
    else:
        from .report import report

        report()


if __name__ == "__main__":
    main()
