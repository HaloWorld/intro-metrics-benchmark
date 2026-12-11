"""Restore provable pre-cutoff revisions from a dated, version-pinned public archive."""

import sqlite3
from .common import OUT, read


class HistoricalTexts:
    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True)

    def lookup(self, edition, aid):
        row = self.db.execute(
            "SELECT title,abstract,categories FROM historical WHERE edition=? AND id=?", (edition, aid)
        ).fetchone()
        return (
            dict(zip(("title", "abstract", "categories"), row))
            if row and row[2] != "[conflicting]"
            else None
        )


def historical_texts(edition=None):
    suffix = (
        "-" + edition
        if edition and (OUT / ("public/history-manifest-" + edition + ".json")).exists()
        else ""
    )
    manifest = OUT / ("public/history-manifest" + suffix + ".json")
    if manifest.is_file():
        obj = read(manifest)
        if obj.get("verified"):
            from .common import digest

            path = OUT / ("public/historical" + suffix + ".sqlite")
            if digest(path) != obj["sha256"]:
                raise ValueError("historical text archive hash mismatch")
            return HistoricalTexts(path), obj
    return None, {
        "dated_bulk_available": False,
        "restoration": "pinned Stage 1A official v1 Atom cache",
    }
