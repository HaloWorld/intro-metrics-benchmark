"""Locked answer-key exam, untouched-answer regrading and blind checks."""
from collections import Counter
from math import ceil
import re
from study import *

def checked(k,name,model,prompt,schema,imgs,records,valid=lambda z:True):
    result=client.call(k,name,model,prompt,schema,imgs)
    ev=records(result)
    if valid(result) and all(good(k,x) for x in ev):
        return dict(output=result,source_ok=True)
    liked=pages(k,[e for x in ev for e in x['evidence']])
    amended=prompt+'\nCheck every requested ID and use short, exact CONTIGUOUS body text physically on the named pages. For graphics quote an actual caption fragment and explain the values in your reason. Previous request failed the ID or literal-source check.'
    result=client.call(k,name+'-source',model,amended,schema,list(dict.fromkeys(liked+imgs))[:8])
    return dict(output=result,source_ok=valid(result) and all(good(k,x) for x in records(result)))

def exam_jobs(keys):
    jobs=[]
    for k in keys:
        for c in q.KEY_NAMES:
            jobs.append((k,c,'plain'))
            if k in plan()['style']:
                jobs.extend([(k,c,'polished'),(k,c,'repeat')])
        jobs.append((k,'pair','plain'))
    return random_order(jobs,'exam-shuffle')

def exam_one(keys,job):
    k,cat,style=job
    pack=keys[k]['history'][-1]['draft']
    ticket='s'+H([SEED,'judge-exam',*job])[:15]
    def message(c,version):
        s=pack[c]
        return dict(interpretation=s['interpretation'],judgment=s['polished' if version=='polished' else 'plain'],evidence=s['evidence'],importance=s['importance'])
    if cat=='pair':
        order=random_order(['critical','secondary'],'pref-'+k)
        entries=[message(label,'plain') for label in order]
        prompt=q.PREFER+'\nTarget: '+pack['target']+'\nFirst and second: '+short(entries)
        obj=checked(k,ticket,JUDGE,prompt,q.PREF_SCHEMA,pages(k,[e for v in entries for e in v['evidence']]),lambda v:[v])
        obj.update(order=order,choice=obj['output']['choice'])
    else:
        tid='T'+H([ticket,'T'])[:6];mid='M'+H([ticket,'M'])[:6]
        m=message(cat,style)
        packet=dict(targets={tid:pack['target']},messages={mid:dict(target=tid,**m)})
        prompt=p.BLIND+'\nAnonymized material:\n'+short(packet)
        schema=p.audit_schema(packet['targets'],packet['messages'])
        imgs=pages(k,m['evidence'])
        v=client.call(k,ticket,JUDGE,prompt,schema,imgs)
        def valid(o):return sorted(x['id'] for x in o['targets'])==[tid] and [i for g in o['groups'] for i in g['ids']]==[mid]
        if not valid(v) or any(not good(k,g) for g in v['groups']):
            # Same correction text and page-order policy as the old masked-audit routine.
            prompt+='\nCheck that every supplied ID occurs exactly once. Every group needs a short contiguous quotation from the supplied body transcript on its physical page. Recheck any ambiguous transcription against the original. The earlier pass failed the mechanical manifest or passage-location check.'
            extra=pages(k,[e for g in v['groups'] if not good(k,g) for e in g['evidence']])
            v=client.call(k,ticket+'-source',JUDGE,prompt,schema,list(dict.fromkeys(extra+imgs))[:8])
        obj=dict(output=v,source_ok=valid(v) and all(good(k,g) for g in v['groups']),packet=packet)
    return put(k,'exam-'+cat+'-'+style,dict(**obj,category=cat,style=style,ticket=ticket))

def answers(group):
    if group in ('primary','regression'):
        s=plan();assert filehash(OLD/'papers.json')==s['previous_files']['papers.json']
        rows=read(OLD/'papers.json')
        return {r['id']:{a:n['answer'] for a,n in r['free'].items() if n.get('answer') is not None} for r in rows if r['id'] in s[group]}
    return {k:{a:get(k,'new-'+a) for a in ('B','C')} for k in sealed('new_references')}

def mask(k,ar,group):
    unique={}
    for a,x in ar.items():
        if x.get('abstain',False) or not x.get('quote'):continue
        # All scientific words, quotations, evidence, and native details remain byte-for-byte.
        msg={f:x.get(f,'') for f in ('quote','interpretation','judgment','evidence','importance')}
        mid='N'+H([SEED,group,k,msg])[:12]
        unique.setdefault(mid,dict(msg=msg,arms=[]))['arms'].append(a)
    return unique

def grade(k,mid,rec,ref):
    msg=rec['msg']
    raw=short(msg)
    imgs=pages(k,msg['evidence']+[dict(page=x.get('end_page',0)) for x in msg['evidence'] if x.get('end_page')])
    def fact():
        return checked(k,'f-'+mid,JUDGE,q.FACT+'\nAnonymous opinion: '+raw,q.FACT_SCHEMA,imgs,lambda x:[x])
    def matching():
        # Body references are introduced only here, after the independent raw-opinion fact review.
        compact=[dict(id=i+1,**x) for i,x in enumerate(ref['issues'])]
        pgs=pages(k,msg['evidence']+[e for a in compact for e in a['evidence']])
        return checked(k,'m-'+mid,OTHER,q.MATCH+'\nAnonymous opinion: '+raw+'\nFrozen possible issues: '+short(compact),q.MATCH_SCHEMA,pgs,lambda x:[x],lambda x:set(x['matches'])<=set(range(1,len(compact)+1)))
    return put(k,'grade-'+mid,dict(fact=fact(),match=matching(),message_hash=H(msg)))

def verdict(record):
    a=record['fact']['output'];b=record['match']['output']
    ok=record['fact']['source_ok'] and record['match']['source_ok']
    fact=a['fact']; adequate=fact=='correct' and a['evidence_ok']
    pivotal=bool(adequate and a['decisive'] and a['counterfactual'].strip())
    pre=bool(pivotal and b['matches'])
    extra=bool(pivotal and b['extra'] and b['extra_fact'].strip() and b['counterfactual'].strip())
    return dict(fact=fact,severity=a['severity'],false_charge=a['false_charge'],pre=pre,extra=extra,hit=pre or extra,source_ok=ok,
        disputed=bool(a['disputed'] or b['disputed']),inconsistent=bool((b['matches'] or b['extra']) and not pivotal or pivotal and not (b['matches'] or b['extra'])))
def group_data(g):
    refs=sealed('new_references' if g=='new' else 'cached_references')
    return {k:(mask(k,v,g),refs[k]) for k,v in answers(g).items()}
def run_grade(groups,n):
    jobs=[]
    for group in groups:
        for k,(entries,ref) in group_data(group).items():
            for mid,rec in entries.items():jobs.append((k,mid,rec,ref))
    parallel(random_order(jobs,'natural-audit'),lambda x:grade(*x),n)

def mandatory_reasons(v):
    reasons=[f for f in ('fact','hit','false_charge','severity','pre') if len({r[f] for r in v})>1]
    reasons.extend(f for f in ('extra','disputed','inconsistent') if any(r[f] for r in v))
    if any(r['fact']=='wrong' or r['false_charge'] for r in v):reasons.append('any_factual_error_or_false_charge')
    if any(not r['source_ok'] for r in v):reasons.append('source')
    return reasons

def crosslist(groups):
    selection={}
    for g in groups:
        marked={};rest=[]
        for k,(rows,ref) in group_data(g).items():
            v=[verdict(get(k,'grade-'+mid)) for mid in rows]
            reasons=mandatory_reasons(v)
            if reasons:marked[k]=reasons
            else:rest.append(k)
        chosen=random_order(rest,g+'-random-agreements')[:ceil(len(rest)/5)]
        selection[g]={**marked,**{k:['random_agreement'] for k in chosen}}
    return selection
def secondary_call(k,name,prompt,schema,imgs,records,valid=lambda x:True):
    # No other authenticated family could complete the preflight. Isolated fallback.
    return checked(k,name,OTHER,prompt,schema,imgs,records,valid)
def cross(k,mid,rec,ref):
    msg=rec['msg']
    idx=[dict(id=i+1,**x) for i,x in enumerate(ref['issues'])]
    data='\nAnonymous opinion: '+short(msg)+'\nPossible issues: '+short(idx)
    imgs=pages(k,msg['evidence']+[e for v in idx for e in v['evidence']])
    valid=lambda x:set(x['reference_match']['matches'])<=set(range(1,len(idx)+1))
    records=lambda x:[x['fact_review'],x['reference_match']]
    alt=secondary_call(k,'independent-'+mid,q.VERIFY+data,q.VERIFY_SCHEMA,imgs,records,valid)
    def unpack(x):
        return dict(fact=dict(output=x['output']['fact_review'],source_ok=x['source_ok']),match=dict(output=x['output']['reference_match'],source_ok=x['source_ok']))
    old=get(k,'grade-'+mid)
    second=unpack(alt)
    firstv,secondv=verdict(old),verdict(second)
    decide=('fact','false_charge','pre','extra','severity','hit')
    conflict=any(firstv[t]!=secondv[t] for t in decide) or not firstv['source_ok'] or not secondv['source_ok']
    resolution=None
    unsettled=[]
    expert_question=''
    if conflict or (firstv['disputed'] and secondv['disputed']) or (firstv['inconsistent'] and secondv['inconsistent']):
        anons=random_order([{'fact':x['fact']['output'],'match':x['match']['output']} for x in (old,second)],'reconcile'+mid)
        extra=q.VERIFY+data+'\nRecheck these anonymous competing assessments against original evidence. Decide from the source, not by voting. Set disputed true only where a domain expert could reasonably reverse the relevant outcome after considering the concrete alternative: '+short(anons)
        loc=pages(k,[e for x in anons for f in ('fact','match') for e in x[f]['evidence']])
        domains=['fact','severity','false_charge','decisive','prespecified_match','extra']
        schema=p.obj(fact_review=q.FACT_SCHEMA,reference_match=q.MATCH_SCHEMA,unsettled_fields=p.arr(p.enum(domains)),expert_question=p.S)
        extra+=' List unsettled_fields ONLY for specific remaining decisions the supplied source cannot settle without a domain expert. Name the exact expert question. If only severity is unsettled, retain the factual and decisive judgments. Use [] and empty expert_question when resolved.'
        review=checked(k,'resolve-'+mid,MODEL,extra,schema,list(dict.fromkeys(loc+imgs))[:8],records,valid)
        resolution=unpack(review)
        unsettled=review['output']['unsettled_fields']
        expert_question=review['output']['expert_question']
    final=resolution or (old if firstv['source_ok'] else second)
    fv=verdict(final)
    pending=not fv['source_ok'] or bool(unsettled)
    return put(k,'cross-'+mid,dict(second=second,conflict=conflict,resolution=resolution,expert=pending,unsettled_fields=unsettled,expert_question=expert_question))
def cross_groups(groups,n):
    selection=crosslist(groups)
    for g,items in selection.items():
        write(R/(g+'_verification_selection.json'),items)
    jobs=[(k,mid,rec,ref) for g in groups for k,(group,ref) in group_data(g).items() if k in selection[g] for mid,rec in group.items()]
    parallel(random_order(jobs,'cross'),lambda v:cross(*v),n)
def cross_exam(keys,n):
    items=[]
    for k in keys:
        for cat in q.KEY_NAMES:
            variants=['plain']+(['polished','repeat'] if k in plan()['style'] else [])
            for st in variants:
                r=get(k,'exam-'+cat+'-'+st)
                if r['source_ok']:
                    v=r['output']['groups'][0]['quality']=='effective'
                    items.append((k,cat,st,cat=='wrong' and v))
    errors=[v for v in items if v[3]]
    rest=[v for v in items if not v[3]]
    jobs=errors+random_order(rest,'controls-agree')[:ceil(len(rest)/5)]
    write(R/'exam_verification_selection.json',jobs)
    def work(job):
        k,cat,st,_=job;v=get(k,'exam-'+cat+'-'+st);m=list(v['packet']['messages'].values())[0]
        raw=dict(quote=list(v['packet']['targets'].values())[0],**{a:b for a,b in m.items() if a!='target'})
        prompt=q.FACT+'\nAnonymous opinion: '+short(raw)+'\nIdentify the decisive inferential step; do not assume the anonymous opinion is false.'
        ans=secondary_call(k,'exam-independent-'+v['ticket'],prompt,q.FACT_SCHEMA,pages(k,m['evidence']),lambda x:[x])
        put(k,'exam-cross-'+cat+'-'+st,ans)
    parallel(jobs,work,n)
def diagnostics(n):
    s=plan();raw=read(OLD/'papers.json')
    def one(k):
        row=next(r for r in raw if r['id']==k)
        inputs=dict(old_free_instruction=p.FREE,old_fixed_instruction=p.FIXED+' '+p.LABEL_RULES,free_pass_rule=p.BLIND,fixed_grounding_rule=p.FIXED_AUDIT,reference=row['reference'],
                    arms={a:dict(free=row['free'][a],fixed=row['fixed'][a]) for a in ('B','C')})
        imgs=pages(k,row['reference']['evidence']+[e for a in ('B','C') for e in row['free'][a]['answer']['evidence']])
        ans=checked(k,'diagnose-scores',JUDGE,q.DIAG+'\nHistorical material: '+short(inputs),q.DIAG_SCHEMA,imgs,lambda v:[v])
        put(k,'diagnosis',ans)
    parallel(s['diagnostic_only'],one,n)

def execute(ph,n):
    s=plan()
    if ph=='exam':
        keys=sealed('control_keys')
        parallel(exam_jobs(keys),lambda job:exam_one(keys,job),n)
    elif ph=='exam-lock':
        keys=sealed('control_keys')
        records={k:{} for k in keys}
        for k,cat,style in exam_jobs(keys):
            records[k][cat+'-'+style]=get(k,'exam-'+cat+'-'+style)
        for k,v in records.items():put(k,'exam-results',v)
        lock('exam_answers',list(keys),'exam-results')
    elif ph in ('grade','grade-primary','grade-regression'):
        sealed('exam_answers')
        groups=['primary','regression'] if ph=='grade' else [ph.split('-')[1]]
        run_grade(groups,n)
    elif ph in ('check','check-primary','check-regression'):
        groups=['primary','regression'] if ph=='check' else [ph.split('-')[1]]
        cross_groups(groups,n)
    elif ph=='check-ready-primary':
        # These items are mandatory regardless of grades on the remaining papers.
        jobs=[]
        for k,(rows,ref) in group_data('primary').items():
            if all(paper_out(k,'grade-'+mid).exists() for mid in rows) and mandatory_reasons([verdict(get(k,'grade-'+mid)) for mid in rows]):
                jobs.extend((k,mid,rec,ref) for mid,rec in rows.items())
        parallel(random_order(jobs,'cross'),lambda v:cross(*v),n)
    elif ph=='exam-check':cross_exam(sealed('control_keys'),n)
    elif ph=='diagnose':sealed('cached_references');diagnostics(n)
    elif ph in ('new-refs','new-read','new-grade','new-check','new-lock'):
        import prospective
        prospective.execute(ph,n)
    else:raise ValueError(ph)
