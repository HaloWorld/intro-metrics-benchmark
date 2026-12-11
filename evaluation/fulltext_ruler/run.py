"""Rebuild both Stage 0 artifacts from named local development inputs."""
import json
import os
import tempfile
import publication_review
from collections import Counter
from pathlib import Path

from .data import (DEADLINES, HIST, LOCAL, MAIN, OUT, ROOT, SOL, bound_file,
                   cross_counts, defend_offline, digest, guarded, load_inventory, read, require, rows)
from .engineering import engineering
from .history import history, load_receipts, material
from .human import recover
from .retrieval import SOURCES, fixture
from .statistics import REPS, SEED, human_baseline


def pool(records):
    return {"n":len(records), "reviews":sum(len(p["ratings"]) for p in records),
            "at_least_two":sum(len(p["ratings"]) >= 2 for p in records),
            "source_bound_reviews":sum(len(p["source_bound_ratings"]) for p in records),
            "source_bound_two":sum(len(p["source_bound_ratings"]) >= 2 for p in records),
            "all_votes_source_bound":sum(p["ratings"] == p["source_bound_ratings"] for p in records),
            "screen_intersection":sum(p["role"]=="screen" for p in records),
            "confirmation_intersection":sum(p["role"]=="confirmation" for p in records),
            "prior_family":sum(p["prior_family"] for p in records),
            **{field:dict(sorted(Counter(p[field] for p in records).items())) for field in ("edition","tier","type","carrier")},
            "cells":cross_counts(records)}


def auxiliary(papers):
    all_keys = {(r["edition"],r["id"]):r for r in papers.values()}
    old = rows(LOCAL / "history-expand/final/inventory.jsonl.gz")
    base = LOCAL / "dataset-mr/data"
    cal = {x["id"]:x for x in read(base/"papers.json")}
    kept = []
    for p in sorted(guarded(LOCAL/"pdfs").glob("I*.pdf")):
        require(digest(p)==cal[p.stem]["pdf_sha256"], "legacy PDF not registered")
        kept.append(p.stem)
    with guarded(LOCAL / "historical400/results/manuscripts.jsonl").open() as f:
        older = [json.loads(line) for line in f]
    return {
        "history_expand_native":{"n":len(old),"also_in_inventory":sum(("ICLR-"+str(p["year"]),p["id"]) in all_keys for p in old)},
        "legacy_pdfs":{"registered_n":len(kept),"simultaneously_verified_four_conditions":0,
                       "basis":"local/dataset-mr/data/SOURCES.md • same-PDF legacy calibration; historical simulated readers"},
        "ccf_dev":{"pdf_files":len(list(guarded(LOCAL/"seed120/pdfs").glob("*.pdf"))),
                   "simultaneously_verified_four_conditions":0,
                   "basis":"local/dataset-mr/data/benchmark/README.md • no verified exact review-version manuscript"},
        "historical400":{"verified_intro_manuscripts":len(older),
                         "also_in_inventory":sum((str(v["venue"])+"-"+str(v["year"]),v["forum_id"]) in all_keys for v in older),
                         "basis":"local/historical400/results/README.md • registered forum/intro review quotations; separate whole-body/early-score clearance required"},
        "v3_screen_material_audit_replies":len(rows(LOCAL/"v3-screen/verified/audit-runs/e8d90ff289da7f0f/answers.jsonl.gz")),
        "sol_v2_modes":list(rows(SOL/"screen-predictions.jsonl.gz")[0]["arms"]),
        "other_sentence_verification":"local/stage5-verified.jsonl is an earlier sentence-level evidence check with no registered scalar paper-quality score",
    }


def summarize():
    defend_offline()
    papers = load_inventory()
    human = recover(papers)
    intake, eligible, roster, old, cert = material(papers)
    receipts = load_receipts()
    hist, common = history(papers,roster,receipts)
    all_ids = set(papers)
    sets = {"historical_sources":all_ids, "nonconfirmation_sources":{k for k,p in papers.items() if p["role"]!="confirmation"}}
    for role in ("discovery","screen","confirmation","reserve"):
        sets[role] = {k for k,p in papers.items() if p["role"]==role}
    sets.update({"raw_source_with_two":{k for k,p in papers.items() if p["complete"] and len(p["ratings"])>=2},
                 "source_bound_with_two":{k for k,p in papers.items() if p["complete"] and len(p["source_bound_ratings"])>=2},
                 "old_strict_fulltext":old,"cleared_fulltext":eligible,
                 "cleared_with_two":{k for k in eligible if papers[k]["complete"] and len(papers[k]["source_bound_ratings"])>=2},
                 "locked_fulltext":set(roster),"common_scored":common,
                 "common_scored_with_two":{k for k in common if len(papers[k]["source_bound_ratings"])>=2}})
    require(not sets["screen"] & sets["confirmation"], "historical pools overlap")
    slices = {name:pool([papers[k] for k in ids]) for name,ids in sets.items()}
    baselines = {name:human_baseline([papers[k] for k in sets[name]]) for name in (
        "historical_sources","nonconfirmation_sources","screen","confirmation","discovery","reserve",
        "cleared_fulltext","cleared_with_two","locked_fulltext","common_scored","common_scored_with_two")}
    time_bound = {name:human_baseline([papers[k] | {"ratings":papers[k]["source_bound_ratings"]} for k in sets[name]])
                  for name in ("historical_sources","cleared_with_two","common_scored_with_two")}
    baseline = hist["common"]["pooled_within_edition"]
    require(baseline["n"] == slices["common_scored"]["n"], "common coverage differs")
    machines = engineering(papers,eligible,receipts,intake)
    # Presence only. No enumeration, hashes, labels, PDF names or counts from T.
    protection = {
        "sealed_root_exists":(LOCAL/"test600-work").is_dir(),
        "sealed_verified_pdf_directory_exists":(LOCAL/"test600-work/verified-pdfs").is_dir(),
        "benchmark_pdfs_link_target":os.readlink(LOCAL/"benchmark-pdfs") if (LOCAL/"benchmark-pdfs").is_symlink() else None,
        "published_test_manifest_exists":(LOCAL/"dataset-mr/data/benchmark/test.jsonl").is_file(),
        "reads_or_enumerations_inside_sealed_tree":0,
    }
    product = Path(publication_review.__file__).resolve().parent
    code_hashes = {
        f"publication_review/{name}.py": digest(product / f"{name}.py")
        for name in ("reader", "batch", "source", "inputs", "latex", "review", "citations")
    }
    input_files = [HIST/"manifest.json",SOL/"screen-read-lock.json",SOL/"confirmation-human-sources.json",
                   MAIN/"lock.json",MAIN/"prediction-lock.json",MAIN/"results.json"]
    rows_out = []
    for k,p in sorted(papers.items()):
        rows_out.append({f:p[f] for f in ("blind_id","edition","year","role","type","tier","carrier","prior_family")} |
                        {"deadline_utc":DEADLINES[p["edition"]][0],"verified_ratings":p["ratings"],
                         "rating_records":p["rating_records"],"source_bound_votes":len(p["source_bound_ratings"]),
                         "transcript_pointer_as_of":p["source"].get("last_blind_modification"),
                         "raw_source_verified":True, "all_registered_ratings_matched":p["complete"],
                         "has_reviewer_pair":len(p["ratings"])>=2,"old_strict_fulltext":k in old,
                         "fulltext_gate":"cleared" if k in eligible else "quarantined" if k in intake else "not_audited",
                         "meets_four_conditions_strict":k in sets["cleared_with_two"],
                         "historically_scored":k in roster,"common_valid":k in common})
    return {"stage":0,"new_model_requests":0,"paid_api_calls":0,"new_usd":0,
            "holdout":protection,"input_hashes":code_hashes | {str(p.relative_to(ROOT)):digest(p) for p in input_files},
            "numeric_join":human,"pools":slices,"other_sources":auxiliary(papers),
            "paper_inventory":rows_out,"historical_anonymity_spotcheck":{
                f:cert[f] for f in ("n","authors_observed","status_observed","eligible")},
            "human":baselines,"human_version_bound":time_bound,"historical_scores":hist,"engineering":machines,
            "inference":{"seed":SEED,"bootstrap":REPS,"strata":"edition x original tier, paper sampling",
                         "spearman_pool":"paper-count-weighted within-edition midrank correlations",
                         "auc_pool":"within-edition favorable decision pairs / all comparable decision pairs",
                         "human_pairs":"all ordered distinct in-paper raters, weights sum to 1 per paper",
                         "split_half":"all balanced disjoint bipartitions, both orientations, unit paper mass"},
            "retrieval":{"documentation_checked":"2026-12-11","official_sources":SOURCES,
                         "cutoffs":{e:{"strict_before_utc":d[0],"official_local":d[1],"evidence":d[2]} for e,d in DEADLINES.items()},
                         "stanford":{"venue":"ICLR-2025","train_n":150,"test_n":147,"withdrawn_excluded":3,
                                     "rho_ai_one_human":.42,"rho_human_one_human":.41,"auc_ai":.75,"auc_one_human":.84},
                         "synthetic_filter_test":fixture(),"live_paper_searches":0}}


def main():
    from .report import render
    summary = summarize()
    payload = json.dumps(summary,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False) + "\n"
    md = render(json.loads(payload))
    guarded(OUT).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        for name, value in (("summary.json",payload),("report.md",md)):
            p = Path(tmp)/name
            p.write_text(value, encoding="utf-8")
        for name in ("summary.json","report.md"):
            os.replace(Path(tmp)/name, guarded(OUT/name))
    print(f"{OUT}/report.md\n{OUT}/summary.json")


if __name__ == "__main__":
    main()
