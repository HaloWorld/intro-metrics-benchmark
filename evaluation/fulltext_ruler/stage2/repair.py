"""Recover official metadata from pinned abstract pages when grouped Atom queries fail."""

from .abstract_page import records
from .common import OLD, OUT, deps, read, save
from .priors import acquire, official_atoms, recall_ids


def repair():
    wanted = recall_ids(read(OUT / "bm25-top30.json"), read(OLD / "private/earliest.json"))
    cached, _ = official_atoms(wanted, False)
    missing = sorted(wanted - cached.keys())
    log = {}
    for aid in missing:
        name = "public/abs-v1/" + aid + "v1.html"
        try:
            path = acquire("https://arxiv.org/abs/" + aid + "v1", name, network=True, cap=3000000)
            proven = next((r for r in records(path) if r["id"] == aid), None)
            log[aid] = (
                "official v1 title, abstract and displayed version verified"
                if proven
                else "v1 page evidence incomplete"
            )
        except (OSError, ValueError) as exc:
            log[aid] = str(exc)[:150]
        save("public/abstract-page-recovery.json", log)
    print(
        "alternative official endpoint",
        len(missing),
        "verified",
        sum(v.startswith("official") for v in log.values()),
        flush=True,
    )


if __name__ == "__main__":
    deps()
    repair()
