"""Audit boundary for the report process. A whitelist is easier to audit than exclusions."""

from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "local/eda-report"
DEPS = ROOT / "local/reliability-audit-v1/deps"
V1 = "local/reliability-audit-v1/"
V2 = "local/rubric-v2-stage2a/"
CASE_NOTES = "local/archive-research-pr1/inputs/eda-case-notes.json"
FILES = {
    CASE_NOTES,
    *(V1 + s + ".json" for s in ("papers", "step1-results", "step2-results", "claim-review")),
    *(V2 + s + ".json" for s in ("papers", "results", "summary", "v1")),
    *(
        V1 + "groups/" + g + "/receipts.json"
        for g in ("screen-r1", "screen-r2", "screen-r3", "ccf_dev-r1", "ccf_dev-r2")
    ),
    *(V2 + "groups/v2-" + r + "/receipts.json" for r in ("r1", "r2")),
    "local/history-text-v2/release/early-reviews.jsonl.gz",
    "local/sol-v2-study-release/screen-human.jsonl.gz",
    "evaluation/calibration/grades.json.gz",
    "evaluation/rubric_v2_pilot/checklist.json",
    "local/archive-research-pr1/inputs/eda-repeat-summary.json",
}
SOURCE = {ROOT / p for p in FILES}


def allowed(path, write=False):
    if path.is_relative_to(OUT):
        return True
    if write:
        return False
    if path.is_relative_to(ROOT / "local"):
        return path.is_relative_to(DEPS) or path in SOURCE
    if path.is_relative_to(ROOT):
        return (
            path in SOURCE
            or path.is_relative_to(ROOT / "evaluation/eda_report")
            or path.is_relative_to(ROOT / ".venv")
            or path == ROOT / "evaluation/__init__.py"
        )
    return True  # Read-only interpreter, loader and operating system resources.


def install():
    opened = set()

    def audit(event, args):
        if event in (
            "socket.__new__",
            "socket.connect",
            "socket.getaddrinfo",
            "socket.bind",
            "socket.sendto",
            "socket.sendmsg",
            "subprocess.Popen",
            "os.system",
            "os.posix_spawn",
            "os.exec",
        ):
            raise PermissionError("离线报告禁止联网及启动外部进程")
        if event != "open" or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        path = Path(os.fsdecode(args[0])).resolve()
        write = bool(args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if not allowed(path, write):
            raise PermissionError("报告输入／输出越界")
        if path in SOURCE:
            opened.add(str(path.relative_to(ROOT)))

    sys.addaudithook(audit)
    return opened
