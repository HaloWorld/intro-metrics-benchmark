"""Compare precommitted score columns on identical papers and control selection over columns.

Input JSONL: {"id":"forum ID","scores":{"baseline":1.2,"candidate":3.4}}.
All columns are permuted TOGETHER within one edition. Null entries are abstentions.
"""
import argparse
from itertools import combinations
import json
from pathlib import Path

import numpy as np
from scipy.stats import rankdata
from score import load_rows,named_rng,ci


def statistic(groups):
    comparisons=[]
    for low,high in combinations(groups,2):
        l,h=len(low),len(high)
        ranks=rankdata(np.concatenate((low,high)),axis=0)
        comparisons.append((ranks[l:].sum(axis=0)-h*(h+1)/2)/(h*l))
    return np.mean(comparisons,axis=0)


def compare(rows,by_id,baseline,draws=3999):
    names=sorted(next(iter(by_id.values())))
    if baseline not in names or len(names)<2:raise ValueError("baseline and at least one candidate required")
    for r in by_id.values():
        if sorted(r)!=names or any(x is not None and (type(x) not in (float,int) or not np.isfinite(x)) for x in r.values()):
            raise ValueError("all submissions require the same named, finite columns or explicit null")
    tiers=sorted({r["grade"] for r in rows})
    group=[]
    for g in tiers:
        group.append(np.array([[by_id[r["id"]][j] for j in names] for r in rows if r["grade"]==g and
                              r["status"]=="included" and r["id"] in by_id and all(x is not None for x in by_id[r["id"]].values())]))
    ns=[len(x) for x in group];total=[sum(r["grade"]==k for r in rows) for k in tiers]
    if min(ns)<2:
        return dict(n=ns,total=total,columns=names,status="insufficient common coverage")
    n=sum(ns);points=statistic(group);x=np.concatenate(group)
    rng=named_rng("paired panel "+rows[0]["edition"]);m=len(names);base=names.index(baseline)
    null=np.empty((draws,m));boot=np.empty((draws,m));splits=np.cumsum(ns)[:-1]
    if len(ns)==2:pooled_ranks=rankdata(x,axis=0)
    for i in range(draws):
        if len(ns)==2:
            h,l=ns[1],ns[0]; chosen=rng.choice(n,size=h,replace=False)
            null[i]=(pooled_ranks[chosen].sum(axis=0)-h*(h+1)/2)/(h*l)
        else:null[i]=statistic(np.split(x[rng.permutation(n)],splits))
        boot[i]=statistic([a[rng.integers(0,len(a),size=len(a))] for a in group])
    null_best=np.max(null,axis=1)
    family_p=(1+(null_best[:,None]>=points-1e-12).sum(0))/(draws+1)
    out={}
    for j,k in enumerate(names):
        out[k]=dict(rank=float(points[j]),paired_gain=float(points[j]-points[base]),
                    paired_ci=ci(boot[:,j]-boot[:,base]),maxT_p=float(family_p[j]))
    return dict(n_by_grade=ns,total_by_grade=total,columns=out,baseline=baseline,draws=draws,
                status="common-paper estimates",family_cutoff=float(np.quantile(null_best,.95)),
                note="Adjusted p tests superiority to random across submitted columns. The paired interval is for the gain over the designated baseline; it is not selection adjusted. Replicate that gain on an independent edition.")


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("file",type=Path)
    p.add_argument("--edition",required=True);p.add_argument("--baseline",required=True);args=p.parse_args()
    rows=[r for r in load_rows() if r["edition"]==args.edition];ids={r["id"] for r in rows}
    panel={}
    for ln in args.file.read_text().splitlines():
        r=json.loads(ln)
        if set(r)!={"id","scores"} or r["id"] in panel or r["id"] not in ids:raise ValueError("unexpected row or ID")
        panel[r["id"]]=r["scores"]
    if not panel:raise ValueError("empty submission")
    print(json.dumps(compare(rows,panel,args.baseline),ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":main()
