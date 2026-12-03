"""Fetch the two model snapshots used by the PDF route."""

import argparse
from pathlib import Path

from .sources import LOCAL

MODELS = {
    "docling-project/docling-layout-heron": (
        "8f39ad3c0b4c58e9c2d2c84a38465abf757272d8",
        ["config.json", "preprocessor_config.json", "model.safetensors"],
    ),
    "docling-project/docling-models": (
        "fc0f2d45e2218ea24bce5045f58a389aed16dc23",
        [
            "config.json",
            "model_artifacts/tableformer/accurate/tm_config.json",
            "model_artifacts/tableformer/accurate/tableformer_accurate.safetensors",
        ],
    ),
}


def prepare(directory, fetch=False):
    for repo, (revision, files) in MODELS.items():
        target = directory / repo.replace("/", "--")
        if fetch and not all((target / f).is_file() for f in files):
            from huggingface_hub import snapshot_download

            snapshot_download(
                repo, revision=revision, allow_patterns=files, local_dir=target
            )
        if not target.is_dir():
            raise FileNotFoundError(
                f"missing model directory {target}; run ingest --fetch"
            )
    return directory


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, default=LOCAL / "docling-models")
    print(prepare(p.parse_args().directory, fetch=True))
