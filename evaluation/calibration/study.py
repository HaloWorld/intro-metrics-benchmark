"""Build author reference profiles from locked local archives and the 120 dev introductions.

Run as a script with --help. Only 'submit-dev' can create a paid job. Raw answers
and local paper keys stay in the study cache, outside the product release.
"""

import argparse
import gzip
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from decimal import Decimal
from pathlib import Path

DIMENSIONS = ("advance", "mechanism", "support", "leverage")
RANKS = ("A", "B", "C", "outside")
MANIFEST = "9b8d7e4a3a8bce88c1b3001bef02d7c8dc506d2f4ddb42c9631fb029bced2539"
FROZEN_REQUESTS = "3fbfd28df942376afbb088412621a4f617e1fb7462ffb542a7bc9181ffc5c25d"
MODEL = "gpt-6.2-sol"
# Inclusive physical line numbers in the hash-locked TXT, identified before scoring.
# These are bylines, grant/contact footnotes, running venue headers or split URLs.
OMIT = {
    "A07-2023": (26, 26),
    "B05-2024": (24, 28),
    "B07-2023": (23, 24),
    "B08-2023": (21, 22),
    "C02-2025": (6, 11),
    "C03-2023": (23, 25),
    "C04-2023": (20, 24),
    "C10-2024": (19, 24),
    "O01-2024": (15, 28),
    "O03-2025": (20, 20),
    "O07-2024": (51, 52),
    "O07-2025": (28, 30),
    "O09-2023": (40, 41),
    "O10-2023": (21, 26),
}
STYLE = {
    "accepted": ("顶会录用均值", "#527199", "7 3", True),
    "rejected": ("顶会拒稿均值", "#966144", "2 3", True),
    "A": ("CCF-A", "#8656a4", "9 3", False),
    "B": ("CCF-B", "#687d32", "4 3", False),
    "C": ("CCF-C", "#b24d68", "9 3 2 3", False),
    "outside": ("目录外", "#516f77", "1 4", False),
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def lock_read(path, expected):
    raw = path.read_bytes()
    if digest(raw) != expected:
        raise ValueError("Registered source changed: " + path.name)
    return raw


def records(raw):
    return [json.loads(line) for line in gzip.decompress(raw).splitlines() if line]


URL = re.compile(
    r"(?i)(?:https?://|www\.|(?<![\w.])(?:[\w-]+\.)+"
    r"(?:org|com|edu|net|io|ai|co|dev|ac\.[a-z]{2}|cn|uk|de|fr)(?=/|\b))"
    r'[^\s<>{}\[\]"\\。，、；：！？（）“”‘’「」『』《》【】…]*'
)


def normalized_urls(text):
    return re.sub(r"(?i)(https?)\s*:\s*/\s*/\s*", r"\1://", text)


def mask(text):
    def hide(m):
        clean = m[0].rstrip(".,;:!?)")
        return "[URL]" + m[0][len(clean) :]

    return URL.sub(hide, normalized_urls(text))


def anonymize(row, raw):

    lines = raw.decode().splitlines()
    if lines[0].strip() != row["heading"].strip():
        raise ValueError("Introduction heading mismatch: " + row["id"])
    start, end = OMIT.get(row["id"], (0, 0))
    body = "\n".join(
        line for i, line in enumerate(lines, 1) if i > 1 and not start <= i <= end
    )
    if row["id"] == "A03-2025":
        body = body.replace("https://gitlab.inria.fr/\nroberdam/kummer-line", "[URL]")
    body = unicodedata.normalize("NFKC", body)
    body = re.sub(r"(?<=\w)[\u00ad-]\n(?=[a-z])", "", body).replace("\u00ad", "")
    body = re.sub(r"\s+", " ", body).strip()
    body = mask(body)
    names = [re.sub(r"\s+\d{4}$", "", s) for s in row["authors"]]
    for name in [row["title"], *names]:
        if len(name) > 2:
            body = re.sub(
                re.escape(unicodedata.normalize("NFKC", name)),
                "[redacted]",
                body,
                flags=re.IGNORECASE,
            )
    if re.search(
        r"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}|https?://|www\.|orcid\.org|under review|copyright ©|corresponding author",
        body,
    ):
        raise ValueError("Identity or venue marker persists: " + row["id"])
    return body


def dev_papers(project):
    root = project / "data/benchmark"
    rows = [json.loads(x) for x in lock_read(root / "dev.jsonl", MANIFEST).splitlines()]
    if (
        Counter(r["rank"] for r in rows) != {k: 30 for k in RANKS}
        or len({r["id"] for r in rows}) != 120
    ):
        raise ValueError("Unexpected dev roster")
    for row in rows:
        key = row["id"]
        if (
            row["split"] != "dev"
            or row["year"] not in (2023, 2024, 2025)
            or not re.fullmatch(r"[ABCO]\d{2}-202[345]", key)
            or row["txt"] != "dev/" + key + ".txt"
        ):
            raise ValueError("Outside registered dev scope")
        text = anonymize(
            row, lock_read(root / "dev" / (key + ".txt"), row["txt_sha256"])
        )
        yield (
            {
                "blind_id": digest(text.encode()),
                "edition": "anonymous-dev",
                "introduction": text,
            },
            row["rank"],
        )


def history(root):
    folder = root / "reports/reviewer_criteria/sol_v2_history"
    pool = folder.parent / "history_text_pool"
    manifest = json.loads((pool / "manifest.json").read_bytes())
    groups = {"accepted": [], "rejected": []}
    seen = set()
    costs = []
    for role in ("screen", "confirmation"):
        lock = json.loads((folder / (role + "-read-lock.json")).read_bytes())["files"]
        predlock = json.loads((folder / (role + "-prediction-lock.json")).read_bytes())[
            "files"
        ]

        def rows(directory, name, registry):
            return records(lock_read(directory / name, registry[name]))

        roster = {
            r["blind_id"]: r for r in rows(pool, role + ".jsonl.gz", manifest["files"])
        }
        answers = {
            r["blind_id"]: r
            for r in rows(folder, role + "-read.jsonl.gz", lock)
            if r["mode"] == "numbered"
        }
        usage = {
            r["blind_id"]: r
            for r in rows(folder, role + "-read-usage.jsonl.gz", lock)
            if r["mode"] == "numbered"
        }
        for pred in rows(folder, role + "-predictions.jsonl.gz", predlock):
            key = pred["blind_id"]
            st = pred["arms"]["numbered"]
            u = usage[key]
            if (
                key in seen
                or roster[key]["edition"] != pred["edition"]
                or u["model"] != MODEL
                or u["route"] != "Batch"
                or u["fingerprint"] != answers[key]["fingerprint"]
            ):
                raise ValueError("Unbound historical grade")
            seen.add(key)
            costs.append(Decimal(u["cost_usd"]))
            if st["score"] is None:
                continue
            a = answers[key]["answer"]
            dims = [a["judgments"][k]["level"] for k in DIMENSIONS]
            if (
                not st["technical"]
                or st["recognized"]
                or st["unusable"]
                or sum(dims) != st["score"]
            ):
                raise ValueError("Invalid archived numbered grade")
            tier = roster[key]["tier"]
            if tier not in ("Poster", "Oral", "Spotlight", "Reject"):
                raise ValueError("Unknown tier")
            groups["rejected" if tier == "Reject" else "accepted"].append(dims)
    if [len(groups[k]) for k in ("accepted", "rejected")] != [254, 78]:
        raise ValueError("Historical denominator changed")
    return groups, sum(costs) / len(costs) * 120


def profile(key, values, note):
    label, color, dash, on = STYLE[key]
    n = len(values)
    if not n or any(
        len(v) != 4 or any(not 0 <= x <= 4 or 2 * x != int(2 * x) for x in v)
        for v in values
    ):
        raise ValueError("Invalid reference grades")
    totals = sorted(map(sum, values))
    hist = Counter(totals)
    return {
        "id": key,
        "label": label,
        "model": MODEL,
        "n": n,
        "total_mean": round(sum(totals) / n, 6),
        "dims": [round(sum(v[i] for v in values) / n, 6) for i in range(4)],
        "color": color,
        "dash": dash,
        "default_on": on,
        "source_note": note,
        "total_histogram": [hist[i / 2] for i in range(33)],
        "total_quantiles": {
            str(q): totals[math.ceil(q * n / 100) - 1] for q in (10, 25, 50, 75, 90)
        },
    }


def measured_profiles(groups):
    rows = []
    for key in ("accepted", "rejected", *RANKS):
        if key in RANKS:
            note = f"2023–2025 年开发集已发表论文引言；本档送评 30 篇，有效 {len(groups[key])} 篇。"
        else:
            note = (
                "ICLR、NeurIPS 历史匿名初稿；筛查与独立复核中具有有效引言四项分的"
                + ("录用稿。" if key == "accepted" else "拒稿。")
            )
        rows.append(profile(key, groups[key], note))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("plan", "submit-dev", "aggregate"))
    ap.add_argument(
        "--research-root",
        type=Path,
        required=True,
        help="Local archived research checkout (c5cece92e2dd or descendant)",
    )
    ap.add_argument("--project", type=Path, default=Path(__file__).resolve().parent)
    ap.add_argument(
        "--cache", type=Path, required=True, help="Private local study cache"
    )
    ap.add_argument(
        "--env-file", type=Path, help="Root .env, needed only for submit-dev"
    )
    ap.add_argument(
        "--output", type=Path, help="Output reference_profiles.json for aggregate"
    )
    ap.add_argument(
        "--export-grades",
        type=Path,
        help="Export anonymous scores and aggregate provenance for offline verification",
    )
    args = ap.parse_args()
    sys.path.insert(0, str(args.research_root.resolve()))
    from scripts.reviewer_criteria.files import dump

    from scripts.reviewer_criteria import clean_batch, clean_gate, strong_gate, v2_api

    v2_api.DOTENV = args.env_file or args.project / ".env"
    group, expected = history(args.research_root)
    dev = list(dev_papers(args.project))
    jobs = [clean_gate.item(r, "numbered") for r, _ in dev]
    assert len({q["custom_id"] for q in jobs}) == 120
    for q in jobs:
        assert q["body"]["model"] == MODEL and q["body"]["reasoning"] == {
            "effort": "medium"
        }
        assert list(json.loads(q["body"]["input"][1]["content"])) == ["introduction"]
    fingerprint = digest(b"\n".join(v2_api._json(q).encode() for q in jobs))
    if fingerprint != FROZEN_REQUESTS:
        raise ValueError(
            "Frozen dev requests changed; check the research checkout and dev snapshot"
        )
    state = args.cache / "measured.json"
    if args.action == "plan":
        print(
            f"120 dev introductions; historical groups 254/78; estimated USD {expected:.4f}; input {fingerprint}"
        )
        return
    if args.action == "submit-dev":
        if state.is_file():
            if json.loads(state.read_bytes())["request_digest"] != fingerprint:
                raise ValueError("Different cached study")
        else:
            rs = clean_batch.run(jobs, args.cache / "transport")
            dump(state, {"request_digest": fingerprint, "responses": rs})
        return
    if not args.output:
        ap.error("aggregate requires --output")
    results = json.loads(state.read_bytes())
    rs = results["responses"]
    if results["request_digest"] != fingerprint or set(rs) != {
        q["custom_id"] for q in jobs
    }:
        raise ValueError("Unmatched results")
    groups = {rank: [] for rank in RANKS}
    statuses = {k: Counter() for k in RANKS}
    cost = Decimal(0)
    tokens = Counter()
    for (paper, rank), q in zip(dev, jobs):
        receipt = rs[q["custom_id"]]
        if receipt["fingerprint"] != q["custom_id"]:
            raise ValueError("Mismatched Batch receipt")
        a = receipt["answer"]
        if (
            receipt["usage"] is None
            or receipt["model"] != MODEL
            or receipt["route"] != "Batch"
        ):
            raise ValueError("Missing verified usage")
        cost += clean_batch.BATCH.cost(receipt["usage"])
        tokens.update(receipt["usage"])
        if receipt["status"] != "completed" or not a:
            reason = "invalid_response"
        elif a["recognized"]:
            reason = "recognized"
        elif a["unusable"]:
            reason = "unusable"
        else:
            _, j = strong_gate.numbered_judgment(paper["introduction"], a)
            if (
                j["format_ok"]
                and j["quote_ok"]
                and j["indices_ok"]
                and j["score"] is not None
            ):
                values = [a["judgments"][k]["level"] for k in DIMENSIONS]
                if sum(values) != j["score"]:
                    raise ValueError("Grade mismatch")
                groups[rank].append(values)
                reason = "valid"
            else:
                reason = "invalid_evidence"
        statuses[rank][reason] += 1
    all_groups = {**group, **groups}
    profiles = measured_profiles(all_groups)
    obj = {
        "dimension_order": list(DIMENSIONS),
        "profiles": profiles,
        "historical_measurement": {
            "reader": "numbered",
            "model": MODEL,
            "reasoning": "medium",
            "route": "Batch",
            "valid": 332,
            "archive_locks": {
                f"{role}-{phase}-lock.json": digest(
                    (
                        args.research_root
                        / "reports/reviewer_criteria/sol_v2_history"
                        / f"{role}-{phase}-lock.json"
                    ).read_bytes()
                )
                for role in ("screen", "confirmation")
                for phase in ("read", "prediction")
            },
        },
        "dev_measurement": {
            "manifest_sha256": MANIFEST,
            "request_sha256": fingerprint,
            "receipts_sha256": digest(state.read_bytes()),
            "attempted": 120,
            "by_group": statuses,
            "model": MODEL,
            "reasoning": "medium",
            "route": "Batch",
            "usage": dict(tokens),
            "usd": str(cost),
        },
        "percentile_method": "严格低于本稿分数的录用稿占比；同分单列。分位线取经验分布的最小达标分数。",
    }
    dump(args.output, obj)
    if args.export_grades:
        # Only grade vectors and aggregate provenance leave the private source cache.
        public = {k: v for k, v in obj.items() if k != "profiles"}
        public["grades"] = all_groups
        data = json.dumps(public, ensure_ascii=False, separators=(",", ":")).encode()
        args.export_grades.write_bytes(gzip.compress(data, mtime=0))
    print(
        json.dumps(
            [(p["label"], p["n"], p["dims"], p["total_mean"]) for p in profiles],
            ensure_ascii=False,
        )
    )
    print("Batch USD", cost, "all receipts", len(rs))


if __name__ == "__main__":
    main()
