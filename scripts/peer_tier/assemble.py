"""Build per-paper evidence from allowlisted historical data and public program records."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs, urlparse

from fetch_public import DIRECTORY, ROOT, URLS

OUT = ROOT / "reports/peer_tier_benchmark"
HIST = ROOT / "local/historical400"
ORIGINAL = Path.home() / "Downloads/Intro/Introduction_Conference_Audit.json"
EXPECTED = {
    ORIGINAL:"831ceccd9e035fe45778a24f85616b5ad434fa16315159969eec0571893a2022",
    HIST/"results/papers.jsonl":"c5d02b40554ec6fc49222ad5ec0bf23d8f6026815dfb1598a2eb2fb13207b3ae",
    HIST/"work/allnotes.json":"73d0d9845d93c1d480136e9baea47622bc51b96860894d53311cb75c7b6ca1bc",
    HIST/"work/arcade-ref.json":"0aabf1b585901ffbc20d8b7d8112c6147f4347ecd958fc6bf64bb8e8f716aa1b",
}
for name,hex_ in {
    "early-2024.zst":"799cdbec9fe7eb852466af49273405b124af142597ed0884892ce51935da2077",
    "early-2025.zst":"7e206dc385d9ca3af7975b525c9965e4af7f887e1954eb7904434dad0594e96b",
    "early-2026.zst":"6d3712d40c87273d531addded73f3f360b36735cc633bf278ea03a402e0f9640",
    "program-2024.json":"23f4d0512a8d9d65b3b4e4908201416f0e343b188f85d33f3cf6a8d1b22f969a",
    "program-2025.json":"ebd6fa23d9ca54628eb715885756bf7e5addf72db134648dc683251678f86a70",
    "program-2026.json":"064c43404a720a56ae51831dd6db48bfb58ec79f300f29b8d7cc8f889fcf1aca",
    "final-2026.zst":"3f67e1bd67def1174a79f26c06940d6bfe532e8ea31625b85cb8f20352c4d41c",
}.items(): EXPECTED[DIRECTORY/name]=hex_


def load(path):
    return json.loads(path.read_text())


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n")


def records(path):
    with subprocess.Popen(["zstd","-dc",str(path)],stdout=subprocess.PIPE) as proc:
        for line in proc.stdout:
            yield json.loads(line)
        if proc.wait():
            raise ValueError(f"zstd decode failed: {path.name}")


def forum_url(key):
    return "https://openreview.net/forum?id="+key


def grade(text):
    norm=text.strip().lower()
    for k,n in (("oral",2),("spotlight",1),("poster",0),("notable top 5%",2),("notable top 25%",1)):
        if norm.endswith(k) or norm.endswith(k+")"):return n
    return None


def official(year):
    path=DIRECTORY/f"program-{year}.json"
    data=load(path)
    assert len(data["results"])==data["count"] and data.get("next") is None
    rows={}
    skipped=Counter()
    for e in data["results"]:
        if e["eventtype"]!="Poster":
            skipped["parallel_event"]+=1
            continue
        url=e.get("paper_url") or ""
        link=parse_qs(urlparse(url).query).get("id",[])
        if (urlparse(url).hostname not in {"openreview.net","www.openreview.net"}
                or len(link)!=1 or not re.fullmatch(r"[\w-]+",link[0])):
            skipped["no_forum"]+=1
            continue
        if year==2026 and e.get("sourceurl")!=f"https://openreview.net/group?id=ICLR.cc/{year}/Conference":
            skipped["other_track"]+=1
            continue
        g=grade(e["decision"])
        if g is None:
            skipped["ungraded"]+=1
            continue
        key=link[0]
        if key in rows:
            raise ValueError(f"{year}: duplicate poster event for forum {key}")
        rows[key]={"grade":g,"decision":e["decision"],"event":"https://iclr.cc"+e["virtualsite_url"],
                   "submission_number":e["sourceid"]}
    return rows,dict(total_events=len(data["results"]),paper_events=len(rows),excluded=dict(skipped))


def early_scores(year, allow):
    result={}
    for r in records(DIRECTORY/f"early-{year}.zst"):
        k=r["id"]
        if k not in allow: continue
        if k in result:raise ValueError(f"duplicate early score: {k}")
        fields=[x for x in str(r.get("rating","")).split(";") if x and x!="None"]
        if any(not re.fullmatch(r"\d+(?:\.\d+)?",x) for x in fields):
            raise ValueError(f"undocumented review format: {k}")
        scores=[float(x) for x in fields]
        if any(x<0 or x>10 for x in scores):raise ValueError(f"invalid score: {k}")
        if str(r.get("track","main")).lower()!="main":raise ValueError(f"unexpected early track: {k}")
        result[k]=[x for x in scores if x>0]
    return result


def historical(programs):
    original=load(ORIGINAL)
    manuscript={r["forum_id"]:r for r in original["conference_papers"] if r["main"]}
    roster=[json.loads(s) for s in (HIST/"results/papers.jsonl").read_text().splitlines()]
    notes=load(HIST/"work/allnotes.json")
    check=load(HIST/"work/arcade-ref.json")
    assert {r["forum_id"] for r in roster}==manuscript.keys()==notes.keys()==check.keys()
    early={year:early_scores(year,{r["forum_id"] for r in roster if r["venue"]=="ICLR" and r["year"]==year})
           for year in (2024,2025)}
    output=[]
    for p in roster:
        key=p["forum_id"]; r=manuscript[key]
        y=p["year"]; v=p["venue"]; g=p["sample_group"]
        if g=="Reject":continue
        assert r["venue"]==v and r["year"]==y and r["group"]==g and r["title"]==p["title"]
        rank={"Top-5%":2,"Top-25%":1,"Oral":2,"Spotlight":1,"Poster":0}[g]
        if check[key]["paper_openreview_id"]!=key or grade(check[key]["paper_decision"])!=rank:
            raise ValueError(f"presentation decision differs: {key}")
        prog=programs.get(y,{}).get(key) if v=="ICLR" else None
        if v=="ICLR" and y>=2024 and (prog is None or prog["grade"]!=rank):
            raise ValueError(f"official program differs: {key}")
        primary,secondary=(r["reads"][r[k]]["d"] for k in ("primary","secondary"))
        if (any(len(x)!=5 or any(type(i)!=int or not 0<=i<=3 for i in x) for x in [primary,secondary])
                or sum(primary)!=r["primary_score"] or sum(secondary)!=r["secondary_score"]
                or (sum(primary)+sum(secondary))/2!=r["score"]):
            raise ValueError(f"historical reader score mismatch: {key}")
        off=notes[key]
        assert set(off)==set(p["review_note_ids"])
        vals=[]
        field="recommendation" if y==2023 else "rating"
        for nid,note in off.items():
            if (note["id"]!=nid or note["forum"]!=key or note["review_venue"]!=f"{v}.cc/{y}/Conference"):
                raise ValueError(f"review edition mismatch: {key}")
            matches=re.findall(r"^"+field+r":[ \t]*(\d+(?:\.\d+)?)(?=[:\s]|$)",note["text"],re.I|re.M)
            if len(matches)>1:raise ValueError(f"ambiguous review field: {nid}")
            if matches:
                value=float(matches[0])
                if not 1<=value<=10:raise ValueError(f"unknown review scale: {key}")
                vals.append(value)
        output.append(dict(id=key,edition=f"{v} {y}",grade=rank,label=g,status="included",forum=forum_url(key),
                           event=prog["event"] if prog else r["status_source"],intro=r["primary_score"],
                           second=r["secondary_score"],both=r["score"],intro_sha256=r["text_sha256_blind"],
                           input_version=r["version"],early=early.get(y,{}).get(key,[]) if v=="ICLR" else [],
                           final=vals,review_ids=sorted(off),normalized_decision=check[key]["paper_decision"]))
    assert len(output)==360
    return output


def external(program):
    early=early_scores(2026,set(program))
    labels={}
    for r in records(DIRECTORY/"final-2026.zst"):
        if r["id"] not in program: continue
        if r["id"] in labels:raise ValueError("duplicate final forum")
        labels[r["id"]]=r.get("status","")
    output=[]
    for k,a in program.items():
        check=labels.get(k,"missing")
        status="included" if grade(check)==a["grade"] else "conflict_or_missing_decision"
        output.append(dict(id=k,edition="ICLR 2026",grade=a["grade"],label=a["decision"],status=status,
                           forum=forum_url(k),event=a["event"],normalized_decision=check,early=early.get(k,[])))
    return output


def main():
    from hashlib import file_digest
    checks={}
    for path,expected in EXPECTED.items():
        with path.open("rb") as f:digest=file_digest(f,"sha256").hexdigest()
        if digest!=expected:raise ValueError(f"source fingerprint mismatch: {path.name} {digest}")
        checks[path.name]=dict(sha256=digest,url=URLS.get(path.name,(None,None))[0])
    programs={}; counts={}
    for y in (2024,2025,2026):
        programs[y],counts[y]=official(y)
    rows=historical(programs)+external(programs[2026])
    ids=[r["id"] for r in rows]
    if len(set(ids))!=len(ids):raise ValueError("overlapping cohort IDs")
    serialized="".join(json.dumps(r,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n"
                       for r in sorted(rows,key=lambda a:(a['edition'],a['id'])))
    (OUT/"papers.jsonl").write_text(serialized)
    write_json(OUT/"sources.json",dict(files=checks,program_import=counts,papers_sha256=sha256(serialized.encode()).hexdigest(),
              archive="https://github.com/papercopilot/openreview/tree/d1108198e1858092e51ad7b3e0a602fce5c0b16d",
              historical_review_source="local/historical400/results/README.md",
              published_2026_factsheet="https://media.iclr.cc/Conferences/ICLR2026/ICLR2026_Fact_Sheet.pdf"))
    print(dict(Counter((r["edition"],r["status"]) for r in rows)))


if __name__=="__main__":
    main()
