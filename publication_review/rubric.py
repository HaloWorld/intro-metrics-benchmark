"""Use the existing frozen V1 rubric and acceptance checks, also used by the benchmark."""

import sys
from importlib import import_module

from scripts.reviewer_criteria.files import ROOT


def _frozen_modules():
    # The original command-line scripts import siblings by their top-level names.
    directory = str(ROOT / "scripts/reviewer_criteria")
    sys.path.insert(0, directory)
    try:
        return import_module("formal").EVIDENCE_SCOPE, import_module("pilot3")
    finally:
        sys.path.remove(directory)


SAFE, pilot3 = _frozen_modules()
