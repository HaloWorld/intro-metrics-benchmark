"""Secondary check: compare papers in the same author-declared pre-decision subject area."""
import argparse
from collections import defaultdict
import hashlib
import json
from statistics import fmean

import numpy as np
from score import BLIND_PHASES, OUT, ROOT, ci, concordance, load_rows, named_rng


def summarize(rows, labels, values, key):
    buckets=defaultdict(lambda:[[],[]])
    for r in rows:
        k=r["id"]
        if labels.get(k) and k in values:
            buckets[labels[k]][r["grade"]==2].append(values[k])
    rng=named_rng("within subject "+key)
    bank=np.zeros(9999);wins=0.;pairs=0;metadata={}
    for area,(low,high) in sorted(buckets.items()):
        count=len(low)*len(high)
        one={"poster":len(low),"oral":len(high),"pairs":count,"rank":None}
        if count:
            edges,codes=np.unique(low+high,return_inverse=True)
            a,b=(np.bincount(v,minlength=len(edges)) for v in (codes[:len(low)],codes[len(low):]))
            p=float(concordance(b,a));one["rank"]=p
            la=rng.multinomial(len(low),a/len(low),size=len(bank))
            hb=rng.multinomial(len(high),b/len(high),size=len(bank))
            wins+=p*count;bank+=concordance(hb,la)*count;pairs+=count
        metadata[area]=one
    return dict(n_input=len(values),n_common=sum(v["poster"]+v["oral"] for v in metadata.values() if v["pairs"]),
                matched_pairs=pairs,value=wins/pairs if pairs else None,ci=ci(bank/pairs) if pairs else None,areas=metadata)


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--rebuild-labels",action="store_true");args=parser.parse_args()
    rows=[r for r in load_rows() if r["edition"]=="ICLR 2026" and r["status"]=="included"]
    path=OUT/"areas_2026.json"
    if args.rebuild_labels:
        raw=(ROOT/"local/peer-tier-benchmark/sources/original-early-2026.json").read_bytes()
        prov=json.loads((OUT/"early_provenance.json").read_text())["2026"]
        assert hashlib.sha256(raw).hexdigest()==prov["sha256"]
        ids={r["id"] for r in rows}
        labels={r["id"]:(r.get("primary_area") or "").strip() for r in json.loads(raw) if r["id"] in ids}
        path.write_text(json.dumps(labels,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n")
    labels=json.loads(path.read_text())
    result={"early_population":summarize(rows,labels,{r["id"]:fmean(r["early"]) for r in rows if r["early"]},"population")}
    for phase in BLIND_PHASES:
        file=OUT/(phase+"_readings.json")
        if not file.exists():continue
        readings=json.loads(file.read_text())["rows"]
        result[phase]={m:summarize(rows,labels,{v["id"]:v[m] for v in readings if v["valid"]},phase+m) for m in ["peer_score","rubric"]}
    (OUT/"area_sensitivity.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":main()
