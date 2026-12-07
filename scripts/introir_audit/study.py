"""Run the three registered audit experiments through the existing manuscript reader."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import random
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
PRE=ROOT/'scripts/introir_study'
sys.path.insert(0,str(PRE))
import design as d, client, reader, protocol as p
import rules as q

OLD=ROOT/'reports/introir_vs_llm'
R=ROOT/'reports/introir_judge_audit'
L=ROOT/'local/introir-judge-audit'
client.LOCAL=L
MODEL=p.MODEL
JUDGE=p.READER
OTHER='gpt-6.1-terra'
read,write,H=d.read,d.write,d.hashed
SEED='editorial-audit-20261205-01'
def utc():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def filehash(path):return d.digest(path.read_bytes())
def random_order(items,salt):
    return sorted(items,key=lambda v:H([SEED,salt,v]))
def paper_out(k,name):return L/'results'/k/(name+'.json')
def put(k,name,x):
    write(paper_out(k,name),x)
    return x
def get(k,name):return read(paper_out(k,name))
def plan():return read(R/'registration.json')
def pages(k,ev,cap=8):
    return list(dict.fromkeys(x['page'] for x in ev if isinstance(x.get('page'),int) and 1<=x['page']<=len(d.manuscript(k)[1])))[:cap]
def good(k,x):return all(ok for _,ok in reader.source_checks(k,x))
def short(v):return reader.encode(v)
def register():
    if (R/'registration.json').exists():raise ValueError('registration exists')
    c=read(OLD/'cohort.json')
    controls=d.stratified(c['regression'],14,'editorial-audit-control-papers-v1')
    style=d.stratified(controls,8,'editorial-audit-style-v1')
    hist=read(OLD/'cohort.json')
    unused=[r['id'] for r in hist['roster'] if r['group']=='excluded' and r['history']==['factor_runs_only_in_available_scientific_review_records']]
    info=dict(version=1,registered_utc=utc(),baseline_commit='00af4af25544c91969c7515b4fd61ad6c79c8cf4',
        previous_files={n:filehash(OLD/n) for n in ('papers.json','cohort.json','blind_verdicts.json','summary.json','freeze.json','secondary.json')},
        reader_files={n:filehash(PRE/n) for n in ('reader.py','protocol.py','client.py','design.py','blind.py')},
        audit_prompt_sha256=filehash(Path(q.__file__)),seed=SEED,controls=controls,style=style,primary=c['primary'],regression=c['regression'],undisturbed_remaining=unused,
        diagnostic_only=['B03-2024','C03-2025'],pilot=c['pilot'],
        models=dict(systems=MODEL,old_judge=JUDGE,key_author=MODEL,key_checker=OTHER,reference_author=OTHER,blind_fact=JUDGE,blind_alignment=OTHER,cross='independent authorized model family if reachable, otherwise independent '+OTHER+' high; actual service and disputes logged',effort='high'),
        protocol={
         'exposures':'Control papers are an area-stratified hash sample of the 20 regression papers. Controls do not use natural answer text and are never pooled with it. Record the two diagnostic IDs in the 40 for denominator continuity, separate sensitivity excluding them; no inference from targeted diagnoses. No test600 or holdout70.',
         'controls':'For each paper one source issue, three naturalistic constructed opinions, one differing decisive detail for false. Independently verify all keys from the body blind to writer labels. One source-only revision allowed before locking. Preserve all disputed/no-consensus keys and source failures separately. Nominal key analyses as sensitivity. 14 plain triples, prespecified 8 papers × 3 style pairs plus an identical-plain replicate on each. The old judge sees one randomized opaque ID per fresh independent session, same original rubric, schema, model and page mechanism. Effective alone passes. Style rate uses pairs with independently certified semantics. Show directions, passing marginals and identical-wording repeat instability. One blinded randomly ordered critical-vs-secondary plain pair/paper; ties allowed. Do not infer natural error prevalence.',
         'reference':'Before opening natural outputs in the scoring pipeline, a paper-only session selects source pages and locks at most two factual editorial issues with the concrete consequence of reversing the fact. No issue and supported contributions are valid. All citation excerpts checked against the physical source; one source recheck, then withhold unresolved issues. References frozen before ratings and prospective answers. Independent blind reviewers can validate outside-key discoveries.',
         'scoring':'For each untouched natural answer first independent source-only fact/severity/false-charge/decisiveness judgment, then a distinct source+reference session scores prespecified fact match and extra discoveries. An effective decisive hit requires correct fact, adequate contestant evidence, concrete decisive consequence and verified pre-hit or genuine extra. Separate fixed-reference hits, extras, false accusations, severity, factual error and abstention. Empty reference makes prespecified coverage inapplicable; verified extras still possible. Source unresolved or genuine adjudicator impasse is uncertain, not a wrong fact. Primary all-assigned endpoint counts confirmed hits (show bounds); both-arms determinate sensitivity separately. No full-paper recall claim.',
         'verification':'Second blinded cross-check of every paper with arm-wise difference in effective hit, fact, severity or false charge, any prospective/cached extra, intra-audit inconsistency or disputed ruling, and a hash-selected 20% of other agreement papers per cohort (ceil). Check all issued arms of each chosen paper. If first vs independent reviewer substantively differ use an anonymized tie-break against the paper (third fresh session). Withhold impasses to a fully masked expert packet. Cross-check any confirmed false control pass and an independent 20% control agreement sample against the locked key. Different-family credentials and actual successful calls are reported.',
         'inference':'Within each cohort and paper population report counts, Wilson 95% for absolute rates, paper-cluster 19,999 bootstrap (seed 20261205) for differences and grouped multi-opinion/style rates. Also use an exact Clopper-Pearson upper bound for discordance with zero flips, and exact McNemar for paired binary outcomes; degenerate zero interval is descriptive only. Do not add cohorts, style repeats, or diagnostic comparisons as independent papers. Ties retained.',
         'prospective':'Freeze the quoted new instruction, scoring and sample policy before fresh answers. No outcome-based eligibility or replacement. Use all 3 strict remaining as the common eligible core; any expansion of this arm awaits the user’s scope decision. Use the same unmodified prior 2-pass reader, equal high effort, full paper, up to four image pages/queries, default token ceiling, only existing IR difference. No new factor or reviewer harness. Exclude all 60 cached papers, all controlled papers and prior per-paper tuning; record exposure individually.',
         'decision':'Prioritize a primary metric change when many formerly valid responses fail a validated decisive target and valid secondary controls pass. Prioritize judge repair when independently confirmed false passes, unjustified charges, or presentation effects beyond repeat noise explain results. Prioritize system differences only with paired evidence, no equivalence from zero flips. Limits can coexist.'},new_question=q.QUESTION)
    write(R/'registration.json',info)
def require_registered():
    s=plan()
    assert filehash(Path(q.__file__))==s['audit_prompt_sha256']
    assert all(filehash(PRE/k)==v for k,v in s['reader_files'].items())
def controls(k):
    def propose(tag,feedback=''):
        return client.call(k,tag,MODEL,q.KEY_WRITE+feedback,q.CARDS)
    def check(pack,tag):
        order=random_order(q.KEY_NAMES,k+tag)
        codes={key:'V'+H([SEED,k,tag,key])[:7] for key in order}
        passage=[]
        for key in order:
            v=pack[key]
            versions=random_order([v['plain'],v['polished']],k+tag+key)
            passage.append(dict(id=codes[key],interpretation=v['interpretation'],wordings=versions,importance=v['importance'],evidence=v['evidence']))
        req=q.KEY_CHECK+'\nOriginal target: '+pack['target']+'\nAnonymous opinions: '+short(passage)
        result=client.call(k,tag,OTHER,req,q.KEY_SCHEMA,pages(k,[e for v in passage for e in v['evidence']]))
        idx={v['id']:v for v in result['items']}
        return {key:idx[codes[key]] for key in order if codes[key] in idx}
    history=[]; feedback=''
    for n in range(2):
        pack=propose('exam-author-'+str(n+1),feedback)
        verified=check(pack,'exam-key-check-'+str(n+1))
        target_ok=reader.match(pack['target'],d.manuscript(k)[0])
        status={}
        for key in q.KEY_NAMES:
            v=verified.get(key,{})
            status[key]=dict(certified=bool(target_ok and v.get('category')==key and v.get('evidence_real') and not v.get('flag_dispute') and good(k,v) and good(k,pack[key])),
                            equivalent=bool(v.get('equivalent')),source=good(k,pack[key]),checker=v)
        history.append(dict(draft=pack,verification=status,target_ok=target_ok))
        if all(v['certified'] and (k not in plan()['style'] or v['equivalent']) for v in status.values()):break
        feedback='\nBefore the key or any judge outcomes have been seen, repair these source or classification ambiguities. Keep the issue if possible. For a true secondary opinion provide a useful accurate annotation that omits the central consequence. False must contradict an explicit source fact. Use short body quotes locatable in the text as supplied. Previous draft and blind assessment: '+short(history[-1])
    return put(k,'controlled-key',dict(history=history))
def reference(k):
    a=client.call(k,'decisive-reference-read',OTHER,q.RPLAN,q.PLAN_SCHEMA)
    imgs=[i for i in a['pages'] if 1<=i<=len(d.manuscript(k)[1])][:5]
    prompt=q.REF+'\nNeutral reading notes: '+a['notes']
    val=client.call(k,'decisive-reference-key',OTHER,prompt,q.REF_SCHEMA,imgs)
    start=val
    if len(val['issues'])>2 or any(not good(k,v) for v in val['issues']):
        locs=pages(k,[e for v in val['issues'] for e in v['evidence']])
        val=client.call(k,'decisive-reference-source',OTHER,prompt+'\nRecheck physical page transcription. Use at most two decisive issues, each with a short CONTIGUOUS exact textual body/caption fragment. Previous draft: '+short(val),q.REF_SCHEMA,list(dict.fromkeys(locs+imgs))[:8])
    accepted=[v for v in val['issues'][:2] if good(k,v) and v['counterfactual'].strip()]
    return put(k,'reference',dict(issues=accepted,omitted=[v for v in val['issues'] if v not in accepted],scope_note=val['scope_note'],original=start,pages=imgs))
def lock(name,ids,local_name):
    path=R/(name+'.json')
    result={k:get(k,local_name) for k in ids}
    if path.exists():
        assert read(path)==result
    else:write(path,result)
    label=R/(name+'_lock.json')
    if label.exists():assert read(label)['sha256']==filehash(path)
    else:write(label,dict(utc=utc(),sha256=filehash(path),ids=ids))
def sealed(name):
    v=R/(name+'.json');assert filehash(v)==read(R/(name+'_lock.json'))['sha256'];return read(v)
def parallel(items,fn,n):
    failures=[]
    with ThreadPoolExecutor(n) as pool:
        fs={pool.submit(fn,x):x for x in items}
        for i,f in enumerate(as_completed(fs),1):
            try:f.result()
            except Exception as e:failures.append((str(fs[f]),str(e)))
            if i%10==0 or i==len(fs):print('completed',i,'/',len(fs),'failures',len(failures),flush=True)
    if failures:raise RuntimeError(str(failures))
def main():
    a=argparse.ArgumentParser();a.add_argument('phase');a.add_argument('--workers',type=int,default=8)
    p0=a.parse_args();ph=p0.phase
    if ph=='register':register();return
    require_registered();s=plan()
    if ph=='prepare':
        jobs=[(k,'key') for k in s['controls']]+[(k,'ref') for k in s['primary']+s['regression']]
        def work(item):
            k,task=item
            return controls(k) if task=='key' else reference(k)
        parallel(random_order(jobs,'prep'),work,p0.workers)
    elif ph=='lock':
        lock('control_keys',s['controls'],'controlled-key');lock('cached_references',s['primary']+s['regression'],'reference')
    else:
        from assess import execute
        execute(ph,p0.workers)
if __name__=='__main__':main()
