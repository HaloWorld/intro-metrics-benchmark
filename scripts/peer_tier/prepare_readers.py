"""Prepare time-stamped, hash-matched introduction packets without sending model calls."""
import argparse
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
import zlib
import struct

from originals import CACHE,WORK,ROOT,SRC,PRISM,SIMON,december_files,enumerate_zip,metadata,remote,save,read_json
sys.path.insert(0,str(ROOT/"scripts"))
from corpus import pdftotext

OUT=ROOT/"reports/peer_tier_benchmark"
PREP=WORK/"prep"
PDF=CACHE/"pdf"
TEXT=CACHE/"intro"
ZIPS={"3d.zip":SIMON,"mllm.zip":SIMON,"rl.zip":SIMON,"ICLR_2026_wpdf.zip":PRISM}
DIGEST=lambda b:hashlib.sha256(b).hexdigest()


def norm(s):return "".join(c for c in unicodedata.normalize("NFKC",s).casefold() if c.isalnum())


def section(pdf,title):
    result=subprocess.run([pdftotext(),"-layout","-f","1","-l","8",str(pdf),"-"],capture_output=True,timeout=45,check=True)
    pages=result.stdout.decode("utf-8").split("\f")
    lines=[]
    for num,page in enumerate(pages,1):
        for line in page.splitlines():
            x=re.sub(r"^\s*\d{3,4}(?:\s{2,}|\s*$)","",line).strip()
            x=re.sub(r"\s{3,}\d{3,4}\s*$","",x).strip()
            if (not x or re.fullmatch(r"[0-9]{1,4}",x) or
                 re.search(r"under (?:double.blind )?review as|under review (?:at|for)|published as a conference paper|submitted to the .*conference on learning representations",x,re.I)
                 or norm(x)==norm(title)):continue
            lines.append((num,x))
    start=next((i for i,(n,x) in enumerate(lines) if n<=3 and norm(x) in
                {"1introduction","iintroduction","introduction","1introductionandmotivation","1introductionandbackground"}),None)
    if start is None:return None,"no introduction heading"
    def next_heading(x):
        return (re.match(r"^2\.?\s+[A-Z]",x) and 2<len(x)<110 and not x.endswith((".",",",";",":","?","!"))
                and not re.match(r"^2\s+(We |The (?:number|average|model) |Figure |Table )",x))
    end=next((i for i in range(start+4,len(lines)) if next_heading(lines[i][1])),None)
    if end is None:return None,"no verified second-section boundary"
    lines_in=lines[start+1:end]
    body="\n".join(x for _,x in lines_in)
    body=re.sub(r"(?:https?://|www\.)\S+","[link removed]",body,flags=re.I)
    body=re.sub(r"\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b","[email removed]",body)
    if re.search(r"\b(?:accepted (?:at|to|as)|oral presentation at|spotlight (?:at|paper at)|best.paper award at)\b",body,re.I):
        return None,"potential explicit decision in introduction"
    if not 120<=len(body.split())<=3500:return None,"section length outside traceable range"
    return dict(text=body,start=lines[start],end=lines[end],pages=sorted({n for n,_ in lines_in}),words=len(body.split())),None


def fetch_member(repo,name,row):
    _,offset,comp,size,method,crc=row
    if comp>35*(1<<20) or size>48*(1<<20):raise ValueError("oversized member")
    rf=remote(repo,name);rf.seek(offset)
    block=rf.read(30+65535+comp)
    if block[:4]!=b"PK\x03\x04":raise ValueError("invalid ZIP member")
    n,e=struct.unpack_from("<HH",block,26);start=30+n+e;payload=block[start:start+comp]
    if method not in [0,8]:raise ValueError("unsupported ZIP method")
    raw=zlib.decompress(payload,-15) if method==8 else payload
    if len(raw)!=size or zlib.crc32(raw)&0xffffffff!=crc:raise ValueError("ZIP checksum differs")
    return raw


def indexes():
    lookups={}
    for name,repo in ZIPS.items():
        tab=defaultdict(list)
        for row in enumerate_zip(repo,name):
            stem=Path(row[0]).stem
            tab[stem if repo==PRISM else norm(stem)].append(row)
        lookups[name]=tab
    return lookups


def one(args):
    key,info,tables,checks_version,unique_title=args
    dest=PREP/(key+".json")
    if dest.exists():
        past=read_json(dest)
        if (past["status"]=="ok" or (past.get("checks_version")==checks_version and past["status"]!="transport failure")):return past
    past=read_json(dest) if dest.exists() else {}
    record=dict(id=key,status="no verified pre-decision archived PDF",attempts=[],checks_version=checks_version)
    if not info:
        record["status"]="no pre-decision PDF pointer"
        save(dest,record);return record
    record["registered_sha1"]=info["sha1"]
    dated=None
    best=None
    for name,tab in tables.items():
        if name.startswith("group_") and dated is not None:break
        matches=tab.get(key if ZIPS[name]==PRISM else norm(info["title"]),[])
        if len(matches)!=1:continue
        row=matches[0]
        previous=next((a for a in past.get("attempts",[]) if a.get("archive")==name and "sha1" in a),None)
        if ZIPS[name]==PRISM and previous and previous["sha1"]!=info["sha1"]:
            record["attempts"].append(previous)
            continue
        try:
            raw=fetch_member(ZIPS[name],name,row)
        except (OSError,ValueError) as exc:
            record["attempts"].append(dict(archive=name,error=str(exc)[:130]));continue
        got=hashlib.sha1(raw).hexdigest()
        record["attempts"].append(dict(archive=name,sha1=got))
        if got==info["sha1"]:
            best=(raw,name,row,"Nov12 attachment digest")
            break
        if ZIPS[name]!=PRISM and dated is None and unique_title:
            first=subprocess.run([pdftotext(),"-layout","-f","1","-l","1","-","-"],
                                 input=raw,capture_output=True,timeout=30,check=True).stdout.decode()
            # Line numbers are separate margin columns in the anonymous ICLR template.
            first=re.sub(r"(?m)^\s*\d{3,4}(?=\s)","",first)
            if (norm(info["title"]) in norm(first) and
                re.search(r"under review as a conference paper at ICLR 2026",first,re.I) and
                re.search(r"anonymous authors|paper under double.blind review",first,re.I)):
                date="Nov17" if ZIPS[name]==SIMON else "Dec16/24"
                dated=(raw,name,row,date+" frozen anonymous PDF; different Nov12 locator")
    best=best or dated
    if best:
        raw,name,row,route=best
        filename=PDF/(key+".pdf");filename.write_bytes(raw)
        try:sect,err=section(filename,info["title"])
        except (subprocess.SubprocessError,UnicodeError,OSError) as exc:sect,err=None,type(exc).__name__
        record.update(archive=name,member=row[0],sha256=DIGEST(raw),evidence_route=route,
                      archived_pdf_sha1=hashlib.sha1(raw).hexdigest(),
                      nov12_locator="https://openreview.net/pdf/"+info["sha1"]+".pdf")
        if err:
            record.update(status="section excluded",reason=err)
        else:
            body=sect.pop("text")
            (TEXT/(key+".txt")).write_text(body)
            record.update(status="ok",text_sha256=DIGEST(body.encode()),**sect)
    if record["status"]=="no verified pre-decision archived PDF" and any("error" in a for a in record["attempts"]):
        record["status"]="transport failure"
    save(dest,record);return record


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-tier",type=int,choices=[20,200],required=True)
    args=parser.parse_args()
    for p in [PREP,PDF,TEXT]:p.mkdir(parents=True,exist_ok=True)
    detail=2 if args.per_tier==20 else 3
    if detail==3:ZIPS.update(december_files())
    pointers=metadata();tables=indexes()
    title_counts=Counter(norm(v["title"]) for v in pointers.values() if v["title"])
    rows=[json.loads(l) for l in (OUT/"papers.jsonl").read_text().splitlines()]
    rows=[r for r in rows if r["edition"]=="ICLR 2026" and r["status"]=="included"]
    ranks={g:sorted([r["id"] for r in rows if r["grade"]==g], key=lambda k:DIGEST(("intro-tier-2026-v1|"+k).encode()))
           for g in [0,2]}
    selected={g:[] for g in ranks};i={g:0 for g in ranks}
    if args.per_tier==200:
        prior=read_json(OUT/"pilot_sources.json")["selected"]
        for g in ranks:
            selected[g]=list(prior[str(g)])
            locked=set(selected[g])
            ranks[g]=selected[g]+[k for k in ranks[g] if k not in locked]
            i[g]=len(selected[g])
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            tasks=[]
            for g,options in ranks.items():
                if len(selected[g])<args.per_tier:
                    for k in options[i[g]:i[g]+8]:
                        tasks.append((g,k));i[g]+=1
            if not tasks:break
            work=[(k,pointers.get(k),tables,detail,k in pointers and title_counts[norm(pointers[k]["title"])]==1) for _,k in tasks]
            for (g,k),rec in zip(tasks,pool.map(one,work)):
                if rec["status"]=="ok" and len(selected[g])<args.per_tier:selected[g].append(k)
            print("examined",i,"verified",{g:len(s) for g,s in selected.items()},flush=True)
    # Freeze a row-level account of all attempted papers, including failures.
    info=[read_json(PREP/(k+".json")) for g in ranks for k in ranks[g][:i[g]]]
    manifests={k:v for k,v in selected.items()}
    path=OUT/("pilot_sources.json" if args.per_tier==20 else "main_sources.json")
    if args.per_tier==200:
        prior=read_json(OUT/"pilot_sources.json")["selected"]
        if any(manifests[g][:len(prior[str(g)])]!=prior[str(g)] for g in ranks):
            raise ValueError("pilot membership changed")
    save(path,dict(selected=manifests,attempts=info,status_counts=Counter(r["status"] for r in info),
                   seed="intro-tier-2026-v1",sha_pointer_revision="4722a68aee23c0cf5b3543760bbea5cee4b09ffa"))
    print(path,flush=True)


if __name__=="__main__":main()

