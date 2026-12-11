"""Load the pinned historical reader from Git and preinstalled local wheels."""

import atexit
import ast
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[3]
PIN = "0ebddfff3cdc42513940292b0dc1047b8e465ecf"
PRODUCT = "209e18aebb02586d99e1a9c7d763c84d5c2d5ab3"
_ALLOWED = (
    "PIL",
    "pymupdf",
    "bs4",
    "soupsieve",
    "pyarrow",
    "scipy",
    "yaml",
    "dateutil",
    "typing_extensions",
    "requests",
    "urllib3",
    "certifi",
    "charset_normalizer",
    "idna",
    "jsonschema",
    "referencing",
    "attrs",
    "rpds",
    "jsonschema_specifications",
    "rapidfuzz",
    "six",
    "pypdfium2",
    "pandas",
    "tabulate",
    "regex",
    "tqdm",
)
_TEMP = None


def environment():
    for p in ("local/reliability-audit-v1/deps", "local/history-expand/h5lib"):
        path = str(ROOT / p)
        if path not in sys.path:
            sys.path.append(path)
    cache = Path(os.environ.get("UV_CACHE_DIR", Path.home() / ".cache/uv")) / "archive-v0"
    import importlib.util

    for mod in _ALLOWED:
        if importlib.util.find_spec(mod):
            continue
        for p in sorted(list(cache.glob("*/" + mod)) + list(cache.glob("*/" + mod + ".py"))):
            binaries = list(p.glob("*.cpython-*.so"))
            if binaries and not any(sys.implementation.cache_tag in f.name for f in binaries):
                continue
            sys.path.append(str(p.parent))
            break
    historical()


def historical():
    global _TEMP
    if _TEMP is None:
        _TEMP = tempfile.TemporaryDirectory(prefix="fulltext-historical-gate-")
        atexit.register(_TEMP.cleanup)
        # Only source code is exported. Historical data, settings, .env and sealed
        # manifests are never extracted or used by this package.
        out = subprocess.check_output(["git", "archive", PIN, "scripts"], cwd=ROOT)
        with tarfile.open(fileobj=io.BytesIO(out), mode="r:") as tar:
            for f in tar:
                if f.isfile() and f.name.endswith(".py"):
                    tar.extract(f, _TEMP.name, filter="data")
        product = subprocess.check_output(
            ["git", "archive", PRODUCT, ":(glob)publication_review/*.py"], cwd=ROOT
        )
        with tarfile.open(fileobj=io.BytesIO(product), mode="r:") as tar:
            tar.extractall(_TEMP.name, filter="data")
        # The Batch client and the historical source-parser fixture need no standards.
        # Export just their immutable Python dependencies, avoiding package initializers
        # that would load the live rubric or its JSON files.
        package = Path(_TEMP.name) / "publication_review"
        (package / "__init__.py").write_text("")
        for module, needed, imports in (
            ("model", {"sha", "canonical", "TYPES"}, "import hashlib, json"),
            (
                "reader",
                {"BATCH_LONG", "SYNC", "SYNC_LONG"},
                "from . import batch\nfrom .batch import ModelRates",
            ),
        ):
            file = package / (module + ".py")
            source = file.read_text()
            defs = []
            for node in ast.parse(source).body:
                name = node.name if isinstance(node, ast.FunctionDef) else None
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                    name = node.targets[0].id
                if name in needed:
                    defs.append(ast.get_source_segment(source, node))
            if len(defs) != len(needed):
                raise ValueError("missing pinned source or pricing definition")
            file.write_text(imports + "\n" + "\n\n".join(defs) + "\n")
        rubric = "reports/reviewer_criteria/historical_pilot3/rubric.md"
        path = Path(_TEMP.name) / rubric
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.check_output(["git", "show", PIN + ":" + rubric], cwd=ROOT))
        sys.path.append(str(Path(_TEMP.name) / "scripts/reviewer_criteria"))
        sys.path.insert(0, _TEMP.name)
    return Path(_TEMP.name)
