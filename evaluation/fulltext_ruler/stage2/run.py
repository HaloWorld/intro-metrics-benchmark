"""Run from the project root with .venv/bin/python -B -m evaluation.fulltext_ruler.stage2.run."""

import argparse
from collections import Counter
import subprocess
import sys

from .common import (
    OLD,
    OUT,
    deps,
    digest,
    digest_bytes,
    output,
    papers,
    read,
    save,
    save_bytes,
    tokenizer,
    wire,
)
from . import batch
from .blind import anonymous_packet, fallback, identities, risk
from .protocol import (
    parse_query,
    public_view,
    request,
    validate_selection,
    SECOND_INPUT_CAP,
)


def materialize(stage, rows):
    encoded = ("\n".join(wire(x) for x in rows) + "\n").encode()
    path = output("requests/" + stage + ".jsonl")
    if output("billing/job-" + stage + ".json").exists() and (
        not path.exists() or digest_bytes(encoded) != digest(path)
    ):
        raise ValueError("paid manifest is immutable")
    save_bytes(path, encoded)
    enc = tokenizer()
    tok = [len(enc.encode_ordinary(wire(r["body"]))) for r in rows]
    save(
        "dry-run/" + stage + ".json",
        {
            "n": len(rows),
            "sha256": digest(path),
            "file_bytes": len(encoded),
            "local_o200k_serialized_body_tokens": tok,
            "local_total": sum(tok),
            "max": max(tok),
            "full_output_each": rows[0]["body"]["max_output_tokens"],
            "server_count_required": True,
        },
    )
    return tok


def plan_query():
    data = identities()
    materials = {}
    rows = []
    preview = []
    old = read(OLD / "cards.json")
    for p in papers():
        k = p["blind_id"]
        m = anonymous_packet(p, data[k])
        materials[k] = m
        rows.append(request(k, "query", m))
        # A size/serialization fixture for Batch 2 only. The live selector receives only its real BM25 candidates.
        fallback_query = fallback(m, data[k])
        for text in fallback_query["specific_queries"] + fallback_query["cited_baselines"]:
            if risk(text, data[k], True):
                raise ValueError("local fallback leaks identity")
        preview.append(
            request(
                k,
                "select",
                {
                    "problem_summary": fallback_query["problem_summary"],
                    "candidates": [public_view(c) for c in old[k][:15]],
                },
            )
        )
    q = materialize("query", rows)
    enc = tokenizer()
    s = [len(enc.encode_ordinary(wire(r["body"]))) for r in preview]
    save("anonymous-material.json", materials)
    save(
        "dry-run/initial.json",
        {
            "query_requests": len(rows),
            "selector_fixture_requests": len(preview),
            "selector_fixture_source": "archived blind cards, dry-run only; replaced by real verified top15 before second preflight",
            "local_queries_total": sum(q),
            "selector_fixture_local_total": sum(s),
            "second_input_cap": SECOND_INPUT_CAP,
            "two_step_local_full_output_with_reserve_usd": str(batch.guard(q)),
            "local_tokenizer": "o200k_base on exact serialized text; official input counts gate upload",
        },
    )
    print(
        "dry run",
        len(rows),
        "local serialized tokens",
        sum(q),
        "reserve projected",
        batch.guard(q),
        flush=True,
    )


def bind_queries():
    from rapidfuzz.fuzz import ratio, token_sort_ratio
    from ..retrieval import normalize

    data = identities()
    m = read(output("anonymous-material.json"))
    raw = read(output("receipts/query.json"))
    result = {}
    log = {}
    checks = {}
    for k, v in m.items():
        rec = raw[k + "-query"]
        q, why = parse_query(rec["answer"], v, data[k])
        terms = q["specific_queries"] + q["cited_baselines"]
        if (
            any(risk(t, data[k], True) for t in terms)
            or (terms and risk(" ".join(terms), data[k]))
            or (q["problem_summary"] and risk(q["problem_summary"], data[k]))
        ):
            raise ValueError("query or fallback unsafe")
        checked = [normalize(t) for t in terms]
        titles = [normalize(t) for t in data[k]["titles"]]
        maximum = max(
            (
                max(ratio(t, title), token_sort_ratio(t, title)) / 100
                for t in checked
                for title in titles
            ),
            default=0,
        )
        checks[k] = {
            "first_request_fields": list(v),
            "input_fields_passed": all(not risk(z, data[k]) for z in v.values() if z),
            "n_queries": len(q["specific_queries"]),
            "n_cited_baselines": len(q["cited_baselines"]),
            "private_identity_or_forum_hits": sum(
                risk(z, data[k])
                in {"author_surname", "title_overlap", "target_id", "identifier_or_attribution"}
                for z in list(v.values()) + terms + [q["problem_summary"]]
                if z
            ),
            "max_full_phrase_title_similarity": round(maximum, 5),
            "all_qualified_under_075": maximum < 0.75,
            "query_source": why,
        }
        result[k] = q
        log[k] = {
            "transport": rec["status"],
            "declared_status": (rec["answer"] or {}).get("status")
            if isinstance(rec["answer"], dict)
            else None,
            "source": why,
        }
    if not all(r["input_fields_passed"] and r["all_qualified_under_075"] for r in checks.values()):
        raise ValueError("query privacy audit failed")
    if any(OUT.glob("bm25-*.json")) and read(output("queries.json")) != result:
        raise ValueError("queries have already been bound to cohort-specific rankings")
    save("queries.json", result)
    save("query-audit.json", log)
    save("audit/query-privacy.json", checks)
    print("query statuses", dict(Counter(x["source"] for x in log.values())))


def plan_select():
    cand = read(output("candidates.json"))
    qs = read(output("queries.json"))
    rows = []
    for p in papers():
        k = p["blind_id"]
        rows.append(
            request(
                k,
                "select",
                {
                    "problem_summary": qs[k]["problem_summary"],
                    "candidates": [public_view(c) for c in cand[k]],
                },
            )
        )
    v = materialize("select", rows)
    print("selector dry-run", len(v), sum(v), max(v), flush=True)


def bind_cards():
    from jsonschema import ValidationError

    data = identities()
    cs = read(output("candidates.json"))
    rs = read(output("receipts/select.json"))
    res = {}
    audit = {}
    vetoes = {}
    for k, candidates in cs.items():
        rec = rs[k + "-select"]
        try:
            if rec["status"] != "completed":
                raise ValueError(rec["status"])
            picked = validate_selection(rec["answer"], candidates, data[k])
            why = "selected" if picked else "no_direct_prior"
        except (ValueError, ValidationError, KeyError, TypeError) as ex:
            why = "invalid_selection:" + str(ex).splitlines()[0][:120]
            picked = []
        res[k] = picked
        raw = (rec["answer"] or {}).get("selected", []) if isinstance(rec["answer"], dict) else []
        ids = (
            [
                v.get("prior_work_id")
                for v in raw
                if isinstance(v, dict) and isinstance(v.get("prior_work_id"), str)
            ]
            if isinstance(raw, list)
            else []
        )
        legal = {c["prior_work_id"] for c in candidates}
        audit[k] = {
            "status": why,
            "eligible": len(candidates),
            "selected": len(picked),
            "raw_id_count": len(ids),
            "raw_unbound_ids": sum(v not in legal for v in ids),
            "raw_duplicate_ids": len(ids) - len(set(ids)),
        }
        if why.startswith("invalid_selection"):
            checks = []
            for relation in raw if isinstance(raw, list) else ():
                if isinstance(relation, dict):
                    rule = risk(relation.get("relation_summary"), data[k])
                    if rule:
                        checks.append({"prior_work_id": relation.get("prior_work_id"), "rule": rule})
            vetoes[k] = {
                "status": why,
                "legal_ids": sum(v in legal for v in ids),
                "failed_summary_checks": checks,
                "frozen_from_response": 0,
            }
    save("provisional-cards.json", res)
    save("selection-audit.json", audit)
    save("audit/selection-veto.json", vetoes)


def tests():
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "unittest",
            "discover",
            "-s",
            "evaluation/fulltext_ruler/stage2",
            "-t",
            ".",
            "-p",
            "test_*.py",
            "-v",
        ],
        capture_output=True,
        text=True,
    )
    log = result.stdout + result.stderr
    save_bytes("tests.log", log.encode())
    import re

    match = re.search(r"Ran (\d+) tests?", log)
    ok = result.returncode == 0 and bool(match) and int(match[1]) >= 6
    save(
        "tests.json",
        {
            "passed": ok,
            "count": int(match[1]) if match else 0,
            "log_sha256": digest(output("tests.log")),
        },
    )
    print(log, flush=True)
    if not ok:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=(
            "plan-query",
            "index-scan",
            "index",
            "tests",
            "count",
            "submit",
            "collect",
            "bind-queries",
            "rank",
            "screen",
            "plan-select",
            "bind-cards",
            "audit",
            "report",
            "replay",
        ),
    )
    parser.add_argument("stage", choices=("query", "select"), nargs="?")
    parser.add_argument("--public-network", action="store_true")
    parser.add_argument("--authorize-batch", action="store_true")
    args = parser.parse_args()
    deps()
    if args.action == "plan-query":
        plan_query()
    elif args.action == "tests":
        tests()
    elif args.action == "index":
        from .index import build

        build()
    elif args.action == "index-scan":
        from .index import scan

        scan()
    elif args.action == "count":
        batch.preflight(args.stage)
    elif args.action == "submit":
        if not args.authorize_batch:
            parser.error("explicit Batch authorization required")
        batch.submit(args.stage)
    elif args.action == "collect":
        if not batch.collect(args.stage):
            sys.exit(3)
    elif args.action == "bind-queries":
        bind_queries()
    elif args.action == "rank":
        from .priors import rank

        rank()
    elif args.action == "screen":
        from .priors import screen

        screen(args.public_network)
    elif args.action == "plan-select":
        plan_select()
    elif args.action == "bind-cards":
        bind_cards()
    elif args.action == "audit":
        from .audit import audit

        audit(args.public_network)
    elif args.action == "report":
        from .report import report

        report()
    elif args.action == "replay":
        from .report import replay

        replay()


if __name__ == "__main__":
    main()
