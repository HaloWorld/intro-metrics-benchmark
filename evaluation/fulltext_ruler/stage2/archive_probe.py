"""Look up public, immutable historic arXiv data releases; no target metadata or API key."""

import json
from urllib.request import Request, urlopen
from .common import save


def probe():
    log = []
    for number in (90, 190, 200, 95, 201):
        for rpc in ("GetDataset", "ListDatasetFiles"):
            data = {
                "ownerSlug": "Cornell-University",
                "datasetSlug": "arxiv",
                "datasetVersionNumber": number,
            }
            url = "https://api.kaggle.com/v1/datasets.DatasetApiService/" + rpc
            try:
                req = Request(
                    url,
                    json.dumps(data).encode(),
                    {"Content-Type": "application/json", "User-Agent": "research-archive-verifier/1"},
                )
                with urlopen(req, timeout=15) as resp:
                    raw = resp.read(2_000_000)
                obj = json.loads(raw)
                save(f"public/kaggle-{rpc}-{number}.json", obj)
                log.append([number, rpc, list(obj)[:5], obj.get("lastUpdated")])
            except (OSError, ValueError) as exc:
                log.append([number, rpc, str(exc)[:100]])
    save("public/archive-probe.json", log)
    print(log)


if __name__ == "__main__":
    probe()
