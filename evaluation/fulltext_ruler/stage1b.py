"""Stage 1B commands. The default is the offline plan; network requires explicit scope."""

import argparse
import os
from .stage1.common import RUN, ROOT, read, write
from .stage1.run_files import protect


def test_suite():
    import pytest
    from xml.etree import ElementTree
    from .stage1.run_files import implementation_sha

    file = RUN / "audit/tests.xml"
    file.parent.mkdir(parents=True, exist_ok=True)
    code = pytest.main(
        [
            "-q",
            "-p",
            "no:cacheprovider",
            "--junitxml=" + str(file),
            str(ROOT / "evaluation/fulltext_ruler"),
        ]
    )
    suite = ElementTree.parse(file).getroot().find("testsuite")
    stats = {k: int(suite.get(k, 0)) for k in ("tests", "skipped", "errors", "failures")}
    write(
        RUN / "audit/tests.json",
        stats
        | {
            "passed": stats["tests"] - sum(stats[k] for k in ("skipped", "errors", "failures")),
            "exit_code": int(code),
            "implementation_sha256": implementation_sha(),
        },
    )
    return int(code)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument(
        "action",
        nargs="?",
        default="plan",
        choices=("plan", "verify", "test", "preflight", "dispatch", "evaluate", "report"),
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true")
    p.add_argument("--authorize-paid-stage1b", action="store_true")
    a = p.parse_args(argv)
    online = a.action == "preflight" or (a.action == "dispatch" and a.execute)
    if (
        (online and not a.authorize_paid_stage1b)
        or (a.dry_run and online)
        or (a.execute and a.action != "dispatch")
    ):
        p.error("explicit Stage 1B execution scope required")
    protect()
    from .stage1.bootstrap import environment

    environment()
    if not online:
        from .data import defend_offline

        os.environ["FULLTEXT_SNAPSHOT_OFFLINE"] = "1"
        defend_offline()
    if a.action == "test":
        raise SystemExit(test_suite())
    if a.action == "plan":
        if (RUN / "receipts/budget-ledger.json").exists():
            p.error("active plan is already frozen")
        from .stage1.experiment import plan

        plan()
    elif a.action == "verify":
        from .stage1.verify_run import verify

        res = verify()
        print("verified", res["requests"], "requests;", res["images"], "images", flush=True)
    elif a.action in ("preflight", "dispatch"):
        from .stage1.dispatch import launch

        try:
            result = launch(
                execute=a.execute,
                authorized=a.authorize_paid_stage1b,
                preflight_only=a.action == "preflight",
            )
        except (RuntimeError, ValueError, PermissionError) as error:
            write(
                RUN / "audit/dispatch-stop.json",
                {"action": a.action, "exception": type(error).__name__, "reason": str(error)[:400]},
            )
            raise
        if a.action == "preflight":
            print(
                "server counted", len(result["requests"]), "cap USD", result["total_with_output_caps_usd"]
            )
        elif not a.execute:
            print("dry-run expected USD", result["expected_usd"])
    elif a.action == "evaluate":
        from .stage1.evaluation import evaluate

        evaluate()
    else:
        from .stage1.results import report

        report()


if __name__ == "__main__":
    main()
