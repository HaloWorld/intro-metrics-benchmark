"""Verify source and call chronology without looking at which method won."""
import json
from collections import Counter
from pathlib import Path
import subprocess
from design import LOCAL, REPORT, ROOT, digest, read, write, manuscript, keyed, features, ir_path, dev
from pipeline.models import sha256_json
from reader import match,source_checks

def main():
    cohort=read(REPORT/'cohort.json')
    refs=read(REPORT/'references.json')
    ids=cohort['primary']+cohort['regression']
    papers=read(REPORT/'papers.json')
    meta={r['id']:r for r in cohort['roster']}
    logs=read(REPORT/'calls.json')
    commit=subprocess.check_output(['git','log','-1','--format=%H','--',str(REPORT/'freeze.json')],cwd=ROOT,text=True).strip()
    when=subprocess.check_output(['git','show','-s','--format=%ct',commit],cwd=ROOT,text=True).strip()
    from datetime import datetime,timezone
    seal=datetime.fromtimestamp(int(when),timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    formal=[r for r in logs if r['paper'] in refs and r['call'].startswith(('B-','C-'))]
    earliest=min(r['started_utc'] for r in formal)
    assert earliest>=seal
    result=dict(baseline=cohort['baseline'],freeze_commit=commit,freeze_utc=seal,first_contender_utc=earliest,
                papers=len(ids),reference_quotes=0,reference_evidence_quotes=0,formal_reads={})
    documents=keyed(ROOT/'local/corpus-dev/documents.jsonl','doc_id')
    routes=Counter()
    for k in ids:
        row=features()[k]
        bundle=ROOT/row['bundle']
        ir=read(ir_path(k))
        assert documents[k]['version_sha256']==meta[k]['pdf_sha256']
        assert digest(ir_path(k).read_bytes())==meta[k]['ir_sha256']
        assert ir['parser_meta']['content_sha256']==row['content_sha256']==sha256_json(read(bundle/'content.json'))
        assert any(e['content_sha256']==row['content_sha256'] for e in documents[k]['extractions'])
        routes[bundle.name]+=1
        intro,_=manuscript(k)
        assert match(refs[k]['quote'],intro)
        assert all(ok for _,ok in source_checks(k,refs[k]))
        result['reference_quotes']+=1
        result['reference_evidence_quotes']+=len(refs[k]['evidence'])
    result['document_ir_route_counts']=dict(routes)
    result['connectivity_probes_outside_manuscript_ledger']={'gpt-6.2-astra':1,'gpt-6.2-sol':1,
        'prompt':'Reply only READY, no manuscript supplied','output':'READY for both'}
    for arm in ('B','C'):
        calls=[r for r in formal if r['call'].startswith(arm+'-') and r['status']=='completed']
        assert all(r['model']=='gpt-6.2-astra' and r['effort']=='high' and r['thread'] for r in calls)
        assert len({r['thread'] for r in calls})==len(calls)
        result['formal_reads'][arm]=dict(calls=len(calls),separate_threads=len(set(r['thread'] for r in calls)),
                source_page_images=sum(len(r['page_images']) for r in calls),
                usage=dict(sum((Counter(r.get('usage',{})) for r in calls),Counter())))
    eligible=set(ids)
    completed={r['id'] for r in papers}
    assert completed==eligible
    pure=[p['native']['pure_sid'] for p in papers]
    native=Counter(p['native']['origin'] or p['native']['reason'] for p in papers)
    native_path=LOCAL/'native-cache.jsonl'
    native_calls=[json.loads(l) for l in native_path.read_text().splitlines()] if native_path.exists() else []
    result['native']=dict(pure_locations=len(pure),origins=dict(native),new_api_attempts=sum(r['attempts'] for r in native_calls),
            completions=sum('result' in r for r in native_calls),usage=dict(sum((Counter(r.get('usage',{})) for r in native_calls),Counter())))
    for group in ('primary','regression'):
        masks=[read(LOCAL/'derived'/k/'judgment.json') for k in cohort[group]]
        total=sum(len(x['key']['messages']) for x in masks)
        verdicts=sum(len(x['judgment']['groups']) for x in masks)
        result[group]=dict(issued_messages=total,distinct_blind_verdicts=verdicts,equivalent_messages_collapsed=total-verdicts,
            reference_labels=dict(Counter(refs[k]['label'] for k in cohort[group])),
            source_recoveries=[k for k in cohort[group] if refs[k].get('source_recovery')],
            initial_reference_disagreements=[k for k in cohort[group] if refs[k]['initially_disagreed']])
    difficult={}
    for k in ids:
        ref=refs[k]
        if not (ref['initially_disagreed'] or ref['contested'] or ref.get('source_recovery')):
            continue
        folder=LOCAL/'calls'/k
        original='ref-exact-quote' if (folder/'ref-exact-quote.json').exists() else 'ref-proposal'
        check='ref-blind-check' if (folder/'ref-blind-check.json').exists() else 'reference-transcription-blind-check'
        initial=read(folder/(original+'.json'))['output']
        independent=read(folder/(check+'.json'))['output']
        difficult[k]=dict(proposal=initial,blind_reference=independent,locked=ref,
                          citation_recovered=bool(ref.get('source_recovery')))
    write(REPORT/'reference_checks.json',difficult)
    write(REPORT/'provenance.json',result)
    print('Manuscript hashes, all reference quotes, timestamps and reader isolation verified.')

if __name__=='__main__':
    main()
