"""Prepare and verify the PDF model weights used for the pilot."""

import argparse
from pathlib import Path

from .sources import DATA, LOCAL, check_source, read


def prepare(directory, fetch=False):
    for repo, pin in read(DATA / "pilot/pdf-models.json").items():
        target = directory / repo.replace("/", "--")
        missing = [f for f in pin["files"] if not (target / f).is_file()]
        if missing and fetch:
            from huggingface_hub import snapshot_download

            snapshot_download(
                repo, revision=pin["revision"], allow_patterns=missing, local_dir=target
            )
        for name, sha in pin["files"].items():
            path = target / name
            if not path.is_file():
                raise ValueError(
                    "missing pinned PDF model; run python -m pipeline.model_assets or ingest --fetch"
                )
            check_source(path, sha)
    return directory


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, default=LOCAL / "docling-models")
    print(prepare(p.parse_args().directory, fetch=True))
