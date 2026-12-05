"""Post-unmask sensitivity: second blinded reader and complete native information."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import random
from design import LOCAL,REPORT,hashed,read,write,manuscript
import client
import protocol as p
from reader import evidence_pages,source_checks,encode
from summarize import pairing

SECOND='gpt-6.1-terra'
STORE=LOCAL/'complete-native-sensitivity'
client.LOCAL=STORE  # Separate ledger and cache from the preregistered experiment.
RULE="""Independently review the anonymously shuffled author/editor-facing opinions. Read the original sentence in context and check the actual body and original page images. A scientific conclusion may be justified even if the language is terse. Look for an in-scope counterexample to each apparent defect, a nearby already-stated qualification, mistaken ownership, a table read in the wrong direction, or a missing decisive comparison. Do not grant credit just for a plausible or eloquent revision. Apply the same standard regardless of language and length. A correct and consequential finding supported by identifiable evidence is effective; a demonstrably false diagnosis is wrong; a true but inconsequential observation is trivial; a diagnosis or evidence attribution that cannot be established is unsubstantiated. Where a submission includes an early concern, interpret it with the recorded final verdict. An overridden early concern does not become the final opinion. A supported affirmative message can be material if it changes the interpretation of the contribution. Do not impose quotas. Cluster only genuinely equivalent same-direction opinions with equivalent evidential strength, assign one verdict per cluster and cover every ID exactly once. Each judgment needs a short exact BODY quote at a physical PDF page; for plots give an exact caption fragment plus your reading of the figure in your reason. The source and images, never the contestant's reasoning alone, settle the decision. Do not infer authorship or methods."""
def register():
    co=read(REPORT/'cohort.json')
    by={v['id']:v for v in co['roster']}
    pilot=[min((k for k in co['primary'] if by[k]['area_index']==area),
               key=lambda k:hashed(['secondary-ceiling-20261205',k])) for area in range(1,11)]
    doc=dict(status='post hoc, after primary unmasking; sensitivity only',model=SECOND,reasoning='high',
        main_artifact_precedes='69bf552',selection='all 20 prior-paper regression manuscripts plus one hash-selected primary paper per area',
        primary_check=pilot,regression=co['regression'],source_prompt=RULE,source_prompt_sha256=hashed(RULE),
        comparison='Anonymous original native output and complete native readout, B and C. Full readout adds the original prescreen concern and final mismatch category when available. Never change ranking or final verification. One independent judge, identical rubric. Inspect source-trace failures blindly; no substitution or retuning. Report both native arms and both strong arms, overlap and absolute paired differences.')
    write(REPORT/'secondary_protocol.json',doc)

def material(row):
    obs={}
    for arm in ('A','B','C'):
        ans=row['free'][arm].get('answer')
        if ans and ans.get('quote'):
            obs[arm]={k:ans.get(k,'') for k in ('quote','interpretation','judgment','importance','evidence')}
            obs[arm]['prior_note']=''
    n=row['native']
    if 'A' in obs:
        x=dict(obs['A'])
        mismatch=n['verdict']['mismatch_type']
        if mismatch!='none':
            x['judgment']+=' Recorded discrepancy: '+mismatch.replace('_',' ')+'.'
        if n.get('screen'):
            pre=n['screen']
            x['prior_note']='Introduction-only concern before body verification: '+pre['reason']+' ('+pre['issue_type'].replace('_',' ')+').'
        obs['A_full']=x
    groups={}
    for a,v in obs.items():
        groups.setdefault(hashed(v),[]).append(a)
    order=list(groups.values())
    random.Random(hashed(['new-blind-order',row['id']])).shuffle(order)
    packet={};key={}
    for i,arms in enumerate(order,1):
        mid=f'J{i}'
        packet[mid]=obs[arms[0]]
        key.update({a:mid for a in arms})
    return packet,key

def inspect(row):
    k=row['id']
    packet,mask=material(row)
    schema=p.obj(groups=p.arr(p.obj(ids=p.arr(p.enum(packet)),quality=p.enum(p.QUALITY[:4]),evidence=p.EVID,reason=p.S)))
    ev=[e for m in packet.values() for e in m['evidence']]
    pages=evidence_pages(k,ev)
    for e in ev:
        n=e.get('end_page')
        if n and n not in pages and n<=len(manuscript(k)[1]):
            pages.append(n)
    prompt=RULE+'\nAnonymous opinions:\n'+encode(packet)
    answer=client.call(k,'independent-natural-review',SECOND,prompt,schema,pages[:8])
    def ids_ok(v):
        return sorted(mid for g in v['groups'] for mid in g['ids'])==sorted(packet) and all(g['ids'] for g in v['groups'])
    def valid(v):
        return ids_ok(v) and all(all(ok for _,ok in source_checks(k,g)) for g in v['groups'])
    if not valid(answer):
        additional=evidence_pages(k,[e for g in answer['groups'] for e in g['evidence']])
        answer=client.call(k,'independent-source-check',SECOND,prompt+
            '\nRecheck all IDs and provide short CONTIGUOUS, literal body phrases that occur on the specified physical pages. For a figure use its exact caption as the locator.',schema,list(dict.fromkeys(additional+pages))[:8])
    if not ids_ok(answer):
        raise ValueError('missing blinded opinion: '+k)
    write(STORE/'results'/f'{k}.json',dict(paper=k,packet=packet,key=mask,judgments=answer['groups'],
        source_checks=[source_checks(k,g) for g in answer['groups']]))

def summarize(config):
    out={}
    for subset in ('primary_check','regression'):
        data={}
        for k in config[subset]:
            r=read(STORE/'results'/f'{k}.json')
            table={mid:(g['quality'] if all(ok for _,ok in checks) else 'unreviewed') for g,checks in zip(r['judgments'],r['source_checks'],strict=True) for mid in g['ids']}
            data[k]=dict(qualities={a:table[mid] for a,mid in r['key'].items()},**r)
        arms=list(next(iter(data.values()))['qualities'])
        values={arm:Counter(v['qualities'][arm] for v in data.values()) for arm in arms}
        pairs={}
        for a,b in [('A','A_full'),('A_full','B'),('A','B'),('B','C')]:
            if a in arms and b in arms:
                def vec(arm):
                    return [v['qualities'][arm]=='effective' if v['qualities'][arm]!='unreviewed' else None for v in data.values()]
                pairs[a+'_'+b]=pairing(vec(a),vec(b))
        out[subset]=dict(n=len(data),counts=values,paired=pairs,papers=data)
    attempts=[read(f) for f in (STORE/'attempts').glob('*/*.json')]
    out['ledger']=sorted(attempts,key=lambda r:r['started_utc'])
    write(REPORT/'secondary.json',out)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('phase',choices=['register','judge','report'])
    args=ap.parse_args()
    if args.phase=='register':
        register()
    else:
        config=read(REPORT/'secondary_protocol.json')
        assert config['source_prompt_sha256']==hashed(RULE)
        if args.phase=='judge':
            papers={r['id']:r for r in read(REPORT/'papers.json')}
            keys=config['primary_check']+config['regression']
            random.Random(613923).shuffle(keys)
            with ThreadPoolExecutor(8) as pool:
                for i,_ in enumerate(pool.map(inspect,[papers[k] for k in keys]),1):
                    print('secondary masked paper',i,flush=True)
        else:
            summarize(config)
