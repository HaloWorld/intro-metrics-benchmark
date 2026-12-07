"""Recheck the ranking, sealed input manifests, cross-grade denominators and model traces."""
import hashlib
import json
from pathlib import Path
from statistics import fmean

import numpy as np
from scipy.stats import mannwhitneyu

from compare import compare
from score import BLIND_PHASES, OUT, evaluate, load_rows


def get(name):
    return json.loads((OUT/name).read_text())


def unit_checks():
    tiny=[dict(id=str(i),edition="example",grade=i//3,status="included") for i in range(9)]
    for f,goal in [(lambda x:x,1),(lambda x:-x,0),(lambda x:2,.5)]:
        values={r["id"]:f(r["grade"]) for r in tiny}
        a=evaluate(tiny,values,"math",129)[0];b=evaluate(tiny[::-1],values,"math",129)[0]
        assert a==b and a["value"]==goal and a["coverage_bounds"]==[goal,goal]
    limited={"0":2,"8":2}
    v=evaluate(tiny,limited,"missing",129)[0]
    assert v["value"] is None and np.allclose(v["coverage_bounds"],[.5/27,1-.5/27])
    mixed={"0":0,"1":1,"2":2,"3":1,"4":1,"5":1,"6":5,"7":1,"8":0}
    groups=[[mixed[r["id"]] for r in tiny if r["grade"]==g] for g in range(3)]
    a=evaluate(tiny,mixed,"explicit",129)[0]["value"]
    brute=fmean(fmean(float(h>l)+.5*(h==l) for h in groups[j] for l in groups[i]) for i,j in [(0,1),(0,2),(1,2)])
    assert abs(a-brute)<1e-12
    panel={k:{"a":v,"b":v} for k,v in mixed.items()}
    res=compare(tiny,panel,"a",129)["columns"]
    assert all(r["paired_ci"]==[0.,0.] and r["paired_gain"]==0 for r in res.values())
    assert res["a"]["maxT_p"]==res["b"]["maxT_p"]

def verify_draw(phase, sources, previous_ids, population):
    unavailable=set(previous_ids)
    if phase.endswith("_main"):
        prior=get(phase.split("_")[0]+"_pilot_sources.json")
        unavailable.update(r["id"] for r in prior["attempts"] if r["status"]!="ok")
    seed=sources["seed"].rstrip("|")+"|"
    listed={r["id"]:r for r in sources["attempts"]}
    assert len(listed)==len(sources["attempts"])
    target=140 if phase=="margin_main" else (160 if phase=="repair_main" else 20)
    for grade,selected in sources["selected"].items():
        ranks=sorted((r["id"] for r in population if r["grade"]==int(grade) and r["id"] not in unavailable),
                     key=lambda k:hashlib.sha256((seed+k).encode()).digest())
        observed=[k for k in ranks if k in listed]
        assert observed==ranks[:len(observed)],(phase,grade,"not the registered prefix")
        assert selected==[k for k in observed if listed[k]["status"]=="ok"][:target],(phase,grade,"different admission order")
        assert len(selected)==target or len(observed)==len(ranks),(phase,grade,"stopped sampling early")


def main():
    unit_checks()
    rows=load_rows();index={r["id"]:r for r in rows}; assert len(index)==len(rows)==5713
    new=[r for r in rows if r["edition"]=="ICLR 2026"]
    good=[p for p in new if p["status"]=="included"]
    assert len(new)==5353 and len(good)==5351 and all(r["early"] for r in good)
    hi,lo=([fmean(r["early"]) for r in good if r["grade"]==g] for g in (2,0))
    assert (len(hi),len(lo))==(224,5127)
    original=get("results.json")["editions"]["ICLR 2026"]["early"]
    assert abs(original["value"]-mannwhitneyu(hi,lo).statistic/(len(hi)*len(lo)))<1e-12
    checked=set()
    for phase in BLIND_PHASES:
        file=OUT/(phase+"_readings.json")
        if not file.exists():continue
        records=get(file.name);sources=get(phase+"_sources.json");audit=get(phase+"_input_audit.json")
        ids={k for group in sources["selected"].values() for k in group}
        assert ids.isdisjoint(checked) and len(ids)==records["eligible"]
        verify_draw(phase,sources,checked,good)
        assert ids=={r["id"] for r in audit["checks"]} and ids==({r["id"] for r in records["rows"]}|set(records["errors"]))
        checked.update(ids)
        src={r["id"]:r for r in sources["attempts"]};valid=[]
        for r in records["rows"]:
            assert r["id"] not in audit["excluded"] and r["id"] not in records["errors"]
            assert r["model"]=="gpt-6.2-astra" and r["effort"]=="high"
            assert set(r["tool_events"])<={"agent_message","reasoning","plan_update"}
            assert r["input_sha256"]==src[r["id"]]["text_sha256"] and len(r["request_sha256"])==64
            assert sum(r["items"])==r["rubric"] and r["valid"]==(r["grounded"] and not r["recognized"] and not r["unusable"])
            if r["valid"]:valid.append(r["id"])
        assert records["valid"]==len(valid) and set(audit["excluded"])<=set(records["errors"])
        assert records["by_grade"]=={g:[len(set(group)&set(valid)),len(group)] for g,group in sources["selected"].items()}
        assert all(index[k]["grade"]==int(g) for g,group in sources["selected"].items() for k in group)
    assert len(checked)<=400
    for prefix in ("repair","margin"):
        if (OUT/(prefix+"_main_readings.json")).exists():
            assert get(prefix+"_pilot_readings.json")["technical_pass"] and get(prefix+"_pilot_readings.json")["valid"]>=38
    print(f"Ranking invariants, independent U statistic, 5,713 rows, hash-ordered sampling and {len(checked)} registered inputs passed.")


if __name__=="__main__":main()
