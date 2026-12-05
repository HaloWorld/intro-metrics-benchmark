"""Repair only physical citations after the masked judge's own source check fails.

The substantive label stays locked. The repair session sees only a coded claim/message and
the existing decision, never the treatment key. If reliable source support cannot be located
the record stays unresolved and is excluded from the relevant adjudicated denominator.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from design import LOCAL,REPORT,read,write
from reader import encode,evidence_pages,source_checks
from client import call
import protocol as p

def run(key):
    root=LOCAL/'derived'/key
    originals=[]
    revised=[]
    unresolved=[]
    claimed=read(root/'reference.json')['quote']
    free=read(root/'judgment.json')
    coded=free['packet']
    fixed=read(root/'fixed-audit.json')
    fixed_material={mid:read(root/(arm+'-fixed.json')) for arm,mid in fixed['key'].items()}
    loc=read(root/'location-audit.json')
    audit_types=[
        ('free',free['judgment']['groups'],free['source_checks'],coded,root/'judgment.json',free),
        ('fixed',fixed['groups'],fixed['source_checks'],dict(claim=claimed,responses=fixed_material),root/'fixed-audit.json',fixed),
        ('location',list(loc.values()),[x['source_checks'] for x in loc.values()],coded['targets'],root/'location-audit.json',loc)]
    for typ,groups,checks,material,path,obj in audit_types:
        for i,(g,flags) in enumerate(zip(groups,checks,strict=True)):
            if all(ok for _,ok in flags):
                continue
            ids=g.get('ids',[g.get('id')])
            original={k:v for k,v in g.items() if k!='source_checks'}
            name=typ+'-'+'-'.join(ids)
            prompt="""Check source transcription for a locked anonymous scientific adjudication. Do not change or grade its decision. Find a SHORT exact body phrase or a precise caption/row phrase on the correct physical PDF page which, read in context, actually supports the adjudicator's supplied reasoning. Inspect the original page images. Use at most TWO short unbroken quotations. If the evidence cannot substantiate the locked decision, set substantiated=false; never rescue it with unrelated evidence. Distinguish the adjudicator's citations from the contestant's citations; do not repair a contestant answer. Do not output method identifiers.\nAnonymous manuscript task: """+encode(material)+'\nLocked adjudication: '+encode(original)
            schema=p.obj(substantiated=p.BOOL,evidence=p.EVID,note=p.S)
            value=call(key,'citation-recovery-'+name,p.READER,prompt,schema,evidence_pages(key,g['evidence'])[:6])
            newchecks=source_checks(key,value)
            entry=dict(kind=typ,ids=ids,original_evidence=g['evidence'],original_source_checks=flags,
                       recovery=value,source_checks=newchecks)
            originals.append(entry)
            if value['substantiated'] and all(ok for _,ok in newchecks):
                g['evidence']=value['evidence']
                if typ=='location':
                    g['source_checks']=newchecks
                else:
                    obj['source_checks'][i]=newchecks
                revised.append(name)
                write(path,obj)
            else:
                unresolved.append(name)
    if originals:
        # Keep the first pre-repair record even if the audit is replayed or interrupted.
        trail=root/'masked-citation-recovery.json'
        old=read(trail) if trail.exists() else []
        entries={(r['kind'],tuple(r['ids'])):r for r in old}
        for entry in originals:
            entries.setdefault((entry['kind'],tuple(entry['ids'])),entry)
        write(trail,list(entries.values()))
    return len(revised),len(unresolved)

if __name__=='__main__':
    from argparse import ArgumentParser
    ap=ArgumentParser()
    ap.add_argument('--workers',type=int,default=6)
    args=ap.parse_args()
    co=read(REPORT/'cohort.json')
    ids=co['primary']+co['regression']
    with ThreadPoolExecutor(args.workers) as pool:
        results=list(pool.map(run,ids))
    print('masked citation recoveries',sum(n for n,_ in results),'still unresolved',sum(n for _,n in results))
