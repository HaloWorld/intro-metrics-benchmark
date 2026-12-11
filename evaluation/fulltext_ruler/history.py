"""Reconcile receipt identities, score validity, distributions, coverage and usage."""
from collections import Counter, defaultdict
from statistics import mean

import numpy as np

from .data import LOCAL, MAIN, SOL, bound_file, guarded, index, read, require, rows
from .statistics import REPS, SEED, describe, model_metrics, proportion, score_distribution

ARMS = ("numbered", "direct", "black", "audit", "verify")


def load_receipts():
    lock = read(MAIN / "prediction-lock.json")
    bound_file(MAIN, "predictions.jsonl.gz", lock["predictions"])
    bound_file(MAIN, "scoring-roster.jsonl.gz", lock["roster"])
    receipts = {}
    for mode, checksum in lock["answers"].items():
        base = MAIN / "runs" / mode
        answers = index(rows(bound_file(base, "answers.jsonl.gz", checksum)))
        plan = index(rows(base / "requests.jsonl.gz"))
        raw = index([r for p in sorted(guarded(base / "receipts").glob("*.jsonl.gz")) for r in rows(p)])
        require(raw == answers and answers.keys() == plan.keys(), "raw and consolidated receipts differ")
        require(all(r["fingerprint"] == plan[k]["fingerprint"] and r["model"] == "gpt-6.2-sol"
                    and r["usage"] is not None for k,r in raw.items()), "unbound receipt")
        receipts[mode] = answers
    return receipts


def profile(values):
    out = describe(values)
    if values:
        rng = np.random.default_rng(SEED)
        sim = rng.choice(values, size=(REPS, len(values)), replace=True)
        out["mean_ci95"] = np.quantile(sim.mean(axis=1), [.025,.975]).tolist()
        out["p90_ci95"] = np.quantile(np.quantile(sim,.9,axis=1), [.025,.975]).tolist()
    return out


def usage_profile(usage_rows):
    return {key: profile([r[key] for r in usage_rows]) for key in
            ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_tokens")}


def failure_counts(citations):
    return {"all": len(citations),
            "unlocated_after_correction": proportion(sum(not c["locatable"] for c in citations), len(citations)),
            "unlocated_at_original_block": proportion(sum(not c["locatable"] or c["corrected"] for c in citations), len(citations)),
            "corrected": sum(c["corrected"] for c in citations),
            "located_beyond_intro": sum(c["body_evidence"] for c in citations)}


def material(papers):
    lock = read(MAIN / "lock.json")
    cert = read(bound_file(MAIN, "check-cert.json", lock["check_cert"]))
    intake = index(rows(bound_file(MAIN, "final-intake.jsonl.gz", cert["final_intake"])))
    roster = index(rows(bound_file(MAIN, "scoring-roster.jsonl.gz", lock["roster"])))
    screen = {k for k,p in papers.items() if p["role"] == "screen"}
    require(set(intake) == screen, "main-text intake differs from screen")
    eligible = {k for k,r in intake.items() if r.get("packet_sha256") and not r["reasons"]}
    require(len(eligible) == cert["eligible"] and set(roster) == {k for k in eligible if intake[k]["availability"]["common"]},
            "full-paper selection mismatch")
    older = index(rows(LOCAL / "v3-screen/verified/intake.jsonl.gz"))
    packet_dir = guarded(LOCAL / "v3-screen/eligible/14de71eae2b3bb8b")
    strict19 = {p.stem for p in packet_dir.glob("*.json")}
    require(set(older) == screen and strict19 <= eligible, "earlier full-paper gate mismatch")
    for k in eligible:
        bound_file(MAIN / "packets", k + ".json", intake[k]["packet_sha256"])
    return intake, eligible, roster, strict19, cert


def history(papers, roster, receipts):
    raw_pred = index(rows(MAIN / "predictions.jsonl.gz"))
    released = index(rows(MAIN / "six-scores.jsonl.gz"))
    require(raw_pred.keys() == released.keys() == roster.keys(), "historical roster mismatch")
    intro_lock = read(SOL / "screen-read-lock.json")["files"]
    intro_answers = {(r["blind_id"],r["mode"]):r for r in rows(bound_file(SOL,"screen-read.jsonl.gz",intro_lock["screen-read.jsonl.gz"]))}
    usage_name = "screen-read-usage.jsonl.gz"
    intro_usages = {(r["blind_id"],r["mode"]):r for r in rows(bound_file(SOL, usage_name, intro_lock[usage_name]))}
    pred_lock = read(SOL / "screen-prediction-lock.json")["files"]
    intro_pred = index(rows(bound_file(SOL, "screen-predictions.jsonl.gz", pred_lock["screen-predictions.jsonl.gz"])))
    usage = defaultdict(list)
    statuses = {a:Counter() for a in ARMS}
    levels = defaultdict(Counter)
    citations = defaultdict(list)
    anchored = raw_claims = external = 0
    scored_papers = []
    paper_usage = {}
    for k in sorted(roster):
        p, v, saved = papers[k], raw_pred[k], released[k]
        require(all(p[f] == v[f] == saved[f] for f in ("edition","tier","type")), "wrong historical labels")
        require(p["complete"] and abs(mean(p["ratings"])-saved["human"]) < 1e-10, "different human mean")
        scores = {}
        u = {}
        for a in ("numbered","direct"):
            rr, ur = intro_answers[k,a], intro_usages[k,a]
            require(rr["fingerprint"] == ur["fingerprint"], "invalid introduction receipt")
            ans = rr["answer"]
            val = sum(x["level"] for x in ans["judgments"].values()) if a == "numbered" else ans["peer_score"]
            require(val == intro_pred[k]["arms"][a]["score"] == saved[a] and not ans["recognized"] and not ans["unusable"], "intro score mismatch")
            scores[a] = val
            u[a] = ur["usage"]
            statuses[a]["scored"] += 1
        for a in ("black","claims","verify"):
            u[a] = receipts[a][k]["usage"]
        q = receipts["verify"][k]["answer"]
        for a in ("black","audit","verify"):
            status = v["status"][a]
            val = None
            if status == "scored":
                if a == "black":
                    val = receipts[a][k]["answer"]["score"]
                elif a == "audit":
                    val = sum(item["points"] for item in q["audits"].values())
                    require(val == q["audit_sum"], "raw axis sum differs")
                else:
                    val = q["verify_score"]
            require(val == v["scores"][a] == saved[a] and saved["status"][a] == status, "score mismatch")
            scores[a] = val
            statuses[a][status] += 1
            citations[a].extend(v["citations"][a])
        if scores["audit"] is not None:
            for axis, item in q["audits"].items():
                levels[axis][item["severity"]] += 1
            external += any(item["external_detail_unavailable"] for item in q["audits"].values())
        raw_claims += len(receipts["claims"][k]["answer"]["claims"])
        anchored += len(v["claims"])
        for a, per in u.items():
            usage[a].append(per)
        paper_usage[k] = u
        scored_papers.append(p | {"scores": scores})
    common = [p for p in scored_papers if all(p["scores"][a] is not None for a in ARMS)]
    matched = model_metrics(common, ARMS, "numbered")
    multi = [p for p in common if len(p["ratings"]) >= 2]
    bound = [p | {"ratings":p["source_bound_ratings"]} for p in common if p["source_bound_ratings"]]
    own = {}
    for a in ARMS:
        available = [p for p in scored_papers if p["scores"][a] is not None]
        methods = [a] if a == "numbered" else [a, "numbered"]
        own[a] = model_metrics(available, methods, None if a == "numbered" else "numbered")
        own[a]["distribution"] = score_distribution([p["scores"][a] for p in available])
        own[a]["common_distribution"] = score_distribution([p["scores"][a] for p in common])
        own[a]["missing"] = proportion(len(roster)-len(available), len(roster))
        own[a]["status"] = dict(statuses[a])
        own[a]["missing_by_edition"] = {
            ed: proportion(sum(p["scores"][a] is None for p in scored_papers if p["edition"]==ed),
                           sum(p["edition"]==ed for p in scored_papers))
            for ed in sorted({p["edition"] for p in scored_papers})}
    # Point estimates in the frozen report are independent checks, never inputs.
    old = read(MAIN / "results.json")
    for a in ARMS:
        point = matched["pooled_within_edition"]["arms"][a]
        for new, orig in (("rho_mean","rho"),("auc","ar")):
            require(abs(point[new]["value"]-old["table"][a][orig]["value"]) < 1e-9, "frozen result differs")
    verdicts = rows(MAIN / "support-verdicts.jsonl.gz")
    support = {}
    for arm, cs in citations.items():
        vv = [v for v in verdicts if v["arm"] == arm]
        support[arm] = {"all_locations":failure_counts(cs),
                        "by_kind":{k:failure_counts([c for c in cs if c["kind"]==k]) for k in sorted({c["kind"] for c in cs})},
                        "audited_papers":len({v["blind_id"] for v in vv}),
                        "audited_citations":len(vv),"verdicts":dict(Counter(v["verdict"] for v in vv))}
    total_u = [{key: u["claims"][key]+u["verify"][key] for key in u["claims"]} for u in paper_usage.values()]
    return ({"locked_n":len(roster), "common_n":len(common), "common":matched,
             "common_multi_reviewer":model_metrics(multi,ARMS,"numbered"), "per_arm":own,
             "common_version_bound":model_metrics(bound,ARMS,"numbered"),
             "common_multi_version_bound":model_metrics([p for p in bound if len(p["ratings"])>=2],ARMS,"numbered"),
             "usage":{a:usage_profile(us) for a,us in usage.items()} | {"claims_plus_verify":usage_profile(total_u)},
             "usage_per_blind_id":paper_usage,
             "scores_per_blind_id":{p["blind_id"]:p["scores"] for p in scored_papers},
             "valid_audit_levels":{a:dict(c) for a,c in levels.items()},
             "audit_level_frequencies":{ax:{level:proportion(c[level],sum(c.values()))
                                             for level in ("serious_or_fatal_gap","minor_limitation","no_major_issue")}
                                       for ax,c in levels.items()},
             "valid_audits_with_external_gap":external,
             "claims_unlocated":proportion(raw_claims-anchored,raw_claims), "citations":support},
            {p["blind_id"] for p in common})
