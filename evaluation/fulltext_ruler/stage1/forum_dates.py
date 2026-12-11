"""Read only the OpenReview first-public timestamp for cleared, locked target IDs."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
from urllib.parse import urlencode
from .common import OUT, eligible_sources, read, write
from .public_data import fetch


def dates():
    roster = read(OUT / "cohorts.lock.json")["papers"]
    sources = eligible_sources()
    coverage_file = OUT / "private/forum-coverage.json"
    old = read(coverage_file) if coverage_file.is_file() else {}

    def one(p):
        k = p["blind_id"]
        forum = sources[k]["id"]
        if not p["t_clearance"] or not re.fullmatch(r"[\w-]{5,32}", forum):
            raise ValueError("uncleared target forum")
        if k in old and (old[k]["ok"] or len(old[k].get("attempts", [])) == 2):
            return k, old[k]
        hosts = (
            ["api.openreview.net", "api2.openreview.net"]
            if p["edition"] == "ICLR-2023"
            else ["api2.openreview.net", "api.openreview.net"]
        )
        attempts = []
        for host in hosts:
            rel = "private/forum-dates/" + k + "-" + host.split(".")[0] + ".json"
            try:
                url = "https://" + host + "/notes?" + urlencode({"id": forum, "select": "id,odate"})
                data = read(fetch(url, OUT / rel, timeout=16))
                rr = [v for v in data["notes"] if v["id"] == forum]
                if len(rr) != 1:
                    raise ValueError("exact target note not returned")
                t = rr[0].get("odate")
                if type(t) is not int or t <= 0:
                    raise ValueError("no first-public date")
                value = (
                    datetime.fromtimestamp(t / 1000, timezone.utc)
                    .isoformat(timespec="milliseconds")
                    .replace("+00:00", "Z")
                )
                return k, {"ok": True, "odate": value, "source": rel, "attempts": attempts}
            except (OSError, ValueError, KeyError) as exc:
                attempts.append({"host": host, "reason": str(exc)[:120]})
        return k, {"ok": False, "attempts": attempts}

    with ThreadPoolExecutor(3) as ex:
        result = dict(ex.map(one, roster))
    write(coverage_file, result)
    print(
        "OpenReview first-public witnesses",
        sum(r["ok"] for r in result.values()),
        "/",
        len(roster),
        flush=True,
    )
    return result


if __name__ == "__main__":
    dates()
