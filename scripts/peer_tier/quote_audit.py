"""Trace the second-pilot quote failures to physical margin coordinates without changing any answer."""
import json
import re
from pathlib import Path

import pymupdf

from repair_sources import PDF,TEXT,extract,heads,line_margin,metadata
from score import OUT,evaluate,load_rows


def normalize(text):
    return re.sub(r"\s+"," ",text.replace("\u00ad","").replace("’","'").replace("‘","'")).strip().casefold()


def main():
    proto=json.loads((OUT/"repair_pilot_readings.json").read_text())
    sources=json.loads((OUT/"repair_pilot_sources.json").read_text())
    reference=metadata()
    checks=[];keys={r["id"] for r in proto["rows"]}
    evidence_dir=PDF.parent.parent/"qa/repair_quote_pages"
    evidence_dir.mkdir(parents=True,exist_ok=True)
    from PIL import Image,ImageDraw
    tiles=[]
    for row in proto["rows"]:
        k=row["id"];quote=normalize(row["quote"]);old=(TEXT/(k+".txt")).read_text()
        with pymupdf.open(PDF/(k+".pdf")) as doc:
            text_origin=heads(doc)[0][3]
            revised,reason=extract(doc,reference[k]["title"],True)
            assert not reason and revised
            anchored=quote in normalize(revised["text"])
            n_body_numeric=0;n_margin=0;loc=[]
            for pos in revised["margins"]:
                page=doc[pos["page"]-1]
                # No change in the coordinates or membership of numeric tokens wholly
                # inside the scientific body under this margin-only crop.
                numbers=[w for w in page.get_text("words") if re.search(r"\d",w[4]) and w[0]>=text_origin]
                assert all(w[0]>pos["cut"] for w in numbers)
                n_body_numeric+=len(numbers);n_margin+=pos["count"]
                if row["grounded"]:continue
                part=normalize(page.get_text("text",sort=True,clip=pymupdf.Rect(pos["cut"],26,page.rect.width-31,page.rect.height-36)))
                if quote not in part:continue
                qwords=quote.split();found=None
                for split in range(1,len(qwords)):
                    pattern=re.escape(" ".join(qwords[:split]))+r"[\s]*(\d{1,3})\s+"+re.escape(" ".join(qwords[split:]))
                    found=re.search(pattern,normalize(old))
                    if found:break
                if not found:raise ValueError(k+": could not identify line number in supplied text")
                token=found[1]; marg=next(w for w in page.get_text("words") if w[4]==token.zfill(3) and w[2]<pos["cut"])
                y=marg[1];clip=pymupdf.Rect(60,max(20,y-19),page.rect.width-60,min(page.rect.height,y+25))
                pix=page.get_pixmap(matrix=pymupdf.Matrix(1.8,1.8),clip=clip)
                crop=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
                tile=Image.new("RGB",(950,crop.height+29),"white");tile.paste(crop,(2,26))
                ImageDraw.Draw(tile).text((5,4),k+"   PDF p. "+str(pos["page"])+"    margin "+marg[4],fill="black")
                tiles.append(tile)
                loc.append(dict(page=pos["page"],margin_label=marg[4],token_in_input=token,
                                margin_bbox=list(marg[:4]),body_origin=text_origin,
                                supplied_fragment=found[0],pdf_text=quote))
            checks.append(dict(id=k,frozen_grounded=row["grounded"],physical_text_grounded=anchored,
                               body_numeric_tokens_checked=n_body_numeric,margin_numbers_located=n_margin,evidence=loc))
    if tiles:
        sheet=Image.new("RGB",(950,sum(t.height for t in tiles)),"white");y=0
        for t in tiles:sheet.paste(t,(0,y));y+=t.height
        sheet.save(evidence_dir/"contact.png")
        sheet.save(OUT/"margin_evidence.png")
    physical={r["id"] for r in checks if r["physical_text_grounded"]}
    rows=[r for r in load_rows() if r["id"] in keys]
    scores={m:evaluate(rows,{r["id"]:r[m] for r in proto["rows"] if r["id"] in physical}, "physical sensitivity "+m)[0] for m in ("peer_score","rubric")}
    out=dict(registered=proto["eligible"],frozen_valid=proto["valid"],physical_grounded=len(physical),
             technical_pass_as_registered=proto["technical_pass"],checks=checks,posthoc_ranking=scores)
    (OUT/"quote_audit.json").write_text(json.dumps(out,indent=2)+"\n")
    print({k:v for k,v in out.items() if k not in {"checks","posthoc_ranking"}})


if __name__=="__main__":main()
