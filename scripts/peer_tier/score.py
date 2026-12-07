"""Score frozen per-paper predictions against official within-edition tiers.

Input JSONL requires {"id": <forum ID>, "score": <finite number>}. Missing scores
are retained in the coverage bounds. Use --editions to declare the evaluation
scope up front. No model fitting or tuning is performed.
"""
import argparse
from collections import Counter
import hashlib
from itertools import combinations
import json
from pathlib import Path
from statistics import fmean

import numpy as np
from scipy.stats import mannwhitneyu, spearmanr

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports/peer_tier_benchmark"
SEED = 20261207
DRAWS = 9999
BLIND_PHASES = ("pilot","main","repair_pilot","repair_main","margin_pilot","margin_main")


def load_rows():
    text=(OUT/"papers.jsonl").read_bytes()
    manifest=json.loads((OUT/"sources.json").read_text())
    if hashlib.sha256(text).hexdigest()!=manifest["papers_sha256"]:
        raise ValueError("Evidence rows differ from the frozen file")
    return [json.loads(t) for t in text.splitlines()]


def ci(draws):
    return np.quantile(draws,[.025,.975]).tolist()


def concordance(high, low):
    """Count all cross-grade pairs using score histograms on identical bins."""
    wins=(high*(np.cumsum(low,axis=-1)-.5*low)).sum(axis=-1)
    return wins/(high.sum(axis=-1)*low.sum(axis=-1))


def named_rng(name):
    return np.random.default_rng(int.from_bytes(hashlib.sha256(f"{SEED}:{name}".encode()).digest()[:8],"big"))


def evaluate(rows, values, name, draws=DRAWS):
    # Rows with conflicting external labels are unknown for the point estimate
    # and retained at their program grade for the conservative coverage range.
    tiers=sorted({p["grade"] for p in rows})
    total=[sum(r["grade"]==g for r in rows) for g in tiers]
    groups=[np.array([values[r["id"]] for r in rows if r["grade"]==g and r["status"]=="included"
                      and values.get(r["id"]) is not None],float) for g in tiers]
    sizes=[len(g) for g in groups]
    pairs=list(combinations(range(len(tiers)),2))
    result=dict(total=sum(total),n=sum(sizes),by_grade={str(g):[n,t] for g,n,t in zip(tiers,sizes,total)},pairs=[])
    if not all(sizes):
        # A macro point is undefined if even one grade is completely unscored.
        limits=[]
        for lo,hi in pairs:
            fraction=sizes[hi]*sizes[lo]/(total[hi]*total[lo])
            p=(mannwhitneyu(groups[hi],groups[lo]).statistic/(sizes[hi]*sizes[lo])) if fraction else 0
            limits.append([fraction*p,fraction*p+1-fraction])
        result.update(value=None,ci=None,p=None,coverage_bounds=np.mean(limits,axis=0).tolist())
        return result,None
    merged=np.concatenate(groups)
    if not np.isfinite(merged).all():raise ValueError("non-finite score")
    levels,codes=np.unique(merged,return_inverse=True)
    limits=np.r_[0,np.cumsum(sizes)]
    hist=[np.bincount(codes[l:h],minlength=len(levels)) for l,h in zip(limits,limits[1:])]
    rng=named_rng(name)
    chunk=max(1,min(draws,350000//max(len(levels),1)))
    bank=[np.empty(draws) for _ in pairs]
    for start in range(0,draws,chunk):
        batch=min(chunk,draws-start)
        boots=[rng.multinomial(n,v/n,size=batch) for n,v in zip(sizes,hist)]
        for b,(l,h) in zip(bank,pairs):
            b[start:start+batch]=concordance(boots[h],boots[l])
    bounds=[]; point=[]
    for (low,high),b in zip(pairs,bank):
        p=float(concordance(hist[high],hist[low]))
        ties=int(np.dot(hist[high],hist[low]))
        wins=int(np.dot(hist[high],np.cumsum(hist[low])-hist[low]))
        total_pairs=sizes[high]*sizes[low]
        assert abs(p-mannwhitneyu(groups[high],groups[low],method="asymptotic").statistic/(sizes[high]*sizes[low]))<1e-12
        weights=sizes[low]*sizes[high]/(total[low]*total[high])
        pair_bounds=[weights*p,weights*p+1-weights]
        result["pairs"].append(dict(high=tiers[high],low=tiers[low],n=[sizes[high],sizes[low]],
                                    value=p,ci=ci(b),coverage_bounds=pair_bounds,
                                    higher_wins=wins,score_ties=ties,lower_wins=total_pairs-wins-ties,
                                    total_pairs=total_pairs))
        bounds.append(pair_bounds);point.append(p)
    avg=float(np.mean(point));bootstrap=np.mean(bank,axis=0)
    # Conditional permutation of scores across papers; preserves all observed ties.
    merged_hist=sum(hist)
    if len(hist)==2:
        null=np.empty(draws)
        for start in range(0,draws,chunk):
            batch=min(chunk,draws-start)
            h=rng.multivariate_hypergeometric(merged_hist,sizes[1],size=batch)
            null[start:start+batch]=concordance(h,merged_hist-h)
    else:
        null=np.zeros(draws)
        for i in range(draws):
            shuffled=rng.permutation(codes)
            hs=[np.bincount(shuffled[l:h],minlength=len(levels)) for l,h in zip(limits,limits[1:])]
            null[i]=np.mean([concordance(hs[h],hs[l]) for l,h in pairs])
    result.update(value=avg,ci=ci(bootstrap),p=float((1+(null>=avg-1e-12).sum())/(draws+1)),
                  coverage_bounds=np.mean(bounds,axis=0).tolist(),missing=len(rows)-sum(sizes))
    return result,bootstrap


def benchmark():
    rows=load_rows(); results={}; banks={}
    for edition in sorted({r["edition"] for r in rows}):
        part=[r for r in rows if r["edition"]==edition]
        columns={"early":{r["id"]:fmean(r["early"]) for r in part if r["early"]}}
        if edition!="ICLR 2026":
            columns.update({k:{r["id"]:r[k] for r in part} for k in ("intro","second","both")})
            columns["final"]={r["id"]:fmean(r["final"]) for r in part if r["final"]}
        results[edition]={}
        for key,vals in columns.items():
            summary,bs=evaluate(part,vals,edition+key)
            results[edition][key]=summary
            if bs is not None:banks[edition,key]=bs
        if "intro" in columns:
            x=[r["intro"] for r in part];y=[r["second"] for r in part]
            results[edition]["repeat"]=dict(n=len(x),equal=sum(a==b for a,b in zip(x,y)),
               within_one=sum(abs(a-b)<=1 for a,b in zip(x,y)),rho=float(spearmanr(x,y).statistic))
    panels=["ICLR 2024","ICLR 2025","NeurIPS 2024","NeurIPS 2025"]
    macro={}
    for field in ["intro","second","both"]:
        combo=[results[e][field]["value"] for e in panels]
        macro[field]=dict(editions=panels,n=sum(results[e][field]["n"] for e in panels),
                          value=float(np.mean(combo)),ci=ci(np.mean([banks[e,field] for e in panels],axis=0)))
    return dict(editions=results,historical_four_editions=macro,seed=SEED,draws=DRAWS)


def score_file(path,editions):
    rows=load_rows()
    allow={r["edition"] for r in rows}
    if not editions or set(editions)-allow:raise ValueError(f"declare editions from {sorted(allow)}")
    rows=[r for r in rows if r["edition"] in editions]
    ids={r["id"] for r in rows}
    values={}
    for line in path.read_text().splitlines():
        z=json.loads(line)
        if set(z)!={"id","score"} or z["id"] in values or z["id"] not in ids:
            raise ValueError("duplicate, unknown paper ID or extra prediction field")
        if type(z["score"]) not in (int,float) or not np.isfinite(z["score"]):
            raise ValueError("scores must be finite numbers")
        values[z["id"]]=z["score"]
    return {e:evaluate([r for r in rows if r["edition"]==e],values,"candidate "+e)[0] for e in editions}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions",type=Path);parser.add_argument("--editions",nargs="+")
    args=parser.parse_args()
    if args.predictions:
        print(json.dumps(score_file(args.predictions,args.editions),ensure_ascii=False,indent=2))
    else:
        data=benchmark()
        (OUT/"results.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
        for e,d in data["editions"].items():
            print(e,{k:(v["n"],round(v["value"],3) if v["value"] is not None else None) for k,v in d.items() if k!="repeat"})


if __name__=="__main__":
    main()

