"""Stage 2B CLI. Default command is offline status. Only named paid actions can dispatch."""

import argparse
import subprocess
import sys
import re
from .common import deps, digest

deps()
from .review_files import output, protect, save, save_bytes, plan
from . import review_dispatch as dispatch


def tests():
    res = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "from evaluation.fulltext_ruler.stage2.review_files import protect; "
            "protect(); import unittest; unittest.main(module=None)",
            "discover",
            "-s",
            "evaluation/fulltext_ruler/stage2",
            "-t",
            ".",
            "-p",
            "test_*.py",
            "-v",
        ],
        capture_output=True,
        text=True,
    )
    log = res.stdout + res.stderr
    save_bytes("tests.log", log.encode())
    m = re.search(r"Ran (\d+) tests?", log)
    ok = res.returncode == 0 and bool(m)
    save(
        "tests.json",
        {
            "count": int(m[1]) if m else 0,
            "passed": ok,
            "log_sha256": digest(output("tests.log")),
            "scope": "all Stage 2 unit tests including frozen Stage 2B packets",
        },
    )
    print(log if not ok else m.group(0) + "; OK", flush=True)
    if not ok:
        raise SystemExit(1)


def main():
    protect()
    a = argparse.ArgumentParser()
    a.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=(
            "status",
            "plan",
            "tests",
            "count",
            "canary",
            "extend-canary",
            "main",
            "evaluate",
            "verify",
        ),
    )
    a.add_argument("--authorize-batch", action="store_true")
    args = a.parse_args()
    if args.action == "plan":
        plan()
    elif args.action == "tests":
        tests()
    elif args.action == "count":
        v = dispatch.budget(network=True)
        print("server preflight", v["requests"], v["input_tokens"], v["total_ceiling"], flush=True)
    elif args.action in ("canary", "extend-canary", "main"):
        if not args.authorize_batch:
            a.error("paid Batch authorization flag required")
        if not dispatch.execute(args.action):
            raise SystemExit(3)
    elif args.action in ("evaluate", "verify"):
        from .review_results import evaluate, verify

        (evaluate if args.action == "evaluate" else verify)()
    else:
        print(
            {
                n: output(n).is_file()
                for n in ("dry-run.json", "preflight.json", "canary.json", "report.md")
            }
        )


if __name__ == "__main__":
    main()
