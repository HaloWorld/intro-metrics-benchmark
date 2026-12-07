"""Retrieve public, version-pinned submission evidence. No grading data are read here."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1, sha256
import io
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import struct
import sys
import time
from urllib.parse import quote
from urllib.request import Request, urlopen
import zipfile
import zlib

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/"local/peer-tier-benchmark"
SRC=WORK/"sources"
CACHE=WORK/"originals"
DAVID=("davidheineman/iclr-2026","4722a68aee23c0cf5b3543760bbea5cee4b09ffa")
SIMON=("simon123905/iclr2026","01722494ed71e7fd674e4d36ab8db759ed982b67")
DEC_HIGH=("simon123905/iclr2026_3.5above","4b893a9a17f80095f92d268c9fc02e016a9e4dfe")
DEC_LOW=("simon123905/iclr2026_3.5below","c3f851177714c5290067e10b1da4798daea051ae")
PRISM=("thanhkt/prism-data","24418063b8d614a47e0713fffd4edafc2238adad")


def read_json(path):return json.loads(path.read_text())


def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":"))+"\n");tmp.replace(path)


def tree(repo,subdir=""):
    name,rev=repo
    label=name.replace("/","-")+"-"+rev[:12] if repo in (DEC_HIGH,DEC_LOW) else name.split("/")[0]
    dest=SRC/(label+"-tree"+("-data" if subdir else "")+".json")
    if not dest.exists():
        u=f"https://huggingface.co/api/datasets/{name}/tree/{rev}"+("/"+subdir if subdir else "")+"?expand=true"
        with urlopen(Request(u,headers={"User-Agent":"PeerTierResearch/1.0"}),timeout=40) as f:
            save(dest,json.load(f))
    return read_json(dest)


class RemoteFile(io.RawIOBase):
    def __init__(self,url,size):
        self.url,self.size,self.pos=url,size,0

    def seekable(self):return True
    def readable(self):return True
    def tell(self):return self.pos

    def seek(self,offset,whence=0):
        self.pos=(self.pos if whence==1 else self.size if whence==2 else 0)+offset
        if self.pos<0:raise ValueError("negative seek")
        return self.pos

    def block(self,a,b):
        exc=None
        for attempt in range(3):
            try:
                rq=Request(f"{self.url}?download=true&part={a}-{b-1}",headers={"Range":f"bytes={a}-{b-1}","User-Agent":"PeerTierResearch/1.0"})
                with urlopen(rq,timeout=45) as f:
                    if f.headers.get("Content-Range","").split("/")[0]!=f"bytes {a}-{b-1}":
                        raise ValueError("server did not honor byte range")
                    rec=f.read(b-a+1)
                if len(rec)!=b-a:raise ValueError("truncated public range")
                return rec
            except (OSError,ValueError,HTTPException) as err:
                exc=err
                if attempt<2:time.sleep(1+attempt)
        raise exc

    def read(self,n=-1):
        a=self.pos;b=self.size if n<0 else min(a+n,self.size)
        if b<=a:return b""
        if b-a>96*1024**2:raise ValueError("unexpected large single request")
        cap=4*1024**2
        if b-a<=cap:data=self.block(a,b)
        else:
            with ThreadPoolExecutor(max_workers=4) as ex:
                data=b"".join(ex.map(lambda x:self.block(x,min(x+cap,b)),range(a,b,cap)))
        self.pos=b
        return data


def remote(repo,path):
    subdir=path.rpartition("/")[0]
    row=next(r for r in tree(repo,subdir) if r["path"]==path)
    return RemoteFile(f"https://huggingface.co/datasets/{repo[0]}/resolve/{repo[1]}/"+quote(path),row["size"])


def enumerate_zip(repo,name):
    path=SRC/(name+".directory.json")
    if not path.exists():
        with zipfile.ZipFile(remote(repo,name)) as archive:
            items=[[o.filename,o.header_offset,o.compress_size,o.file_size,o.compress_type,o.CRC]
                   for o in archive.infolist() if not o.is_dir() and o.filename.lower().endswith(".pdf")
                   and "__MACOSX" not in o.filename and not Path(o.filename).name.startswith("._")]
        save(path,items)
    return read_json(path)


def metadata():
    dst=SRC/"nov12-pdf-pointers.json"
    if dst.is_file():return read_json(dst)
    import pyarrow.parquet as pq
    with remote(DAVID,"data/main-00000-of-00001.parquet") as fh:
        par=pq.ParquetFile(fh)
        keys=par.schema_arrow.names
        print("metadata columns",keys,flush=True)
        link=next(k for k in ["link","url","forum_url","openreview_url","id","paper_id"] if k in keys)
        pdf=next(k for k in ["pdf_url","pdf","paper_pdf_link"] if k in keys)
        title=next(k for k in ["title","paper_title"] if k in keys)
        rows=par.read(columns=[link,pdf,title]).to_pylist()
    out={}
    for row in rows:
        url=str(row[link]); fid=url.split("id=")[-1].split("&")[0]
        hash_match=re.search(r"/pdf/([a-fA-F0-9]{40})\.pdf",str(row[pdf]))
        if hash_match:
            if fid in out:raise ValueError("duplicate submission ID")
            out[fid]=dict(sha1=hash_match[1].lower(),title=row[title])
    if len(out)<1000:raise ValueError("unexpectedly few dated PDF hashes")
    save(dst,out)
    return out


def catalog():
    CACHE.mkdir(parents=True,exist_ok=True)
    print("pointers",len(metadata()),flush=True)
    for repo,n in [(SIMON,"3d.zip"),(SIMON,"mllm.zip"),(SIMON,"rl.zip"),(PRISM,"ICLR_2026_wpdf.zip")]:
        rows=enumerate_zip(repo,n)
        print(n,len(rows),[r[0] for r in rows[:2]],flush=True)


def december_files():
    return {r["path"]:repo for repo in [DEC_HIGH,DEC_LOW] for r in tree(repo) if r["path"].endswith(".zip")}

def coverage():
    from prepare_readers import norm
    from score import OUT,load_rows
    pointers=metadata()
    names=[["rl.zip","mllm.zip","3d.zip"],sorted(december_files())]
    sets=[{norm(Path(r[0]).stem) for name in group for r in read_json(SRC/(name+".directory.json"))} for group in names]
    combined=sets[0]|sets[1]
    rows=[p for p in load_rows() if p["edition"]=="ICLR 2026" and p["status"]=="included"]
    grades={}
    for grade in (0,2):
        keys=[r["id"] for r in rows if r["grade"]==grade]
        titles=[norm(pointers[k]["title"]) if k in pointers else "" for k in keys]
        grades[grade]=dict(total=len(keys),november=sum(t in sets[0] for t in titles),
                           november_or_december=sum(t in combined for t in titles))
    save(OUT/"catalog_coverage.json",dict(n_pointers=len(pointers),sources=names,grades=grades))


if __name__=="__main__":
    if sys.argv[1:]==["--coverage"]:
        coverage()
    elif sys.argv[1:]==["--december"]:
        files=december_files()
        with ThreadPoolExecutor(max_workers=4) as pool:
            for name,items in zip(files,pool.map(lambda k:enumerate_zip(files[k],k),files)):
                print(name,len(items),[r[0] for r in items[:2]],flush=True)
    else:
        catalog()

