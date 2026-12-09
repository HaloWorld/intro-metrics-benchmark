"""Rebuild all three formal editions in an empty directory from Git-tracked files, with Python networking disabled."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from files import ROOT, checked, file_hash

ED = ("iclr-2026", "neurips-2021", "iclr-2027")
BASE = Path("reports/reviewer_criteria/formal")
EXPANSION = BASE / "iclr-2027/v1-512"
COMMANDS = [
    ("verify_editions.py",),
    ("program_snapshot.py",),
    ("formal.py", "freeze"),
    *(("formal.py", "register", ed) for ed in (*ED, "neurips-2026")),
    *(("evaluation.py", ed) for ed in ED[:2]),
    ("diagnose.py", "pairs"),
    ("diagnose.py", "verify"),
    ("formal_audit.py",),
    *(("formal_report.py", ed) for ed in ED[:2]),
    ("seal2027.py", "verify"),
    ("expand2027.py", "register"),
    ("seal2027_512.py", "verify"),
    ("formal_report.py", "iclr-2027"),
    ("formal_report.py", "summary"),
    *(("verify_transport.py", ed) for ed in ED),
]
OUTPUTS = [
    BASE / "report.md",
    *(
        BASE / ed / f
        for ed in ED[:2]
        for f in ("paper_results.jsonl.gz", "results.json", "report.md")
    ),
    *(BASE / ED[0] / f for f in ("pair_diagnosis.json", "scope_audit.json")),
    *(
        BASE / ED[2] / f
        for f in ("predictions.jsonl.gz", "sealed-package.json", "timestamp.json")
    ),
    *(BASE / ed / "transport_audit.json" for ed in ED),
    *(
        EXPANSION / f
        for f in (
            "lock.json",
            "roster-512.jsonl.gz",
            "predictions.jsonl.gz",
            "transport_audit.json",
            "sealed-package.json",
            "timestamp.json",
            "report.md",
        )
    ),
]


def run():
    with TemporaryDirectory(prefix="paired-intro-offline-") as td:
        tmp = Path(td).resolve()
        paths = (
            subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"])
            .decode()
            .split("\x00")
        )
        for rel in filter(None, paths):
            p = ROOT / rel
            if p.is_file():
                q = tmp / rel
                q.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, q)
        for rel in OUTPUTS:
            (tmp / rel).unlink(missing_ok=True)
        guard = tmp / "offline-python"
        guard.mkdir()
        (guard / "sitecustomize.py").write_text(
            "import socket\ndef blocked(*a,**kw): raise RuntimeError('offline verification forbids network')\nsocket.socket.connect=blocked\nsocket.socket.connect_ex=blocked\nsocket.getaddrinfo=blocked\n"
        )
        env = dict(os.environ, PYTHONPATH=str(guard), PYTHONDONTWRITEBYTECODE="1")
        for script, *args in COMMANDS:
            subprocess.run(
                [
                    sys.executable,
                    str(tmp / "scripts/reviewer_criteria" / script),
                    *args,
                ],
                cwd=tmp,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )
        for rel in OUTPUTS:
            checked(tmp / rel, file_hash(ROOT / rel))
    print(
        f"Offline rebuild matched {len(OUTPUTS)} generated files; no local caches, credentials or model calls needed."
    )


if __name__ == "__main__":
    run()
