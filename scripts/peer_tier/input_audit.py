"""Check anonymous input identity, boundary, explicit grade and forum leaks before scoring."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

import pymupdf
from originals import ROOT,WORK,metadata,read_json,save
from prepare_readers import PDF,TEXT,OUT,norm,section,pdftotext

def check(phase):
    manifest=read_json(OUT/(phase+"_sources.json"))
    pdf_dir,text_dir=PDF,TEXT
    repair=phase.startswith(("repair_","margin_"))
    clean_margin=phase.startswith("margin_")
    if repair:
        from repair_sources import PDF as pdf_dir,TEXT as text_dir,extract
        if clean_margin:pdf_dir,text_dir=WORK/"margin/pdf",WORK/"margin/intro"
    pointers=metadata();papers={r["id"]:r for r in manifest["attempts"]}
    ids=[k for keys in manifest["selected"].values() for k in keys]
    if phase=="main":
        previous=read_json(OUT/"pilot_sources.json")
        previous_ids={k for keys in previous["selected"].values() for k in keys}
        ids=[k for k in ids if k not in previous_ids]
    counts=Counter(norm(p["title"]) for p in pointers.values())
    qa=[];fail={}
    for k in ids:
        rec=papers[k];path=pdf_dir/(k+".pdf");text=(text_dir/(k+".txt")).read_text()
        checks={"pdf":sha256(path.read_bytes()).hexdigest()==rec["sha256"],
                "text":sha256(text.encode()).hexdigest()==rec["text_sha256"],
                "unique_title":counts[norm(pointers[k]["title"])]==1,
                "no_id": k not in text,
                "no_title":norm(pointers[k]["title"]) not in norm(text),
                "no_header":not re.search(r"ICLR\s*2026|under double.blind review|anonymous authors|openreview\.net/(?:forum|pdf)",text,re.I),
                "boundary":norm(rec["start"][1]).endswith(("introduction","motivation","background")) and rec["end"][1].lstrip().startswith("2"),
                "time_route":rec["evidence_route"].startswith(("Nov12","Nov17","Dec16/24"))}
        if repair:
            with pymupdf.open(path) as doc:
                rebuilt,reason=extract(doc,pointers[k]["title"],clean_margin)
            checks["typographic_sections"]=not reason and rebuilt["text"]==text and rebuilt["end"]==rec["end"]
            if clean_margin:checks["line_numbers_excluded"]=(not reason and rebuilt["margins"]==rec["margins"]
                and all(m["right"]<m["cut"] and m["count"]>=8 for m in rec["margins"]))
        if not all(checks.values()):fail[k]=[n for n,v in checks.items() if not v]
        qa.append(dict(id=k,checks=checks))
    sample=sorted([r for r in qa if r["id"] not in fail],key=lambda x:sha256(("page-readback|"+x["id"]).encode()).hexdigest())[:6]
    tiles=[]
    curr=WORK/"qa"/phase;curr.mkdir(parents=True,exist_ok=True)
    from PIL import Image,ImageDraw
    for entry in sample:
        k=entry["id"];rec=papers[k]
        with pymupdf.open(pdf_dir/(k+".pdf")) as doc:
            sheet=Image.new("RGB",(570,428),"white")
            draw=ImageDraw.Draw(sheet);draw.text((7,2),k+"  "+str(rec["pages"]),fill="black")
            for i,pageno in enumerate((1,rec["start"][0],rec["end"][0])):
                page=doc[pageno-1]
                if i==0:rect=pymupdf.Rect(50,35,page.rect.width-25,202)
                elif repair:
                    y=rec["heading_boxes"][i-1][0]
                    rect=pymupdf.Rect(40,max(20,y-14),page.rect.width-20,min(page.rect.height,y+100))
                else:
                    heading=rec["start" if i==1 else "end"][1]
                    words=page.get_text("words")
                    needle=norm(re.sub(r"^\s*\d+\.?\s*","",heading))
                    y=None
                    blocks=page.get_text("blocks")
                    for block in blocks:
                        if any(needle and needle in norm(l) for l in str(block[4]).splitlines()):
                            y=block[1];break
                    if y is None:
                        pix=page.get_pixmap(matrix=pymupdf.Matrix(.6,.6))
                        rect=None
                    else:rect=pymupdf.Rect(40,max(20,y-14),page.rect.width-20,min(page.rect.height,y+100))
                if rect is not None:pix=page.get_pixmap(matrix=pymupdf.Matrix(1.15,1.15),clip=rect)
                crop=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
                crop.thumbnail((558,134));sheet.paste(crop,(5,15+i*136))
            sheet.save(curr/(k+".png"));tiles.append(sheet)
    if tiles:
        contact=Image.new("RGB",(1140,428*((len(tiles)+1)//2)),"#dadada")
        for i,s in enumerate(tiles):contact.paste(s,(i%2*570,i//2*428))
        contact.save(curr/"contact.png")
    result=dict(n=len(qa),excluded=fail,checks=qa,rendered_ids=[r["id"] for r in sample])
    save(OUT/(phase+"_input_audit.json"),result)
    print(phase,len(qa),"quarantined",fail,"contact",curr/"contact.png")

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("phase",choices=["main","pilot","repair_pilot","repair_main","margin_pilot","margin_main"])
    check(parser.parse_args().phase)

