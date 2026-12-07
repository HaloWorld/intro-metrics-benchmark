"""Meta-test under known ranking strength, including choosing the best of 100 pure-noise scores."""
import json
import math
from pathlib import Path
import numpy as np
from scipy.optimize import brentq
from scipy.special import ndtr, ndtri

OUT=Path(__file__).resolve().parents[2]/"reports/peer_tier_benchmark"
SEED=202612071
SIZE=100
N_CAL=100_000
N_FAMILIES=2000
N_ALT=8000
GRID=[.50,.52,.53,.54,.55,.56,.57,.58,.59,.60,.62,.65,.70]


def simulate(rng,sizes,count,target):
    n=sizes[0]
    results=np.empty(count)
    if len(sizes)==3:
        assert len(set(sizes))==1
        gap=brentq(lambda d:(2*ndtr(d/math.sqrt(2))+ndtr(d*math.sqrt(2)))/3-target,0,5)
        shift=gap*np.arange(3)[:,None]
    else:
        lo,hi=sizes
        gap=math.sqrt(2)*ndtri(target)
    batch=160
    for a in range(0,count,batch):
        k=min(batch,count-a)
        if len(sizes)==3:
            x=rng.normal(size=(k,3,n))+shift
            pos=np.argsort(x.reshape(k,-1),axis=1)//n
            low=np.cumsum(pos==0,axis=1);mid=np.cumsum(pos==1,axis=1)
            v=((pos>0)*low+(pos==2)*mid).sum(axis=1)/(3*n*n)
        else:
            # Conditional on ordered high-paper scores, allocate every low paper
            # to its interval in one multinomial draw. This is exact under the model.
            thresholds=np.sort(ndtr(rng.normal(size=(k,hi))+gap),axis=1)
            bins=np.diff(thresholds,axis=1,prepend=0.,append=1.)
            low_counts=rng.multinomial(lo,bins)
            v=(low_counts*np.arange(hi,-1,-1)).sum(axis=1)/(lo*hi)
        results[a:a+k]=v
    return results


def design(rng,sizes):
    null=simulate(rng,sizes,N_CAL,.5)
    if len(sizes)==3:
        n=sizes[0];sd=math.sqrt((8*n+3)/(108*n*n))
    else:
        l,h=sizes;sd=math.sqrt((l+h+1)/(12*l*h))
    assert abs(null.std()-sd)<.001
    one=float(np.quantile(null,.95,method="higher"))
    family=float(np.quantile(null,.95**(1/SIZE),method="higher"))
    # Each family is independent. Its maximum's performance in an independent
    # edition has the unselected null distribution when all scores are noise.
    cases=simulate(rng,sizes,N_FAMILIES*SIZE,.5).reshape(N_FAMILIES,SIZE)
    maxima=cases.max(axis=1)
    fresh=simulate(rng,sizes,N_FAMILIES,.5)
    quality={}
    for t in GRID:
        signal=simulate(rng,sizes,N_ALT,t)
        assert abs(np.mean(signal)-t)<max(.002,5*signal.std()/math.sqrt(N_ALT))
        quality[f"{t:.2f}"]=dict(single=float(np.mean(signal>one)),family=float(np.mean(signal>family)))
    return dict(sizes=sizes,one=one,family=family,sd=sd,
                false_family_single=int(np.sum(maxima>one)),false_family_corrected=int(np.sum(maxima>family)),
                holdout_false=int(np.sum(fresh>one)),null_families=N_FAMILIES,
                median_noise_winner=float(np.median(maxima)),median_noise_on_external=float(np.median(fresh)),
                power=quality,minimum_on_grid={k:next((float(t) for t,v in quality.items() if v[k]>=.80),None)
                                                for k in ("single","family")})


def main():
    rows=[json.loads(s) for s in (OUT/"papers.jsonl").read_text().splitlines()]
    new=[r for r in rows if r["edition"]=="ICLR 2026" and r["status"]=="included" and r["early"]]
    groups=[sum(r["grade"]==i for r in new) for i in sorted({r["grade"] for r in new})]
    rng=np.random.default_rng(SEED);out={}
    for name,n in [("three_20",[20]*3),("three_40",[40]*3),("three_80",[80]*3),("ICLR_2026",groups)]:
        out[name]=design(rng,n)
        print(name,out[name]["minimum_on_grid"],flush=True)
    for index,name in enumerate(("pilot","repair_pilot","repair_main","margin_pilot","margin_main"),start=1):
        path=OUT/(name+"_readings.json")
        if path.exists():
            group=json.loads(path.read_text())["by_grade"]
            sizes=[group[k][0] for k in sorted(group)]
            if min(sizes)>=8:
                # Independent seeds preserve the original four frozen control panels.
                extra=np.random.default_rng(SEED+index)
                out[name+"_actual"]=design(extra,sizes)
    obj=dict(designs=out,seed=SEED,n_cal=N_CAL,n_families=N_FAMILIES,alt_replicates=N_ALT,
             candidates=SIZE,assumption="Independent continuous unit-variance Gaussian paper scores, equally spaced means for three grades. Single one-sided 5% cutoff and independence-calibrated family cutoff, both tested on disjoint noise trials. For correlated real candidates use the joint score panel in label permutations.")
    (OUT/"controls.json").write_text(json.dumps(obj,indent=2)+"\n")


if __name__=="__main__":main()
