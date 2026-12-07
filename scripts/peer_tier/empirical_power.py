"""Sensitivity of the power calculation using the actual discrete reviewer-score distribution."""
from collections import Counter
import json
from statistics import fmean

import numpy as np
from score import OUT,concordance,load_rows,named_rng


def trials(rng,low,high,sizes,draws):
    bins=[]
    for i in range(0,draws,500):
        n=min(draws-i,500)
        a=rng.multinomial(sizes[0],low,size=n)
        b=rng.multinomial(sizes[1],high,size=n)
        bins.extend(concordance(b,a))
    return np.array(bins)


def main():
    rows=[r for r in load_rows() if r["edition"]=="ICLR 2026" and r["status"]=="included"]
    freq=[Counter(fmean(r["early"]) for r in rows if r["grade"]==g) for g in (0,2)]
    levels=sorted(set(freq[0])|set(freq[1]))
    hist=[np.array([f[k] for k in levels],float) for f in freq]
    lo,hi=(f/f.sum() for f in hist)
    actual=float(concordance(hi,lo))
    designs={"full":[int(x.sum()) for x in hist]}
    for phase in ("pilot","repair_pilot","margin_pilot","margin_main"):
        path=OUT/(phase+"_readings.json")
        if path.is_file():
            by_grade=json.loads(path.read_text())["by_grade"]
            designs[phase]=[by_grade[k][0] for k in ["0","2"]]
    results={}
    for label,sizes in designs.items():
        rng=named_rng("empirical power "+label)
        if min(sizes)==0:continue
        calibration=trials(rng,lo,lo,sizes,50000)
        cutoff=float(np.quantile(calibration,.95,method="higher"))
        observed={}
        for target in (.50,.55,.60):
            weight=(target-.5)/(actual-.5)
            diluted=lo*(1-weight)+hi*weight
            assert abs(concordance(diluted,lo)-target)<1e-12
            rep=trials(rng,lo,diluted,sizes,10000)
            observed[f"{target:.2f}"]=dict(hits=int((rep>cutoff).sum()),n=len(rep),mean=float(rep.mean()))
        results[label]=dict(sizes=sizes,cutoff=cutoff,power=observed)
    (OUT/"empirical_power.json").write_text(json.dumps(dict(positive_reference=actual,designs=results,
        construction="Oral = (1-lambda) Poster empirical score distribution + lambda Oral distribution. Poster distribution unchanged. Ties receive half credit. This is a designed sensitivity experiment, not the true distribution of unseen factors."),indent=2)+"\n")


if __name__=="__main__":main()
