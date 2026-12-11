"""Allow the CLI files to be run by path as well as with python -m."""

import sys
from pathlib import Path


def package():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    return "evaluation.revision_pilot"
