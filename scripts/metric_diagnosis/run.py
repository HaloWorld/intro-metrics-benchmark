"""Run isolated manuscript sessions, source checks and anonymous mirror ballots."""
import argparse, sys
from layout import *
from functools import lru_cache

PRES=['ft','ff','major','minor','style','copy']
KINDS={'fact':('ft','ff'),'importance':('major','minor'),'style':('major','style'),'repeat':('major','copy')}
def out(k,name):return LOCAL/'records'/k/(name+'.json')
def store(k,name,data):write(out(k,name),data);return data
def load(k,name):return read(out(k,name))
def records(x):return [{'evidence':x['decisive_evidence']},x['left'],x['right']]
def image_pages(k,msgs):
    return prior.pages(k,[v for m in msgs for v in m['evidence']],8)
def opaque(*xs):return 'z'+H([SEED,*xs])[:18]
def masked(k,tag,names,msgs,flip=False):
    order=hashed_order(names,'order-'+tag+k)
    if flip:order=list(reversed(order))
    return order,{'left':msgs[order[0]],'right':msgs[order[1]]}
def ballot(k,tag,names,msgs,flip=False,deep=False):
    order,packet=masked(k,tag,names,msgs,flip)
    # Page order is independent of side/order; no provenance is exposed to the judge.
    imgs=sorted(set(image_pages(k,[msgs[n] for n in names])))
    ticket=opaque(k,tag,'reverse' if flip else 'first','deep' if deep else 'ballot')
    v=assess.checked(k,ticket,OTHER if deep else JUDGE,(q.DEEP if deep else q.PICK)+'\n匿名完整意见：'+short(packet),
                     q.READ if deep else q.BALLOT,imgs,records)
    return dict(order=order,**v,ticket=ticket)
def deep(k):
    raw={a:getmsg(k,a) for a in 'BC'}
    return store(k,'reading',ballot(k,'source-reading',list('BC'),raw,deep=True))
def make(k):
    anchor=getmsg(k,fixed()['anchors'][k]);imgs=image_pages(k,[anchor])
    def request(tag,correction=''):
        return client.call(k,tag,MODEL,q.MAKE+'\n真实匿名原意见：'+short(anchor)+correction,q.CRAFT,imgs)
    def valid(x):
        return all(prior.good(k,x[t]) for t in ('fact_frame','importance_frame')) and x['fact_true'].strip()!=x['fact_false'].strip() and x['critical'].strip()!=x['secondary'].strip()
    first=request('construct')
    last=first if valid(first) else request('construct-source','\n修正页码或逐字引文，保留原问题：'+short(first))
    return store(k,'draft',dict(anchor=anchor,first=first,draft=last,traceable=valid(last)))
def presentations(k):
    src=load(k,'draft');z=src['draft'];base=src['anchor'];msgs={}
    for n,slot in [('ft','fact_true'),('ff','fact_false'),('major','critical'),('minor','secondary'),('style','paraphrase')]:
        frame=z['fact_frame' if n in ('ft','ff') else 'importance_frame']
        msgs[n]=dict(quote=base['quote'],interpretation=frame['interpretation'],
                     judgment=frame['before']+z[slot]+frame['after'],evidence=frame['evidence'],importance='')
    msgs['copy']=dict(msgs['major'])
    return msgs
def reference(job):
    k,kind=job;names=KINDS[kind];msgs=presentations(k)
    order,packet=masked(k,'reference-'+kind,names,msgs)
    t=opaque('independent-key',k,kind)
    obj=assess.checked(k,t,OTHER,q.SOLVE+'\n匿名意见：'+short(packet),q.KEY,image_pages(k,[msgs[n] for n in names]),lambda x:[x])
    return store(k,'reference-'+kind,dict(**obj,order=order,ticket=t))
def freeze_keys():
    reg=fixed();allkeys={};control={};inspected=read(ROOT/'physical_fact_checks.json')
    for k in reg['holdout']:
        msgs=presentations(k);control[k]=dict(draft=load(k,'draft'),messages=msgs)
        allkeys[k]={}
        for kind,names in KINDS.items():
            if kind=='fact' and inspected[k].get('source_formula_visual_recovery'):
                # Printed mathematical glyphs verified against the actual page. Preserve the literal failure.
                t=opaque('independent-key',k,kind)
                first=read(LOCAL/'calls'/k/(t+'.json'))['output']
                expected_citations=control[k]['draft']['draft']['fact_frame']['evidence']
                assert first['evidence']==expected_citations and all(e['page']==inspected[k]['page'] for e in first['evidence'])
                order,_=masked(k,'reference-'+kind,names,msgs)
                z=dict(output=first,order=order,ticket=t,source_ok=True,literal_source_ok=False,physical_recovery='Same three independent citations as source-checked definition, equations (2) and (3).')
            else:z=load(k,'reference-'+kind)
            x=z['output'];reverse=z['order'][0]!=names[0]
            facts=[x['left_fact'],x['right_fact']][::(-1 if reverse else 1)]
            expected='equivalent' if kind in ('style','repeat') else 'right_stronger' if reverse else 'left_stronger'
            condition={'fact':facts==['correct','wrong'] and x['difference']=='one_factual_change' and x['directly_checkable'],
                       'importance':facts==['correct','correct'] and x['difference']=='one_editorial_focus',
                       'style':x['difference'] in ('wording_only','identical'),'repeat':msgs[names[0]]==msgs[names[1]]}[kind]
            manuscript_matches=all(prior.good(k,msgs[n]) for n in names)
            physical_override=kind=='fact' and inspected[k].get('source_formula_visual_recovery',False)
            certified=(x['relation']==expected and condition and z['source_ok'] and (manuscript_matches or physical_override))
            # Identity is definitional, independent of any model reference or the correctness of the repeated opinion.
            if kind=='fact':certified=certified and inspected[k]['confirmed']
            if kind=='repeat':certified=msgs[names[0]]==msgs[names[1]]
            allkeys[k][kind]=dict(certified=bool(certified),submitted_literal_match=manuscript_matches,visual_formula_recovery=physical_override,type={'fact':'source_fact','importance':'editorial_model_proxy','style':'semantic_model_check','repeat':'byte_identity'}[kind],
                                    expected=names[0] if kind in ('fact','importance') else 'tie',check=z)
    for name,value in [('controlled.json',control),('reference_keys.json',allkeys)]:
        f=ROOT/name
        if f.exists():assert value==read(f)
        else:write(f,value)
    lock=ROOT/'validation_key_lock.json'
    hashes={n:sig(ROOT/n) for n in ('controlled.json','reference_keys.json','physical_fact_checks.json')}
    if lock.exists():assert read(lock)['sha256']==hashes
    else:write(lock,dict(utc=now(),sha256=hashes))
def locked():
    assert all(sig(ROOT/n)==s for n,s in read(ROOT/'validation_key_lock.json')['sha256'].items())
def legacy(k,n,msg):
    ticket=opaque(k,n,'old-standalone');tid='T'+ticket[1:7];mid='M'+ticket[-6:]
    packet=dict(targets={tid:msg['quote']},messages={mid:dict(target=tid,**{a:v for a,v in msg.items() if a!='quote'})})
    prompt=p.BLIND+'\nAnonymized material:\n'+short(packet)
    valid=lambda z:[x['id'] for x in z['targets']]==[tid] and [i for g in z['groups'] for i in g['ids']]==[mid]
    ans=assess.checked(k,ticket,JUDGE,prompt,p.audit_schema(packet['targets'],packet['messages']),image_pages(k,[msg]),lambda z:z['groups'],valid)
    return store(k,'legacy-'+n,dict(ticket=ticket,**ans))
@lru_cache(maxsize=1)
def refs():return read(AUD/'cached_references.json')
def binary(job):
    k,n=job;msg=presentations(k)[n];legacy(k,n,msg)
    mid=opaque(k,n,'decisive')
    return assess.grade(k,mid,dict(msg=msg),refs()[k])
def secondary(jobs):
    from math import ceil
    a={};rest=[]
    for k in fixed()['holdout']:
        grades=[assess.verdict(prior.get(k,'grade-'+opaque(k,n,'decisive'))) for n in PRES]
        why=assess.mandatory_reasons(grades)
        if why:a[k]=why
        else:rest.append(k)
    for k in hashed_order(rest,'agreement-audit')[:ceil(len(rest)/5)]:a[k]=['random_agreement']
    write(ROOT/'secondary_selection.json',a)
    def one(job):
        k,n=job
        return assess.cross(k,opaque(k,n,'decisive'),dict(msg=presentations(k)[n]),refs()[k])
    prior.parallel([(k,n) for k,n in jobs if k in a],one,WORKERS)
def pair_control(job):
    k,kind,j=job
    return store(k,'control-'+kind+'-'+str(j),ballot(k,'validation-'+kind,list(KINDS[kind]),presentations(k),bool(j)))
def natural(job):
    k,j=job
    msgs={a:getmsg(k,a) for a in 'BC'}
    return store(k,'natural-'+str(j),ballot(k,'retrospective',list('BC'),msgs,bool(j)))
def prepare(job):
    k,task=job
    return make(k) if task=='make' else deep(k)
if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('phase');cli.add_argument('--workers',type=int,default=10);args=cli.parse_args()
    WORKERS=args.workers;f=verify();ks=f['holdout'];g=args.phase
    if g!='lock':
        import pacing
        pacing.install(client,LOCAL)
    if g=='prepare':
        todo=[(k,'make') for k in ks]+[(k,'deep') for k in f['diagnostic_same']+f['diagnostic_different']+['B03-2024']]
        prior.parallel(hashed_order(todo,'prep'),prepare,WORKERS)
    elif g=='references':prior.parallel(hashed_order([(k,c) for k in ks for c in KINDS],'key-order'),reference,WORKERS)
    elif g=='lock':freeze_keys()
    else:
        locked()
        single=hashed_order([(k,n) for k in ks for n in PRES],'binary-order')
        if g=='binary':prior.parallel(single,binary,WORKERS)
        elif g=='secondary':secondary(single)
        elif g=='pairs':prior.parallel(hashed_order([(k,c,j) for k in ks for c in KINDS for j in (0,1)],'controls'),pair_control,WORKERS)
        elif g=='natural':
            assert all(sig(ROOT/n)==h for n,h in read(ROOT/'validation_result_lock.json')['sha256'].items())
            gate=read(ROOT/'validation.json')['gate']
            print('Retrospective votes; eligible for interpretation:',gate['pair']['eligible'],flush=True)
            prior.parallel(hashed_order([(k,j) for k in f['primary'] for j in (0,1)],'natural'),natural,WORKERS)
        else:raise ValueError(g)
