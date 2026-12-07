"""Compare individual rating vectors with preserved, pre-migration public Git revisions."""
import hashlib
import json
from statistics import fmean
from urllib.request import Request, urlopen

from assemble import DIRECTORY
from score import OUT,evaluate,load_rows

ARCHIVES = {
    2024: ("fb54aadbcae7c0395651d1f88b2d64169f4ef528","2024-01-30","iclr/iclr2024/iclr2024.11102023.json","2024-01-15"),
    2025: ("311cb046e2412d511a8072b8dc8e71356432d73d","2024-11-13","venues/iclr/iclr2025/iclr2025.11122024.json","2025-01-22"),
    2026: ("8e4f103760f99693c24c2dcdd8e9732a7d482274","2025-11-13","venues/iclr/iclr2026/iclr2026.11132025.02.json","2026-01-25"),
}


def main():
    rows=load_rows();out={}
    for y,(revision,dated,path,decision) in ARCHIVES.items():
        url=f"https://raw.githubusercontent.com/papercopilot/openreview/{revision}/{path}"
        dest=DIRECTORY/f"original-early-{y}.json"
        if not dest.exists():
            with urlopen(Request(url,headers={"User-Agent":"PeerTierResearch/1.0"}),timeout=90) as resp:
                raw=resp.read()
            if raw.startswith(b"version https://git-lfs"):
                source=f"https://media.githubusercontent.com/media/papercopilot/openreview/{revision}/{path}"
                expected=raw.decode().split("oid sha256:")[1].splitlines()[0]
                with urlopen(source,timeout=90) as resp:raw=resp.read()
                assert hashlib.sha256(raw).hexdigest()==expected
            tmp=dest.with_suffix(".part");tmp.write_bytes(raw);tmp.replace(dest)
        raw=dest.read_bytes(); records=json.loads(raw)
        early={r["id"]:r["rating"] for r in records}
        selected=[r for r in rows if r["edition"]==f"ICLR {y}" and r["status"]=="included"]
        for r in selected:
            scores=[float(v) for v in str(early[r["id"]]).split(";") if v and v!="None" and float(v)>0]
            assert scores==r["early"],r["id"]
        out[y]=dict(url=url,commit_url=f"https://github.com/papercopilot/openreview/commit/{revision}",
                    archive_date=dated,decision_date=decision,predecision_public_git=dated<decision,
                    n=len(selected),same_individual_rating_vectors=len(selected),sha256=hashlib.sha256(raw).hexdigest())
        print(y,len(selected),"early public timestamp",dated<decision,flush=True)
    rev="d0161eba1a8fd8ec4241064a81e2e906d6a7aaf3"
    url=f"https://raw.githubusercontent.com/papercopilot/paperlists/{rev}/iclr/iclr2024.json"
    path=DIRECTORY/"independent-2024-nov11.json"
    if not path.exists():
        with urlopen(url,timeout=90) as resp:content=resp.read()
        tmp=path.with_suffix(".part");tmp.write_bytes(content);tmp.replace(path)
    raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()=="ccb72e76c5e014f6c65254407bf8436b7ad93b54256adee102cf3947137bb043"
    by_id={r["id"]:r for r in json.loads(raw)}
    prior=[r for r in rows if r["edition"]=="ICLR 2024" and r["status"]=="included"]
    sample={r["id"]:[float(v) for v in str(by_id[r["id"]]["rating"]).split(";") if v and v!="None" and float(v)>0] for r in prior}
    vals={k:fmean(scores) for k,scores in sample.items() if scores}
    out[2024]["separately_timestamped_snapshot"]=dict(url=url,commit_url=f"https://github.com/papercopilot/paperlists/commit/{rev}",
        archive_date="2023-11-11",individual_ratings=sample,n=len(vals),identical=sum(r["early"]==sample[r["id"]] for r in prior),
        ranking=evaluate(prior,vals,"early alternate 2024")[0])
    (OUT/"early_provenance.json").write_text(json.dumps(out,indent=2)+"\n")


if __name__=="__main__":main()
