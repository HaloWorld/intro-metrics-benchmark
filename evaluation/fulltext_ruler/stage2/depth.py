"""Stage 2C CLI. Default is offline status; only explicitly authorized Batch commands can spend."""

import argparse
import re
import subprocess
import sys
from .common import deps, digest

deps()
from .depth_files import path, plan, protect, put, save


def tests():
    run = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "from evaluation.fulltext_ruler.stage2.depth_files import protect; protect(); import unittest; unittest.main(module=None)",
            "evaluation.fulltext_ruler.stage2.test_stage2c",
            "-v",
        ],
        capture_output=True,
        text=True,
    )
    log = run.stdout + run.stderr
    put("tests.log", log.encode())
    m = re.search(r"Ran (\d+) tests?", log)
    ok = bool(m and run.returncode == 0)
    save(
        "tests.json",
        {
            "scope": "all Stage 2C tests including all 157 real request/claim/image bindings",
            "count": int(m[1]) if m else 0,
            "passed": ok,
            "log_sha256": digest(path("tests.log")),
        },
    )
    print(m.group(0) + "; OK" if ok else log, flush=True)
    if not ok:
        sys.exit(1)


def main():
    protect()
    p = argparse.ArgumentParser()
    p.add_argument(
        "action",
        choices=("status", "plan", "tests", "count", "canary", "main", "evaluate", "verify"),
        default="status",
        nargs="?",
    )
    p.add_argument("--authorize-batch", action="store_true")
    a = p.parse_args()
    if a.action == "plan":
        plan()
    elif a.action == "tests":
        tests()
    elif a.action == "count":
        from .depth_dispatch import preflight

        b = preflight(True)
        print("official", b["requests"], b["input_tokens"], b["ceiling_usd"], flush=True)
    elif a.action in ("canary", "main"):
        if not a.authorize_batch:
            p.error("paid Batch authorization flag required")
        from .depth_dispatch import execute

        if not execute(a.action):
            sys.exit(3)
    elif a.action in ("evaluate", "verify"):
        from .depth_results import evaluate, verify

        (evaluate if a.action == "evaluate" else verify)()
    else:
        print(
            {
                s: path(s).is_file()
                for s in ("dry-run.json", "preflight.json", "canary.json", "report.md")
            }
        )


if __name__ == "__main__":
    main()
