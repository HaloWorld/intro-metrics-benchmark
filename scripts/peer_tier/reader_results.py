"""Summarize fresh readings with all pilot and expansion decisions retained."""
from collections import Counter
import json
from pathlib import Path
from statistics import fmean
import numpy as np

from compare import compare
from score import BLIND_PHASES,OUT,evaluate,load_rows


def load(name):
    return json.loads((OUT/name).read_text())


def main():
    registry={r["id"]:r for r in load_rows()}
    combined=[];summaries={};phases=[]
    forecasts={}
    for phase in BLIND_PHASES:
        if not (OUT/(phase+"_readings.json")).exists():continue
        obj=load(phase+"_readings.json");src=load(phase+"_sources.json")
        records={r["id"]:r for r in obj["rows"]}
        prior={r["id"] for r in combined};purity={r["id"]:r for r in src["attempts"]}
        keys=[k for group in src["selected"].values() for k in group if k not in prior]
        assert len(keys)==obj["eligible"]
        forecasts[phase]=[dict(id=r["id"],score=r["peer_score"]) for r in obj["rows"] if r["valid"]]
        rows=[]
        for key in keys:
            m=records.get(key,{});base=registry[key]
            rows.append(dict(id=key,edition=base["edition"],grade=base["grade"],status=base["status"],
                             phase=phase,early=base["early"],valid=m.get("valid",False),peer_score=m.get("peer_score"),
                             rubric=m.get("rubric"),route=purity[key]["evidence_route"],recognized=m.get("recognized"),
                             grounded=m.get("grounded"),error=obj["errors"].get(key),unusable=m.get("unusable")))
        phases.append(phase);combined+=rows
        summaries[phase]=summarize(rows,phase)
        # Distinguish missing judgements on enrolled papers from papers skipped
        # before enrolment because the frozen source/section checks failed.
        attempted={r["id"] for r in src["attempts"]}
        den=Counter(registry[k]["grade"] for k in attempted)
        observed=Counter(r["grade"] for r in rows if r["valid"])
        fraction=(observed[0]*observed[2])/(den[0]*den[2]) if den[0] and den[2] else 0.
        prob=summaries[phase]["scores"]["peer_score"]["value"]
        lower=fraction*prob if fraction else 0.
        summaries[phase]["attempted_source_frame"]=dict(n=len(attempted),attempted_by_grade=dict(sorted(den.items())),
            known_pair_fraction=fraction,logical_bounds=[lower,lower+1-fraction],
            note="Bounds over the examined within-tier prefixes, including papers with unavailable/oversized/unusable source files. These are identification bounds, not sampling intervals.")
    if not combined:raise ValueError("no completed phase")
    for tag,part in [("combined",["pilot","main"]),("repair_combined",["repair_pilot","repair_main"]),
                     ("margin_combined",["margin_pilot","margin_main"])]:
        if all(phase in phases for phase in part):
            summaries[tag]=summarize([r for r in combined if r["phase"] in part],tag)
    routes={}
    groups=sorted({(r["phase"],r["route"]) for r in combined})
    for phase,route in groups:
        rs=[r for r in combined if r["phase"]==phase and r["route"]==route]
        label=phase+" | "+route
        routes[label]=summarize(rs,"route "+label) if len({r["grade"] for r in rs})>1 else {"n":len(rs),"note":"one tier only"}
    submitted_phase=phases[-1]
    out=dict(phases=summaries,source_sensitivity=routes,counts_by_route=dict(Counter(r["route"] for r in combined)),
             registered_eligible=len(combined),exact_nov12=sum(r["route"].startswith("Nov12") for r in combined),
             portable_forecast_phase=submitted_phase)
    (OUT/"reader_results.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    assert len({r["id"] for r in combined})==len(combined)<=400
    (OUT/"reader_forecasts.jsonl").write_text("".join(json.dumps(r,separators=(",",":"))+"\n" for r in forecasts[submitted_phase]))
    for k,r in summaries.items():
        print(k,[(m,round(v["value"],4) if v["value"] is not None else None,v["ci"]) for m,v in r["scores"].items()])


def summarize(rows,tag):
    scores={};cols={}
    for m in ("peer_score","rubric","early"):
        vals={r["id"]:(fmean(r["early"]) if m=="early" else r[m]) for r in rows if r["valid"]}
        scores[m]=evaluate(rows,vals,"blind "+tag+" "+m)[0]
        cols[m]=vals
    paired={r["id"]:{m:cols[m][r["id"]] for m in cols} for r in rows if r["valid"]}
    comparison=compare(rows,paired,"rubric",draws=3999) if paired else {}
    return dict(n=len(rows),valid=sum(r["valid"] for r in rows),recognized=sum(r["recognized"] is True for r in rows),
                quote_failure=sum(r["grounded"] is False for r in rows),unusable=sum(r["unusable"] is True for r in rows),
                errors=sum(bool(r["error"]) for r in rows),scores=scores,paired=comparison)


if __name__=="__main__":main()
