"""Independently retrieve version-1 records for the gap between a dated release and the cutoff."""

import sqlite3
from .common import DATES, deps, save
from .history import historical_texts
from .index import aid_upper, register_versions
from .priors import official_atoms
from ..retrieval import instant


def restore(edition, network):
    deps()
    hist, manifest = historical_texts(edition)
    if not hist:
        raise ValueError("archived edition proof required")
    reg = register_versions()
    db = sqlite3.connect("file:" + str(reg) + "?mode=ro", uri=True)
    db.execute("ATTACH DATABASE ? AS h", (str(hist.path),))
    stop = instant(DATES[edition])
    missing = {
        k
        for (k,) in db.execute(
            """SELECT r.id FROM v1 r LEFT JOIN h.historical s ON s.id=r.id AND s.edition=?
                     WHERE r.public_upper<? AND s.id IS NULL""",
            (edition, int(stop.timestamp())),
        )
    }
    db.close()
    hist.db.close()
    save(
        "index/gap-request-" + edition + ".json",
        {
            "archive_sha256": manifest["releases"][edition]["zip_sha256"],
            "cutoff": DATES[edition],
            "ids": sorted(missing),
        },
    )
    docs, errors = official_atoms(missing, network, sizes=(180, 45)) if missing else ({}, {})
    verified = {
        k: r
        for k, r in docs.items()
        if instant(r["published"]) and instant(r["published"]) < aid_upper(k) < stop
    }
    save(
        "index/gap-proof-" + edition + ".json",
        {
            "archive_sha256": manifest["releases"][edition]["zip_sha256"],
            "requested": len(missing),
            "verified": verified,
            "errors": errors,
            "unverified": sorted(missing - verified.keys()),
        },
    )
    print(edition, "historical gap", len(missing), "official v1 restored", len(verified), flush=True)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("edition", choices=DATES)
    p.add_argument("--public-network", action="store_true")
    args = p.parse_args()
    restore(args.edition, args.public_network)
