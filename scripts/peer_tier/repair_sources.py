"""Prepare the separately frozen, typography-checked anonymous inputs for the second pilot."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1, sha256
import re
import unicodedata

import pymupdf

from originals import DEC_HIGH, DEC_LOW, PRISM, SIMON, WORK, december_files, metadata, read_json, save
import prepare_readers as first
from score import OUT, load_rows

BASE = WORK / "repair"
PDF, TEXT, PREP = (BASE / n for n in ("pdf", "intro", "prep"))
SEED = "intro-tier-blind-v2|"
FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES


def heads(doc):
    start = None
    for i in range(min(8, len(doc))):
        spans = [s for block in doc[i].get_text("dict", flags=FLAGS)["blocks"]
                 for line in block.get("lines", []) for s in line["spans"]]
        for num in spans:
            token = num["text"].strip().rstrip(".")
            x, y = num["origin"]
            if token not in {"1", "2"} or not 40 < x < 170 or not 10.5 < num["size"] < 17:
                continue
            line = sorted([s for s in spans if abs(s["origin"][1]-y) < 1.6 and s["origin"][0] > x+5],
                          key=lambda s: s["origin"][0])
            if not line or line[0]["origin"][0] - x > 66:
                continue
            content = " ".join(s["text"].strip() for s in line).strip()
            clean = first.norm(content)
            rect = [min(s["bbox"][1] for s in [num]+line), max(s["bbox"][3] for s in [num]+line)]
            record = (i, token+" "+content, rect, x, num["size"], num["font"])
            if start is None:
                if token == "1" and i < 3 and clean in {"introduction","introductionandmotivation","introductionandbackground"}:
                    start = record
                continue
            if (token == "2" and abs(x-start[3]) < 4 and abs(num["size"]-start[4]) < .75
                    and num["font"] == start[5] and 2 < len(clean) < 150 and re.search("[a-zA-Z]{2}", content)
                    and not re.search(r"[|=✓✗\[\]∥]", content)):
                return start, record
    return None


def mask_title(body, title):
    match = first.norm(title)
    if not match:
        raise ValueError("missing title")
    indices, letters = [], []
    for i, char in enumerate(body):
        for c in unicodedata.normalize("NFKC", char).casefold():
            if c.isalnum():
                letters.append(c); indices.append(i)
    normed = "".join(letters)
    spans = [(indices[m.start()], indices[m.end()-1]+1) for m in re.finditer(re.escape(match),normed)]
    for a,b in reversed(spans):
        body = body[:a]+"[paper title removed]"+body[b:]
    if match in first.norm(body):
        raise ValueError("title masking failed")
    return body, len(spans)


def extract(doc, title):
    found = heads(doc)
    if found is None: return None, "unverified section boundaries"
    start, end = found
    page_texts = []
    for i in range(start[0], end[0]+1):
        page = doc[i]
        top = start[2][1]+.5 if i == start[0] else 28
        bottom = end[2][0]-.5 if i == end[0] else page.rect.height-36
        if bottom <= top:continue
        clip = pymupdf.Rect(max(25,start[3]-30),top,page.rect.width-31,bottom)
        lines = []
        for source in page.get_text("text", sort=True, clip=clip).splitlines():
            line = re.sub(r"^\s*\d{3,4}\s{2,}","",source).strip()
            if (not line or re.fullmatch(r"\d{1,4}",line) or
                    re.search(r"under (?:double.blind )?review as|paper under double.blind review|anonymous authors",line,re.I)):
                continue
            lines.append(line)
        if lines: page_texts.append((i+1,"\n".join(lines)))
    text = "\n".join(t for _,t in page_texts)
    def join(m):
        head,tail=m.groups()
        hyphen = "-" if head.lower() in {"high","low","self","semi","cross","long","short","state","task","non","end","fine","real"} else ""
        return head+hyphen+tail
    text, joins = re.subn(r"\b([a-zA-Z]+)-\s*\n\s*([a-z]+)\b",join,text)
    text = re.sub(r"(?:https?://|www\.)\S+","[link removed]",text,flags=re.I)
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b","[email removed]",text)
    text, masked = mask_title(text,title)
    if re.search(r"\bICLR\s*2026\b|\b(?:accepted (?:at|to|as)|oral presentation at|spotlight (?:at|paper at)|best.paper award at)\b",text,re.I):
        return None,"explicit venue or outcome in input"
    if not 120 <= len(text.split()) <= 3500:return None,"unusable section length"
    return dict(text=text, start=[start[0]+1,start[1]],end=[end[0]+1,end[1]],
                heading_boxes=[start[2],end[2]],pages=[i for i,_ in page_texts],words=len(text.split()),
                title_masks=masked,line_wrap_joins=joins),None


def acquire(job):
    key, ptr, unique, tables, repos = job
    checkpoint=PREP/(key+".json")
    if checkpoint.is_file():
        return read_json(checkpoint)
    rec=dict(id=key,status="no eligible anonymous PDF",attempts=[])
    if not ptr or not unique:
        rec["status"]="absent or ambiguous early identity"
        save(checkpoint,rec);return rec
    rec["registered_sha1"]=ptr["sha1"]
    for name, repo in repos.items():
        match=tables[name].get(key if repo==PRISM else first.norm(ptr["title"]),[])
        if len(match)!=1:continue
        try:
            raw=first.fetch_member(repo,name,match[0])
            digest=sha1(raw).hexdigest()
            rec["attempts"].append(dict(archive=name,sha1=digest))
            if repo==PRISM and digest!=ptr["sha1"]:continue
            with pymupdf.open(stream=raw,filetype="pdf") as doc:
                front=doc[0].get_text()
                front=re.sub(r"(?m)^\s*\d{3,4}\s*$","",front)
                if (first.norm(ptr["title"]) not in first.norm(front)
                    or not re.search(r"under review as a conference paper at ICLR 2026",front,re.I)
                    or not re.search(r"anonymous authors|paper under double.blind review",front,re.I)):continue
                part,err=extract(doc,ptr["title"])
            if err:
                rec["attempts"][-1]["input_exclusion"]=err
                continue
            text=part.pop("text")
            if key in text:continue
            route=("Nov12 attachment digest" if digest==ptr["sha1"] else
                   ("Nov17" if repo==SIMON else "Dec16/24")+" frozen anonymous PDF; different Nov12 locator")
            (PDF/(key+".pdf")).write_bytes(raw); (TEXT/(key+".txt")).write_text(text)
            rec.update(status="ok",archive=name,member=match[0][0],sha256=sha256(raw).hexdigest(),
                       archived_pdf_sha1=digest,evidence_route=route,text_sha256=sha256(text.encode()).hexdigest(),
                       nov12_locator="https://openreview.net/pdf/"+ptr["sha1"]+".pdf",**part)
            break
        except (OSError,ValueError,RuntimeError) as exc:
            rec["attempts"].append(dict(archive=name,error=str(exc)[:160]))
    if rec["status"]!="ok" and any("error" in a for a in rec["attempts"]):rec["status"]="source retrieval failure"
    save(checkpoint,rec);return rec


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("phase",choices=["repair_pilot","repair_main"])
    phase=parser.parse_args().phase
    for p in [PDF,TEXT,PREP]:p.mkdir(parents=True,exist_ok=True)
    old=read_json(OUT/"pilot_sources.json")
    locked={k for g in old["selected"].values() for k in g}
    old_attempts={r["id"] for r in old["attempts"]}
    if phase=="repair_main":
        if not read_json(OUT/"repair_pilot_readings.json")["technical_pass"]:raise ValueError("second pilot did not pass")
        prev=read_json(OUT/"repair_pilot_sources.json")
        locked.update(k for g in prev["selected"].values() for k in g)
        # Source failures already encountered during the pilot cannot be replaced by another outcome.
        locked.update(r["id"] for r in prev["attempts"] if r["status"]!="ok")
    n=20 if phase=="repair_pilot" else 160
    pointers=metadata();counts=Counter(first.norm(v["title"]) for v in pointers.values())
    repos={name:SIMON for name in ["3d.zip","mllm.zip","rl.zip"]}
    repos.update(dict(sorted(december_files().items())));repos["ICLR_2026_wpdf.zip"]=PRISM
    first.ZIPS=repos;tables=first.indexes()
    rows=[r for r in load_rows() if r["edition"]=="ICLR 2026" and r["status"]=="included" and r["id"] not in locked]
    ranks={g:sorted([r["id"] for r in rows if r["grade"]==g],key=lambda k:sha256((SEED+k).encode()).digest()) for g in [0,2]}
    selected={g:[] for g in ranks};pos={g:0 for g in ranks};records=[]
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            jobs=[]
            for g,ordered in ranks.items():
                if len(selected[g])>=n:continue
                for key in ordered[pos[g]:pos[g]+min(8,n-len(selected[g]))]:
                    jobs.append((g,key));pos[g]+=1
            if not jobs:break
            batch=[(k,pointers.get(k),k in pointers and counts[first.norm(pointers[k]["title"])]==1,tables,repos) for _,k in jobs]
            for (g,k),rec in zip(jobs,pool.map(acquire,batch)):
                records.append(rec)
                if rec["status"]=="ok":selected[g].append(k)
            print(phase,"examined",pos,"verified",{g:len(v) for g,v in selected.items()},flush=True)
    save(OUT/(phase+"_sources.json"),dict(selected=selected,attempts=records,seed=SEED,
         status_counts=Counter(r["status"] for r in records),first_pilot_source_only=[r["id"] for r in records if r["id"] in old_attempts]))


if __name__=="__main__":main()
