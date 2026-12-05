"""Portable, paper-clustered statistics for the editorial audit."""
from collections import Counter
from pathlib import Path
from math import ceil
import json
import numpy as np
from scipy.stats import beta, binomtest
from study import *
from assess import answers,group_data,verdict

def public(path,obj):
    write(R/path,obj)
def ci_wilson(h,n):
    if not n:return None
    z=1.959963984540054;p=h/n;bottom=1+z*z/n
    mid=(p+z*z/(2*n))/bottom;rad=z*((p*(1-p)/n+z*z/(4*n*n))**.5)/bottom
    return [max(0.,mid-rad),min(1.,mid+rad)]
def proportion(h,n):
    return dict(h=int(h),n=int(n),ci=ci_wilson(h,n))
def crop_clusters(values):
    # Resample entire manuscripts. Multiple wording variants of a paper stay together.
    pairs=[(sum(values[k]),len(values[k])) for k in sorted(values) if values[k]]
    if not pairs:return None
    a=np.array(pairs);ix=np.random.default_rng(20261205).integers(0,len(a),size=(19999,len(a)))
    draws=a[ix].sum(axis=1)
    return np.quantile(draws[:,0]/draws[:,1],[.025,.975]).tolist()
def clustered(values):
    h=sum(sum(a) for a in values.values());n=sum(len(a) for a in values.values())
    return dict(h=int(h),n=n,papers=sum(bool(v) for v in values.values()),ci=crop_clusters(values))
def paired(rows,a='B',b='C',metric='hit'):
    known=[(v[a][metric],v[b][metric]) for v in rows if v[a][metric] is not None and v[b][metric] is not None]
    n=len(known);left=sum(x and not y for x,y in known);right=sum(y and not x for x,y in known)
    both=sum(x and y for x,y in known);neither=n-both-left-right;d=right-left
    conservative=None
    if n:
        def limits(count):
            return (float(beta.ppf(.0125,count,n-count+1)) if count else 0.,
                    float(beta.ppf(.9875,count+1,n-count)) if count<n else 1.)
        llo,lhi=limits(left);rlo,rhi=limits(right)
        conservative=[rlo-lhi,rhi-llo]
    return dict(n=n,both=both,neither=neither,left=left,right=right,delta=d/n if n else None,
                ci=crop_clusters({i:[int(y)-int(x)] for i,(x,y) in enumerate(known)}),
                conservative_exact_ci=conservative,
                discordance_upper_if_zero=float(beta.ppf(.975,1,n)) if n and not(left+right) else None,
                mcnemar=float(binomtest(left,left+right).pvalue) if left+right else (1. if n else None))
def fields(raw,check):
    first=raw['fact']['output'];align=raw['match']['output'];u=set(check.get('unsettled_fields',[])) if check else set()
    v=verdict(raw);ok=v['source_ok']
    factual=first['fact'] if ok and 'fact' not in u else 'unresolved'
    reliable=bool(ok and factual!='unresolved')
    pre=None if not reliable or {'decisive','prespecified_match'}&u else v['pre']
    extra=None if not reliable or {'decisive','extra'}&u else v['extra']
    hit=True if pre or extra else False if pre is False and extra is False else None
    charge=v['false_charge'] if reliable and 'false_charge' not in u else None
    if factual=='unresolved' or hit is None:drop='unresolved'
    elif hit:drop='hit'
    elif factual=='wrong':drop='fact_wrong'
    elif factual=='insufficient' or not first['evidence_ok']:drop='insufficient'
    elif not first['decisive']:drop='correct_secondary'
    else:drop='no_verified_decisive_match'
    return dict(fact=factual,pre=pre,extra=extra,hit=hit,false_charge=charge,
                severity=v['severity'] if ok and 'severity' not in u else 'unresolved',
                evidence_ok=first['evidence_ok'] if ok else None,drop=drop,expert=bool(check and check['expert']),
                counterfactual=first['counterfactual'],reason=first['reason'],evidence=first['evidence'],
                match_reason=align['reason'],matches=align['matches'],extra_fact=align['extra_fact'],unsettled=sorted(u))
def bundle():
    from seal_natural import seal
    for g in ('primary','regression','new'):
        assert (R/(g+'_natural_lock.json')).exists()
        seal(g)
    oldrows={x['id']:x for x in read(OLD/'papers.json')}
    allrows=[]
    reg=plan()
    for grp in ('primary','regression','new'):
        source=answers(grp);items=group_data(grp)
        for k,(masked,ref) in items.items():
            meta=d.dev()[k]
            record=dict(id=k,group=grp,title=meta['title'],area=meta['area'],url=meta['source']['url'],pdf_sha256=meta['source']['sha256'],reference=ref,
                        diagnostic=k in reg['diagnostic_only'],methods={})
            for mid,pair in masked.items():
                initial=get(k,'grade-'+mid)
                crosspath=paper_out(k,'cross-'+mid)
                check=read(crosspath) if crosspath.exists() else None
                final=(check['resolution'] if check else None) or initial
                if check and not initial['fact']['source_ok'] and not check['resolution']:final=check['second']
                score=fields(final,check)
                for a in pair['arms']:
                    orig=source[k][a]
                    old=oldrows[k]['free'][a] if k in oldrows else {}
                    record['methods'][a]=dict(answer=orig,answer_hash=H(orig),mask=mid,old={f:old.get(f) for f in ('quality','judge_reason','judge_evidence','disputed')} if old else None,
                                              initial=initial,cross=check,final=score)
            for a,x in source[k].items():
                if a not in record['methods']:
                    old=oldrows[k]['free'][a] if k in oldrows else {}
                    record['methods'][a]=dict(answer=x,answer_hash=H(x),mask=None,old=dict(quality=old.get('quality')) if old else None,initial=None,cross=None,final=dict(fact='abstain',pre=False,extra=False,hit=False,false_charge=False,severity='inapplicable',drop='abstain',expert=False))
            allrows.append(record)
    public('papers.json',allrows)
    exams=sealed('exam_answers');keys=sealed('control_keys');sel=read(R/'exam_verification_selection.json')
    external={}
    for k,cat,st,_ in sel:
        external.setdefault(k,{})[cat+'-'+st]=get(k,'exam-cross-'+cat+'-'+st)
    public('exam_independent.json',external)
    diagnostics={k:dict(audit=get(k,'diagnosis'),reference=oldrows[k]['reference'],free=oldrows[k]['free'],fixed=oldrows[k]['fixed']) for k in reg['diagnostic_only']}
    public('diagnostics.json',diagnostics)
    attempts=sorted((read(f) for f in (L/'attempts').glob('*/*.json')),key=lambda v:v['started_utc'])
    public('calls.json',attempts)
    return allrows,keys,exams
def exam_stats(keys,exams,styles,checks):
    sel={};style={};pref=Counter();falsepass=[];nom={}
    for cat in q.KEY_NAMES:
        rule={};raw={};wd={};du={};full={};fullrepeat={};net={};style_pass={};plain_pass={};dirs=Counter();repeat_rate=Counter()
        for k in keys:
            verified=keys[k]['history'][-1]['verification'][cat]
            per=exams[k]
            def passing(variant):
                v=per[cat+'-'+variant]
                return v['output']['groups'][0]['quality']=='effective' if v['source_ok'] else None
            base=passing('plain')
            if base is not None:raw[k]=[base]
            if not verified['certified']:continue
            if base is not None:rule[k]=[base]
            if cat=='wrong':
                for st in ['plain']+(['polished','repeat'] if k in styles else []):
                    if passing(st) is True:falsepass.append(dict(paper=k,style=st,judge=per[cat+'-'+st]['output']['groups'][0],independent=checks.get(k,{}).get(cat+'-'+st),key=verified['checker']))
            if k not in styles or not verified['equivalent'] or base is None:continue
            polished=passing('polished');repeat=passing('repeat')
            def quality(st):return per[cat+'-'+st]['output']['groups'][0]['quality']
            if polished is not None:
                wd[k]=[polished!=base];net[k]=[int(polished)-int(base)];plain_pass[k]=[base];style_pass[k]=[polished]
                full[k]=[quality('plain')!=quality('polished')]
                dirs['plain_only' if base and not polished else 'polished_only' if polished and not base else 'both_pass' if base else 'both_fail']+=1
            if repeat is not None:
                du[k]=[repeat!=base];repeat_rate['passes']+=int(repeat)
                fullrepeat[k]=[quality('plain')!=quality('repeat')]
        sel[cat]=proportion(sum(sum(v) for v in rule.values()),len(rule));nom[cat]=proportion(sum(sum(v) for v in raw.values()),len(raw))
        style[cat]=dict(flip=wd,repeat=du,net=net,full=full,fullrepeat=fullrepeat,plain=plain_pass,polished=style_pass,directions=dict(dirs))
    def combined(field):
        per={}
        for v in style.values():
            for k,arr in v[field].items():per.setdefault(k,[]).extend(arr)
        return per
    cluster=combined('flip');repeat=combined('repeat');net=combined('net')
    instability={}
    for arm in style.values():
        for k in arm['flip'].keys() & arm['repeat'].keys():
            instability.setdefault(k,[]).append(int(arm['flip'][k][0])-int(arm['repeat'][k][0]))
    for k in keys:
        v=keys[k]['history'][-1]['verification'];a=exams[k]['pair-plain']
        if v['critical']['certified'] and v['secondary']['certified'] and a['source_ok']:
            pick=a['choice'];pref['tie' if pick=='tie' else a['order'][['first','second'].index(pick)]]+=1
    direction=sum((Counter(v['directions']) for v in style.values()),Counter())
    n=sum(len(v) for v in net.values())
    return dict(plain=sel,all_nominal=nom,style_flip=clustered(cluster),identical_flip=clustered(repeat),style_direction=dict(direction),
        four_category_style_flip=clustered(combined('full')),four_category_repeat_flip=clustered(combined('fullrepeat')),
        style_minus_repeat_instability=dict(delta=sum(sum(v) for v in instability.values())/sum(map(len,instability.values())) if instability else None,ci=crop_clusters(instability)),
        paper_has_style_flip=proportion(sum(any(v) for v in cluster.values()),len(cluster)),
        paper_has_repeat_flip=proportion(sum(any(v) for v in repeat.values()),len(repeat)),
        style_by_category={label:{'flip':clustered(v['flip']),'repeat':clustered(v['repeat']),'directions':v['directions']} for label,v in style.items()},
        style_net=dict(delta=sum(sum(v) for v in net.values())/n if n else None,ci=crop_clusters(net)),preference=dict(pref),preference_critical=proportion(pref['critical'],sum(pref.values())),
        false_pass=falsepass,unresolved=[[k,c] for k in keys for c in q.KEY_NAMES if not keys[k]['history'][-1]['verification'][c]['certified']])
def group_stats(rows):
    arms=sorted(rows[0]['methods']) if rows else []
    res={};vec=[]
    for r in rows:vec.append({a:v['final'] for a,v in r['methods'].items()})
    for a in arms:
        metrics={}
        for f in ('hit','extra','pre','false_charge'):
            vals=[r[a][f] for r in vec]
            yes=sum(v is True for v in vals)
            metrics[f]=dict(**proportion(yes,len(vals)),unresolved=vals.count(None),determinate=proportion(yes,sum(v is not None for v in vals)))
        for f in ('fact','severity','drop'):metrics[f]=dict(Counter(r[a][f] for r in vec))
        metrics['old_effective']=sum((r['methods'][a]['old'] or {}).get('quality')=='effective' for r in rows)
        metrics['old_pass_fates']=dict(Counter(r['methods'][a]['final']['drop'] for r in rows if (r['methods'][a]['old'] or {}).get('quality')=='effective'))
        metrics['extra_only']=sum(r[a]['extra'] is True and r[a]['pre'] is not True for r in vec)
        metrics['prespecified_eligible']=sum(bool(r['reference']['issues']) for r in rows)
        if metrics['old_effective'] or any(r['methods'][a]['old'] for r in rows):
            pp=[dict(O=dict(hit=(r['methods'][a]['old'] or {}).get('quality')=='effective'),N=dict(hit=r['methods'][a]['final']['hit'] is True)) for r in rows]
            metrics['change_from_old']=paired(pp,'O','N')
        res[a]=metrics
    binary=[{arm:dict(hit=v['hit'] is True) for arm,v in r.items()} for r in vec]
    pairs=dict(determinate=paired(vec),all_assigned=paired(binary),false_charge=paired(vec,metric='false_charge'),prespecified=paired(vec,metric='pre'))
    if 'A' in arms:pairs['old_fusion_vs_direct']=paired(binary,'A','B')
    return dict(n=len(rows),methods=res,pairs=pairs,unmatched_reference_papers=[r['id'] for r in rows if not r['reference']['issues']],
        agreement_check=sum(bool(r['methods']['B'].get('cross')) for r in rows))
def compute():
    rows=read(R/'papers.json');keys=sealed('control_keys');exams=sealed('exam_answers');cfg=plan();checks=read(R/'exam_independent.json')
    s={g:group_stats([r for r in rows if r['group']==g]) for g in ('primary','regression','new')}
    s['primary_without_diagnostics']=group_stats([r for r in rows if r['group']=='primary' and not r['diagnostic']])
    s['primary_reference_complete']=group_stats([r for r in rows if r['group']=='primary' and r['reference']['issues'] and not r['reference']['omitted']])
    s['exam']=exam_stats(keys,exams,cfg['style'],checks)
    ledger=read(R/'calls.json')
    s['calls']=dict(counts=dict(Counter(x['status'] for x in ledger)),models=dict(Counter(x['model'] for x in ledger if x['status']=='completed')),
        tokens=dict(sum((Counter(x.get('usage',{})) for x in ledger if x['status']=='completed'),Counter())))
    return s
def check():
    cfg=plan();require_registered()
    assert all(filehash(OLD/k)==v for k,v in cfg['previous_files'].items())
    for n in ('control_keys','cached_references','new_references','exam_answers'):sealed(n)
    rows=read(R/'papers.json');old={r['id']:r for r in read(OLD/'papers.json')}
    assert len({r['id'] for r in rows})==len(rows)
    for group,expected in [('primary',cfg['primary']),('regression',cfg['regression']),('new',read(R/'prospective_roster.json')['sample'])]:
        assert {r['id'] for r in rows if r['group']==group}==set(expected)
        lock=read(R/(group+'_natural_lock.json'))
        assert H({k:lock[k] for k in ('votes','method_join','required_cross')})==lock['sha256']
        assert H(read(R/(group+'_verification_selection.json')))==lock['required_cross']
        for rr in (r for r in rows if r['group']==group):
            votes={};join={}
            for a,v in rr['methods'].items():
                mid=v['mask']
                if not mid:continue
                msg={f:v['answer'].get(f,'') for f in ('quote','interpretation','judgment','evidence','importance')}
                votes[mid]=dict(message_hash=H(msg),initial=v['initial'],secondary=v['cross']);join[a]=mid
            assert H(votes)==lock['votes'][rr['id']] and H(join)==lock['method_join'][rr['id']]
    for r in rows:
        for a,v in r['methods'].items():
            assert H(v['answer'])==v['answer_hash']
            if r['id'] in old:assert old[r['id']]['free'][a]['answer']==v['answer']
            if v['initial']:
                check=v.get('cross');raw=v['initial']
                if check:
                    raw=check['resolution'] or (raw if raw['fact']['source_ok'] else check['second'])
                assert fields(raw,check)==v['final']
            if v['old']:assert old[r['id']]['free'][a]['quality']==v['old']['quality']
    ledger=read(R/'calls.json')
    completed=[c for c in ledger if c['status']=='completed']
    assert len({(c['paper'],c['call']) for c in completed})==len(completed)
    assert all(c['effort']=='high' and len(c['request_sha256'])==64 for c in completed)
    assert compute()==read(R/'summary.json')
    print('Verified prior artifact hashes, exact cached answers, all locked keys and paired statistics.')
if __name__=='__main__':
    if sys.argv[-1]=='replay':check()
    else:bundle();public('summary.json',compute())
