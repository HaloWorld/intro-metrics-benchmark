"""Download version-pinned public files and verify their dated official file listings."""

import json
import sqlite3
from urllib.request import Request, urlopen
import zipfile

from .common import DATES, digest, output, read, save
from .index import allowed

VERSIONS = {"ICLR-2023": 96, "ICLR-2025": 199}
NAME = "arxiv-metadata-oai-snapshot.json"


def fetch():
    for edition, number in VERSIONS.items():
        rpc = "https://api.kaggle.com/v1/datasets.DatasetApiService/ListDatasetFiles"
        data = {
            "ownerSlug": "Cornell-University",
            "datasetSlug": "arxiv",
            "datasetVersionNumber": number,
        }
        req = Request(rpc, json.dumps(data).encode(), {"Content-Type": "application/json"})
        with urlopen(req, timeout=30) as f:
            obj = json.load(f)
        meta = next(x for x in obj["datasetFiles"] if x["name"] == NAME)
        if meta["creationDate"] >= DATES[edition]:
            raise ValueError("source did not exist before cutoff")
        save(f"public/archive-{number}.json", {"request": data, "file": meta, "endpoint": rpc})
        p = output(f"public/archive-{number}.zip")
        url = f"https://api.kaggle.com/v1/datasets/download/Cornell-University/arxiv?datasetVersionNumber={number}"
        if not p.exists():
            from .ranges import download

            temp = download(url, p)
            with zipfile.ZipFile(temp) as z:
                if z.getinfo(NAME).file_size != int(meta["totalBytes"]):
                    raise ValueError("archive does not match versioned file")
            temp.replace(p)
        print(edition, number, meta["creationDate"], p.stat().st_size, flush=True)


def prepare(only=None):
    suffix = "-" + only if only else ""
    path = output("public/historical" + suffix + ".building.sqlite")
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute(
        "CREATE TABLE historical(edition TEXT,id TEXT,title TEXT,abstract TEXT,categories TEXT,PRIMARY KEY(edition,id)) WITHOUT ROWID"
    )
    manifest = {}
    insert_sql = """INSERT INTO historical VALUES(?,?,?,?,?) ON CONFLICT(edition,id) DO UPDATE SET
        title='',abstract='',categories='[conflicting]' WHERE historical.title!=excluded.title
        OR historical.abstract!=excluded.abstract OR historical.categories!=excluded.categories"""
    for edition, number in VERSIONS.items():
        if only and edition != only:
            continue
        meta = read(output(f"public/archive-{number}.json"))["file"]
        p = output(f"public/archive-{number}.zip")
        if meta["creationDate"] >= DATES[edition]:
            raise ValueError("future archive")
        n = 0
        used = 0
        buf = []
        with zipfile.ZipFile(p) as z:
            member = z.getinfo(NAME)
            if member.file_size != int(meta["totalBytes"]):
                raise ValueError("different file length")
            with z.open(member) as f:
                for line in f:
                    row = json.loads(line)
                    n += 1
                    # Even records in other fields get a minimal marker for as-of category accounting.
                    inscope = allowed(row["categories"])
                    if inscope and (not row["abstract"].strip() or not row["title"].strip()):
                        continue
                    buf.append(
                        (
                            edition,
                            row["id"],
                            row["title"] if inscope else "",
                            row["abstract"] if inscope else "",
                            row["categories"],
                        )
                    )
                    used += inscope
                    if len(buf) >= 5000:
                        con.executemany(insert_sql, buf)
                        buf = []
            con.executemany(insert_sql, buf)
        con.commit()
        manifest[edition] = {
            "version": number,
            "creation_date": meta["creationDate"],
            "zip_sha256": digest(p),
            "uncompressed_bytes": member.file_size,
            "verified_crc32": format(member.CRC, "08x"),
            "rows": n,
            "in_scope": used,
            "conflicting_ids": con.execute(
                "SELECT count(*) FROM historical WHERE edition=? AND categories='[conflicting]'",
                (edition,),
            ).fetchone()[0],
        }
        print("verified historical", edition, n, used, flush=True)
    con.close()
    final = output("public/historical" + suffix + ".sqlite")
    path.replace(final)
    save(
        "public/history-manifest" + suffix + ".json",
        {"verified": True, "releases": manifest, "sha256": digest(final)},
    )


if __name__ == "__main__":
    fetch()
    for edition in VERSIONS:
        prepare(edition)
