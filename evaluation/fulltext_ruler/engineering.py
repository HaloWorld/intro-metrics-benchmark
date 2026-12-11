"""Exercise the local PDF/TeX/text entry points without invoking a reader."""
import gzip
import json
import logging
import os
import shutil
import tarfile
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import tiktoken
from publication_review import batch
from publication_review.inputs import load_input, sectioned_text
from publication_review.model import canonical
from publication_review.reader import BATCH_LONG, SYNC, SYNC_LONG
from publication_review.source import AUTHOR_NOTE, blocked, prepare

from .archive_inputs import archive_selections, engineering_measurements
from .data import LOCAL, MAIN, ROOT, bound_file, guarded, read, require
from .history import profile, usage_profile
from .statistics import describe, proportion


def tokenizer():
    folder = LOCAL / "reliability-audit-v1/tokenizer"
    bound_file(folder, "fb374d419588a4632f3f557e76b4b70aebbca790",
               "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d")
    os.environ["TIKTOKEN_CACHE_DIR"] = str(folder)
    enc = tiktoken.get_encoding("o200k_base")
    return lambda text: len(enc.encode_ordinary(text))


def projected_cost(route, usage):
    rates = (batch.BATCH, BATCH_LONG) if route == "Batch" else (SYNC, SYNC_LONG)
    return float(rates[int(usage["input_tokens"] > 272_000)].cost(usage))


def usage(i, o):
    return dict(input_tokens=int(i), output_tokens=int(o), cached_input_tokens=0, cache_write_tokens=0)


def bill_summary(calls):
    """Keep the price bracket per request before adding calls or multiplying K."""
    return {route: {str(k): profile([k*sum(projected_cost(route,u) for u in paper) for paper in calls])
                    for k in (1,2,3)} for route in ("Batch","Sync")}


def price_list():
    return {name:{k:float(getattr(r,k)) for k in ("input","cached_input","cache_write","output")}
            for name,r in (("Batch",batch.BATCH),("Sync",SYNC),("Batch_long",BATCH_LONG),("Sync_long",SYNC_LONG))}


def lengths(text, tokens, blocks):
    return {"chars":len(text), "tokens":tokens(text), "URL":text.count("[URL]"), "redacted":text.count("[redacted]"),
            "n_blocks":len(blocks), **{"blocks_"+m:sum("["+m+"]" in b for b in blocks) for m in ("URL","redacted")}}


def summarize_text(items):
    return {"n":len(items), **{k:profile([v[k] for v in items]) for k in ("chars","tokens")},
            "markers":{m:{"manuscripts":proportion(sum(v[m] > 0 for v in items), len(items)),
                          "occurrences":sum(v[m] for v in items),
                          "blocks":proportion(sum(v["blocks_"+m] for v in items),sum(v["n_blocks"] for v in items))}
                       for m in ("URL","redacted")},
            "either_marker":proportion(sum(bool(v["URL"] or v["redacted"]) for v in items), len(items))}


def product_reports(receipts):
    # These four engineering runs are repeated views of one manuscript.
    examples = {}
    examples_dir = ROOT / "examples/prebuttal"
    if not examples_dir.is_dir():
        examples_dir = ROOT / "examples/publication_review"
    for prefix in archive_selections()["product_examples"]:
        d = read(examples_dir / prefix / "report.json")
        k = d["source_id"]
        b = {r["stage"]:r for r in d["quality"]["billing"]["receipts"]}
        for old, new in (("claims","claims"),("verify","risks")):
            require(b[new]["response_id"] == receipts[old][k]["response_id"], "archive example is unbound")
        examples[k] = {ax:dict(Counter(f["level"] for f in fs)) for ax,fs in d["body"]["items"].items()}
    # Only the original before-view still has a matching raw comparison report.
    output = engineering_measurements()
    label = "before"
    d = read(LOCAL / "archive-cmp" / label / "report.json")
    rec = {r["stage"]:r["usage"] for r in d["quality"]["billing"]["receipts"] if r["stage"] in ("claims","risks")}
    require(set(rec) == {"claims","risks"}, "missing product billing receipt")
    levels = {a:dict(Counter(f["level"] for f in findings)) for a, findings in (d["body"]["items"] or {}).items()}
    out_cites = sum(len(f["citations"]) for group in (d["body"]["items"] or {}).values() for f in group)
    output[label] = {"usage":rec, "ready":d["body"]["status"] == "ready",
                     "source_id":d["source_id"], "levels":levels, "validated_body_references":out_cites,
                     "failed_citations_report_wide":d["quality"]["citations"]["failed"]}
    return output, examples


def real_input(p, route):
    src = p["source"]
    if route == "transcript":
        with gzip.open(guarded(LOCAL / src["cache_path"]), "rt") as stream:
            return sectioned_text(json.load(stream)["text"], "full")
    if route == "pdf":
        path = LOCAL / "history-expand" / p["pdf_path"]
    else:
        path = LOCAL / src[route]["cache_path"]
    return load_input(guarded(path), "full", None, offline=True)


def product_probe(load_paper, tokens, claim_allowance):
    from publication_review.reader import request_for
    try:
        raw = load_paper()
        src = prepare(raw, "full", anonymity="author")
        strict = prepare(raw, "full", anonymity="strict")
    except (ValueError, UnicodeError, OSError, RecursionError) as exc:
        # Keep technical categories only. Filenames or manuscript excerpts are unnecessary.
        message = str(exc)
        if "找不到 LaTeX 源文件" in message:
            message = "LaTeX 缺少被包含的文件"
        return {"parsed":False,"ready":False,"reason":[message]}
    bad = blocked(src.intro_check) or blocked(src.body_check)
    reasons = [n for check in (src.intro_check, src.body_check) if blocked(check) for n in check["notes"]
               if n != AUTHOR_NOTE and not n.startswith(("核查可读正文","筛查范围为所给文字"))]
    data = [{"block":k,"section":src.sections[k],"text":v} for k,v in src.body.items()]
    wire = canonical(data)
    result = {"parsed":True,"ready":not bad,"strict_ready":not (blocked(strict.intro_check) or blocked(strict.body_check)),
              "reason":list(dict.fromkeys(reasons)),
              "body":lengths(wire,tokens,[v["section"]+"\n"+v["text"] for v in data]) if data else None}
    if bad:
        return result
    a = request_for("claims",{"introduction":src.intro})["body"]
    b = request_for("risks",{"introduction":src.intro,"claims":[],"body":data})["body"]
    # Only serialize the production schemas. No Reader is constructed.
    result["input_estimate"] = {"claims":tokens(batch._json(a))+32,
                                "risks":tokens(batch._json(b))+32+claim_allowance}
    result["output_caps"] = {"claims":a["max_output_tokens"],"risks":b["max_output_tokens"]}
    return result


def native_tex_probe(tokens, extra):
    base = LOCAL / "corpus-dev"
    with guarded(base / "documents.jsonl").open() as f:
        docs = [json.loads(line) for line in f]
    results = {}
    for doc in docs:
        require(doc["split"] == "stratified_dev", "non-development source")
        for ext in doc["extractions"]:
            if ext["route"] != "latex":
                continue
            meta = read(base / ext["bundle_dir"] / "manifest.json")["source"]
            archive = bound_file(LOCAL / "corpus-sources",meta["arxiv_revision"]+".tar.gz",meta["source_archive_sha256"])
            with tempfile.TemporaryDirectory() as temp, tarfile.open(archive,"r:*") as tar:
                folder = Path(temp)
                for member in tar:
                    rel = Path(member.name)
                    require(not rel.is_absolute() and ".." not in rel.parts, "invalid archive member")
                    if member.isfile():
                        dest = folder / rel
                        dest.parent.mkdir(parents=True,exist_ok=True)
                        with dest.open("wb") as out, tar.extractfile(member) as stream:
                            shutil.copyfileobj(stream,out)
                rel = Path(meta["main_tex"])
                require(not rel.is_absolute() and ".." not in rel.parts, "invalid TeX main file")
                results[doc["doc_id"]] = product_probe(lambda:load_input(folder/rel, "full",None,offline=True),tokens,extra)
    return results


def engineering(papers, eligible, receipts, intake):
    tokens = tokenizer()
    product, examples = product_reports(receipts)
    subset = {k:p for k,p in papers.items() if p["role"]=="screen"}
    claim_sizes = []
    for r in receipts["claims"].values():
        claims = [{f:v[f] for f in ("claim","block","quote")} for v in r["answer"]["claims"]]
        if claims:
            claim_sizes.append(tokens(canonical(claims))-tokens("[]"))
    extra = round(median(claim_sizes))
    archive = {}
    visuals = set()
    for k in sorted(eligible):
        packet = read(MAIN / "packets" / (k + ".json"))
        blocks = packet["blocks"]
        article = "\n\n".join(f"[{b['id']}] {b['text']}" for b in blocks)
        for b in blocks:
            for fig in b["figures"]:
                thumb = fig["sha256"]
                require(fig["file"] == "v3-maintext/visuals/"+thumb+".jpg", "unregistered visual")
                if thumb not in visuals:
                    bound_file(LOCAL, fig["file"], thumb)
                    visuals.add(thumb)
        archive[k] = lengths(article,tokens,[b["text"] for b in blocks]) | {"images":sum(len(b["figures"]) for b in blocks)}
    # Test all registered inputs in screen. MD and TeX are two views of the same paper.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    attempts = {}
    for k,p in sorted(subset.items()):
        routes = {"initial_md_tex":["tex","md"],"native_pdf":["pdf"],"transcript":["transcript"]}[p["carrier"]]
        attempts[k] = {route:product_probe(lambda:real_input(p,route),tokens,extra) for route in routes}
    native = native_tex_probe(tokens, extra)
    by_route = {}
    for route in ("pdf","tex","md","transcript"):
        probes = [rs[route] for rs in attempts.values() if route in rs]
        ready = [v for v in probes if v["ready"]]
        by_route[route] = {"attempts":len(probes), "parsed":sum(v["parsed"] for v in probes),
                           "author_ready":len(ready), "strict_ready":sum(v.get("strict_ready",False) for v in probes),
                           "missing":proportion(len(probes)-len(ready),len(probes)),
                           "failure_reasons_multi":dict(Counter(s for p in probes for s in p["reason"])),
                           "ready_text":summarize_text([v["body"] for v in ready]),
                           "all_parsed_nonempty_text":summarize_text([v["body"] for v in probes if v.get("body")])}
    # One view per paper. The calibrated budget uses only release-cleared manuscripts.
    selected = {k:next((v for v in rs.values() if v["ready"]),None) for k,rs in attempts.items()}
    use = [p for k,p in selected.items() if p and k in eligible]
    outs = {a:round(mean(r["usage"][a]["output_tokens"] for r in product.values())) for a in ("claims","risks")}
    def predicted(cap=False):
        return [[usage(v["input_estimate"][a],v["output_caps"][a] if cap else outs[a]) for a in outs] for v in use]
    direct = [[r["usage"]] for r in receipts["black"].values()]
    verify = [[receipts[a][k]["usage"] for a in ("claims","verify")] for k in receipts["claims"]]
    raw = list(product.values())
    return {"rates_usd_per_million":price_list(),"long_input_threshold":272000,"unique_visuals_verified":len(visuals),
            "archive_text":summarize_text(list(archive.values())),
            "archive_text_by_carrier":{c:summarize_text([v for k,v in archive.items() if subset[k]["carrier"]==c])
                                      for c in sorted({p["carrier"] for p in subset.values()})},
            "archived_per_paper":archive,"production_by_route":by_route,
            "native_tex_development":{"n":len(native),"author_ready":sum(v["ready"] for v in native.values()),
                                      "strict_ready":sum(v.get("strict_ready",False) for v in native.values()),
                                      "failure_reasons_multi":dict(Counter(s for v in native.values() for s in v["reason"])),
                                      "ready_text":summarize_text([v["body"] for v in native.values() if v["ready"]]),
                                      "per_paper":native},
            "production_attempts_by_paper":attempts,"product_any_route_ready":sum(v is not None for v in selected.values()),
            "product_ready_and_archive_cleared":len(use),
            "product_ready_text":summarize_text([v["body"] for v in use]),
            "product_claims_payload_allowance_tokens":extra,"product_measured_output_assumption":outs,
            "product_examples_archival":examples,"product_single_manuscript_runs":product,
            "product_risk_scalar_available":False,
            "direct_measured_usage":usage_profile([v[0] for v in direct]),
            "budget_usd":{"historical_direct_receipt_mix":bill_summary(direct),
                          "historical_direct_ordinary_input":bill_summary([[usage(v[0]["input_tokens"],v[0]["output_tokens"])] for v in direct]),
                          "historical_claims_plus_verify_receipt_mix":bill_summary(verify),
                          "product_claims_risks_text_estimate":bill_summary(predicted()),
                          "product_output_cap_scenario":bill_summary(predicted(True)),
                          "product_observed_one_manuscript_receipt_mix":bill_summary([list(r["usage"].values()) for r in raw])},
            "archive_gate_by_carrier":{
                c:proportion(sum(k not in eligible for k,p in subset.items() if p["carrier"]==c),
                             sum(p["carrier"]==c for p in subset.values())) for c in sorted({p["carrier"] for p in subset.values()})},
            "archive_gate_reasons_multi":dict(Counter(s for r in intake.values() for s in r["reasons"]))}
