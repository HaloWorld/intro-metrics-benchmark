"""Isolated, resumable calls through the signed-in first-party CLI. No credential handling."""
import json
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from threading import Lock
import pymupdf
from jsonschema import validate
from design import LOCAL, digest, hashed, manuscript, pdf_path, read, write
import protocol as p

FLAGS=['--ignore-user-config','--ignore-rules','--ephemeral','--skip-git-repo-check','-s','read-only',
    '-c','project_doc_max_bytes=0','-c','web_search="disabled"','-c','model_reasoning_effort="high"']
for feature in ('apps','plugins','memories','multi_agent','multi_agent_v2','shell_tool','view_image','browser_use','image_generation','hooks'):
    FLAGS += ['--disable',feature]

RENDER_LOCK=Lock()
def render(key,n):
    # PDF hash was verified in manuscript(). The physical page is the original page, not a crop.
    manuscript(key)
    path=LOCAL/'pages'/key/f'{n:03}.jpg'
    with RENDER_LOCK:
        if not path.exists():
            path.parent.mkdir(parents=True,exist_ok=True)
            with pymupdf.open(pdf_path(key)) as doc:
                page=doc[n-1]
                pix=page.get_pixmap(matrix=pymupdf.Matrix(2,2),alpha=False)
                pix.save(path,jpg_quality=89)
    return path

def body(key):
    intro,pages=manuscript(key)
    return '\nREGISTERED INTRODUCTION\n'+intro+'\nCOMPLETE ORIGINAL MANUSCRIPT\n'+'\n'.join(
        f'\n[Physical PDF page {i}]\n{t}' for i,t in enumerate(pages,1))

def call(key,name,model,task,schema,images=()):
    images=list(dict.fromkeys(images))
    files=[render(key,i) for i in images]
    prompt=(p.BASE_INSTRUCTION+'\n'+task+'\nOriginal images (in attachment order), physical pages '+
            json.dumps(images)+'.\n'+body(key))
    return send_prompt(key,name,model,prompt,schema,images,files)

def send_prompt(key,name,model,prompt,schema,images=(),files=()):
    """Use the existing isolated transport for an already-assembled blind packet."""
    images=list(images)
    cache=LOCAL/'calls'/key/(name+'.json')
    hashes=[digest(f.read_bytes()) for f in files]
    fp=hashed([model,FLAGS,prompt,schema,images,hashes,'codex-cli 0.172.0'])
    if cache.exists():
        entry=read(cache)
        if entry['request_sha256']!=fp:
            raise ValueError(f'stale {key}/{name}')
        return entry['output']
    log_dir=LOCAL/'attempts'/key
    log_dir.mkdir(parents=True,exist_ok=True)
    for attempt in range(2):
        token=str(time.time_ns())
        log=log_dir/(name+'-'+token+'.json')
        meta=dict(model=model,effort=p.EFFORT,request_sha256=fp,page_images=images,image_sha256=hashes,
                  paper=key,call=name,started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
        write(log,dict(**meta,status='started'))
        with tempfile.TemporaryDirectory(prefix='paper-reading-') as wd:
            tmp=Path(wd)
            path=tmp/'format.json'
            path.write_text(json.dumps(schema))
            cmd=['codex','exec',*FLAGS,'-m',model,'-C',wd,'--color','never','--json','--output-schema',str(path)]
            for f in files:
                cmd+=['-i',str(f)]
            cmd+=['-']
            proc=subprocess.Popen(cmd,cwd=wd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,start_new_session=True)
            try:
                stdout,stderr=proc.communicate(prompt.encode(),timeout=420)
            except (subprocess.TimeoutExpired,BaseException) as exc:
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGTERM)
                stdout,stderr=proc.communicate()
                if not isinstance(exc,subprocess.TimeoutExpired):
                    raise
        events=[]
        for line in stdout.splitlines():
            try:
                e=json.loads(line)
            except (ValueError,UnicodeDecodeError):
                continue
            if isinstance(e,dict):
                events.append(e)
        items=[e['item'] for e in events if e.get('type')=='item.completed']
        meta['thread']=next((e.get('thread_id') for e in events if e.get('type')=='thread.started'),None)
        meta['usage']=next((e['usage'] for e in reversed(events) if e.get('type')=='turn.completed'),{})
        meta['seconds']=round((time.time_ns()-int(token))/1e9,2)
        meta['client_item_types']=[i.get('type') for i in items]
        try:
            if proc.returncode or not meta['usage']:
                raise ValueError('client failure')
            if any(i['type'] not in ('agent_message','reasoning','plan_update') for i in items):
                raise ValueError('unexpected tool use')
            msgs=[i['text'] for i in items if i['type']=='agent_message']
            result=json.loads(msgs[-1])
            validate(result,schema)
        except (ValueError,IndexError,KeyError,Exception) as exc:
            # Keep API error codes/directions usable without persisting credentials or input text.
            errors=[str(e.get('message') or e.get('error') or '') for e in events if e.get('type') in ('error','turn.failed')]
            info=(' '.join(errors)+' '+stderr.decode(errors='replace'))[-3500:]
            import re
            info=re.sub(r'(sk-[\w-]+|Bearer\s+\S+)','[redacted]',info)
            write(log,dict(**meta,status='failed',error=str(exc)[:220],diagnostic=info))
            if attempt==0 and ('429' in info or 'rate limit' in info.lower() or 'usage limit' in info.lower()):
                raise RuntimeError('provider limit; see '+str(log)) from None
            if attempt==0:
                continue
            raise RuntimeError('failed '+key+'/'+name+'; see '+str(log)) from None
        write(cache,dict(**meta,output=result))
        write(log,dict(**meta,status='completed'))
        return result
