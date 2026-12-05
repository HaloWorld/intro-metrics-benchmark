"""Unmask only after the frozen, per-paper source audits; paper-level denominators."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import json
import numpy as np
from scipy.stats import binomtest
from design import LOCAL,REPORT,ROOT,read,write
from pipeline.fullpaper_stats import proportion
from reader import sentence_id,source_checks
from blind import native_message
import protocol as p

GROUPS=['A','B','C']
def rate(h,n):
    val=proportion(int(h),int(n))
    return dict(h=int(h),n=int(n),p=val['precision'],ci=val['wilson95'])
def ratio(rows):
    return rate(sum(rows),len(rows))
def pairing(a,b):
    vals=[(x,y) for x,y in zip(a,b,strict=True) if x is not None and y is not None]
    n=len(vals)
    mat=[[sum(x==i and y==j for x,y in vals) for j in (0,1)] for i in (0,1)]
    if not n:
        return dict(n=0,table=mat,delta=None,ci=None,p=None)
    d=np.array([int(y)-int(x) for x,y in vals])
    sims=np.random.default_rng(20261208).choice(d,size=(19999,n)).mean(axis=1)
    w,l=mat[0][1],mat[1][0]
    return dict(n=n,table=mat,delta=float(d.mean()),ci=np.quantile(sims,[.025,.975]).tolist(),
                p=float(binomtest(w,w+l).pvalue) if w+l else 1.0)

def load_one(meta,ref):
    key=meta['id']
    home=LOCAL/'derived'/key
    a=read(home/'A.json')
    audit=read(home/'judgment.json')
    fixed_audit=read(home/'fixed-audit.json')
    loc=read(home/'location-audit.json')
    judgments={mid:(g,checks) for g,checks in zip(audit['judgment']['groups'],audit['source_checks'],strict=True) for mid in g['ids']}
    fixed_j={mid:(g,checks) for g,checks in zip(fixed_audit['groups'],fixed_audit.get('source_checks',[]),strict=True) for mid in g['ids']}
    out={k:meta[k] for k in ('id','title','group','area','year','url','pdf_sha256','pages','history')}
    out['reference']=ref
    out['reference']['sid']=sentence_id(key,ref['quote'])
    out['selection']={}
    out['free']={}
    out['fixed']={}
    out['native']=dict(status=a['status'],origin=a.get('origin'),reason=a.get('reason'),sid=a.get('sid'),
                       pure_sid=a['pure_sid'],pool=a.get('pool',[]),verdict=a.get('verdict'),screen=a.get('intro_screen'))
    for arm in ['IR',*GROUPS]:
        tid=audit['key']['targets'].get(arm)
        if tid:
            out['selection'][arm]=dict(quote=audit['packet']['targets'][tid],worth=loc[tid]['worth'] if all(ok for _,ok in loc[tid]['source_checks']) else None,reason=loc[tid]['reason'],evidence=loc[tid]['evidence'],source_checks=loc[tid]['source_checks'])
        if arm=='IR':
            continue
        path=home/(arm+'-free.json')
        answer=native_message(a) if arm=='A' else read(path) if path.exists() else None
        if arm=='A' and a['status']!='available' or arm!='A' and not path.exists():
            out['free'][arm]=dict(quality='unavailable',answer=None)
            continue
        mid=audit['key']['messages'].get(arm)
        if not mid:
            out['free'][arm]=dict(quality='abstain',answer=answer)
            continue
        g,checks=judgments[mid]
        checked=all(ok for _,ok in checks)
        out['free'][arm]=dict(quality=g['quality'] if checked else 'unreviewed',answer=answer,
                              preliminary_quality=g['quality'],judge_reason=g['reason'],judge_evidence=g['evidence'],
                              judge_source_checks=checks,disputed=g['disputed'],blind_id=mid,group_members=g['ids'])
    for arm in ('B','C'):
        path=home/(arm+'-fixed.json')
        if not path.exists():
            out['fixed'][arm]=None
            continue
        v=read(path)
        g,checks=fixed_j[fixed_audit['key'][arm]]
        exact=v['label']==ref['label']
        out['fixed'][arm]=dict(answer=v,exact=exact,grounded=g['grounded'],
            correct=exact and g['grounded'] if all(ok for _,ok in checks) else None,
            judge_reason=g['reason'],judge_evidence=g['evidence'],judge_source_checks=checks,disputed=g['disputed'],
            contestant_literal_checks=source_checks(key,v))
    sid=out['reference']['sid']
    v=a.get('verified',{}).get(sid)
    native=None
    if v:
        eligible=v['verdict']!='background_or_non_claim' and ref['label']!='insufficient'
        native=dict(sid=sid,native_verdict=v['verdict'],evidence=v['body_evidence_ref'],
            eligible_binary=eligible,correct_binary=((v['verdict']=='supported_by_body')==(ref['label']=='supported')) if eligible else None)
    out['fixed']['A_native']=native
    out['reading']={}
    for arm in ('B','C'):
        out['reading'][arm]={}
        for task in ('free','fixed'):
            stem=LOCAL/'calls'/key
            plan=stem/(arm+'-'+task+'-read.json')
            final=stem/(arm+'-'+task+'-decision.json')
            if plan.exists() and final.exists():
                requests=read(plan)['output']
                out['reading'][arm][task]=dict(pages=read(final)['page_images'],
                    searches=requests['search'][:4],ir_sids_requested=requests['sentence_ids'][:3] if arm=='C' else [])
    return out

def free_success(row,arm):
    q=row['free'][arm]['quality']
    return None if q in ('unavailable','unreviewed') else q=='effective'
def fixed_val(row,arm,which='correct'):
    val=row['fixed'].get(arm)
    return val.get(which) if val else None

def compute(rows):
    n=len(rows)
    free={}
    location={}
    fixed={}
    for arm in GROUPS:
        labels=Counter(r['free'][arm]['quality'] for r in rows)
        issued=sum(labels[x] for x in p.QUALITY[:4])+labels['unreviewed']
        available=n-labels['unavailable']
        scored=available-labels['unreviewed']
        free[arm]=dict(counts={c:labels[c] for c in [*p.QUALITY,'unavailable','unreviewed']},
                       yield_all=rate(labels['effective'],n) if available==n and scored==available else None,
                       available_rate=rate(labels['effective'],scored),coverage=rate(issued,available),precision=rate(labels['effective'],issued-labels['unreviewed']),
                       missing_bounds=[labels['effective']/n,(labels['effective']+n-scored)/n])
    for arm in ['IR',*GROUPS]:
        selected=[r for r in rows if arm in r['selection']]
        judged=[r for r in selected if r['selection'][arm]['worth'] is not None]
        worth=[r for r in judged if r['selection'][arm]['worth']]
        sent=[r for r in worth if arm!='IR' and r['free'][arm]['quality'] in p.QUALITY[:4]]
        location[arm]=dict(eligible=len(selected),unjudged=len(selected)-len(judged),worth=rate(len(worth),len(judged)),
                           after=rate(sum(r['free'][arm]['quality']=='effective' for r in sent),len(sent)) if arm!='IR' else None,
                           after_correct=rate(sum(r['free'][arm]['quality'] in ('effective','trivial') for r in sent),len(sent)) if arm!='IR' else None)
    for arm in ('B','C'):
        conf=[[0]*4 for _ in p.LABELS]
        for r in rows:
            v=r['fixed'][arm]
            if v:
                conf[p.LABELS.index(r['reference']['label'])][p.LABELS.index(v['answer']['label'])]+=1
        fixed[arm]=dict(confusion=conf)
        for col in ('correct','exact','grounded'):
            fixed[arm][col]=ratio([v for r in rows if (v:=fixed_val(r,arm,col)) is not None])
    native_c=[r['fixed']['A_native']['correct_binary'] for r in rows if r['fixed']['A_native'] and r['fixed']['A_native']['eligible_binary']]
    native=dict(matched=sum(bool(r['fixed']['A_native']) for r in rows),eligible=len(native_c),binary=ratio(native_c))
    paired={}
    for name,func,a,b in [('free_AB',free_success,'A','B'),('free_BC',free_success,'B','C'),
            ('fixed_BC',fixed_val,'B','C'),('fixed_label_BC',lambda r,arm:fixed_val(r,arm,'exact'),'B','C')]:
        paired[name]=pairing([func(r,a) for r in rows],[func(r,b) for r in rows])
    stable=[r for r in rows if not r['reference']['initially_disagreed'] and not r['reference']['contested']]
    paired['fixed_BC_stable_ref']=pairing([fixed_val(r,'B') for r in stable],[fixed_val(r,'C') for r in stable])
    ir_use={}
    for task in ('free','fixed'):
        for queried in (False,True):
            sub=[r for r in rows if task in r['reading']['C'] and bool(r['reading']['C'][task]['ir_sids_requested'])==queried]
            fn=free_success if task=='free' else fixed_val
            ir_use[task+('_queried' if queried else '_no_query')]=pairing([fn(r,'B') for r in sub],[fn(r,'C') for r in sub])
    return dict(n=n,free=free,location=location,fixed=fixed,paired=paired,native=native,ir_use=ir_use,
                reference_counts=dict(Counter(r['reference']['label'] for r in rows)),
                initial_disagreements=sum(r['reference']['initially_disagreed'] for r in rows),
                disputed_references=sum(r['reference']['contested'] for r in rows),
                uncertain_papers=[r['id'] for r in rows if r['reference']['initially_disagreed'] or r['reference']['contested'] or
                    any(x.get('disputed') for x in r['free'].values()) or any(r['fixed'][a] and r['fixed'][a]['disputed'] for a in ('B','C'))])

def main():
    from run import require_seal
    require_seal()
    cohort=read(REPORT/'cohort.json')
    refs=read(REPORT/'references.json')
    meta={r['id']:r for r in cohort['roster']}
    rows=[load_one(meta[k],refs[k]) for k in cohort['primary']+cohort['regression']]
    write(REPORT/'papers.json',rows)
    summary={group:compute([r for r in rows if r['group']==group]) for group in ('primary','regression')}
    old=read(ROOT/'data/reports/stage5b_positive_audit.json')
    summary['historical']={k:old['historical']['lopo'][k] for k in ('IR_clean','Hybrid_clean_rank')}
    logs=[read(f) for f in (LOCAL/'attempts').glob('*/*.json')]
    ledger=[{k:v for k,v in item.items() if k not in ('diagnostic',)} for item in logs]
    write(REPORT/'calls.json',sorted(ledger,key=lambda r:(r['started_utc'],r['paper'],r['call'])))
    summary['usage']={}
    for name,test in [('pilot',lambda r:r['paper']==cohort['pilot']),('formal',lambda r:r['paper'] in refs)]:
        subset=[r for r in ledger if test(r)]
        summary['usage'][name]=dict(attempts=len(subset),completed=sum(r['status']=='completed' for r in subset),
          failed=sum(r['status']=='failed' for r in subset),usage=dict(sum((Counter(r.get('usage',{})) for r in subset),Counter())))
    write(REPORT/'summary.json',summary)
    print('wrote',len(rows),'paired paper records')

if __name__=='__main__':
    main()
