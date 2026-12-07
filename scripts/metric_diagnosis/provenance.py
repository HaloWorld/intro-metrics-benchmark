"""Check the actual source, prompt and page-image fingerprints and the order of newly sampled sessions."""
from datetime import datetime
from collections import Counter
from layout import *
from scripts.metric_diagnosis import run as ex
from scripts.metric_diagnosis import score

def epoch(v):return datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
def main():
    f=verify();hist=history();assert hist==read(ROOT/'prior_recount.json')
    ledger=read(ROOT/'calls.json');ok=[r for r in ledger if r['status']=='completed'];by={(v['paper'],v['call']):v for v in ok}
    assert len(by)==len(ok)==len({x['thread'] for x in ok})
    lock=read(ROOT/'validation_key_lock.json');graded=read(ROOT/'validation_result_lock.json')
    keys=read(ROOT/'reference_keys.json');controls=read(ROOT/'controlled.json')
    original=read_rows(OLD/'papers.json');audit=read_rows(AUD/'papers.json')
    assert set(f['holdout']).isdisjoint(f['diagnostic_different']+f['diagnostic_same']+f['prior_control_papers']+f['prior_worked_examples'])
    for k in f['primary']:
        assert sig(d.pdf_path(k))==original[k]['pdf_sha256']==audit[k]['pdf_sha256']
        for a in 'BC':assert getmsg(k,a)==audit[k]['methods'][a]['answer']
    ballot_retries=[]
    def validate_ballots(k,tag,names,msgs,ballots,min_time):
        assert ballots[0]['order']==ballots[1]['order'][::-1]
        for flip,b in enumerate(ballots):
            order,packet=ex.masked(k,tag,names,msgs,bool(flip));assert order==b['order']
            c=by[k,b['ticket']];assert epoch(c['started_utc'])>=epoch(min_time)-1
            imgs=sorted(set(ex.image_pages(k,[msgs[n] for n in names])))
            assert imgs==c['page_images']
            hashes=[sig(client.render(k,i)) for i in imgs];assert hashes==c['image_sha256']
            prompt=(p.BASE_INSTRUCTION+'\n'+q.PICK+'\n匿名完整意见：'+short(packet)+'\nOriginal images (in attachment order), physical pages '+json.dumps(imgs)+'.\n'+client.body(k))
            assert H([ex.JUDGE,client.FLAGS,prompt,q.BALLOT,imgs,hashes,'codex-cli 0.172.0'])==c['request_sha256']
            native=read(LOCAL/'calls'/k/(b['ticket']+'.json'))['output']
            retry=by.get((k,b['ticket']+'-source'))
            if retry:
                # Rebuild the historical mechanical source retry, including its attachment ordering.
                liked=prior.pages(k,[e for x in ex.records(native) for e in x['evidence']])
                adjusted=list(dict.fromkeys(liked+imgs))[:8]
                assert adjusted==retry['page_images']
                repair='\nCheck every requested ID and use short, exact CONTIGUOUS body text physically on the named pages. For graphics quote an actual caption fragment and explain the values in your reason. Previous request failed the ID or literal-source check.'
                prompt=(p.BASE_INSTRUCTION+'\n'+q.PICK+'\n匿名完整意见：'+short(packet)+repair+'\nOriginal images (in attachment order), physical pages '+json.dumps(adjusted)+'.\n'+client.body(k))
                shas=[sig(client.render(k,i)) for i in adjusted]
                assert H([ex.JUDGE,client.FLAGS,prompt,q.BALLOT,adjusted,shas,'codex-cli 0.172.0'])==retry['request_sha256']
                ballot_retries.append([k,b['ticket']])
                native=read(LOCAL/'calls'/k/(b['ticket']+'-source.json'))['output']
            assert b['output']==native
    vb=read(ROOT/'validation_ballots.json')
    for k in f['holdout']:
        for t in ex.KINDS:validate_ballots(k,'validation-'+t,list(ex.KINDS[t]),controls[k]['messages'],vb[k][t],lock['utc'])
        for n in ex.PRES:
            assert epoch(by[k,ex.opaque(k,n,'old-standalone')]['started_utc'])>=epoch(lock['utc'])-1
        assert controls[k]['messages']['major']==controls[k]['messages']['copy']
    nv=read(ROOT/'retrospective_ballots.json')
    for k in f['primary']:validate_ballots(k,'retrospective',list('BC'),{a:getmsg(k,a) for a in 'BC'},nv[k],graded['utc'])
    aux=ex.out('C06-2024','reference-fact')
    if aux.exists():
        late=read(aux);chosen=keys['C06-2024']['fact']['check'];assert late['order']==chosen['order']
        write(ROOT/'formula_reference_followup.json',dict(locked=chosen,source_retry=late,same_relation=chosen['output']['relation']==late['output']['relation'],
               printed_page=9,notes='The registered scientific decision used the first independent response and its visually verified printed quantifiers. The transcription retry is retained for inspection.'))
    stages={'key_utc':lock['utc'],'validation_lock_utc':graded['utc'],
            'first_natural_call_utc':min(by[k,z['ticket']]['started_utc'] for k,zs in nv.items() for z in zs)}
    expert=read(ROOT/'expert_cases.json');assert len(expert)==len({v['code'] for v in expert})==80
    out=dict(baseline=f['baseline'],current_paper_versions_verified=len(f['primary']),original_answer_pairs_verified=len(f['primary']),
             holdout_papers=len(f['holdout']),controlled_pairs=40,retrospective_pairs=40,mirrored_request_fingerprints_verified=160,mechanical_ballot_corrections_verified=ballot_retries,
             stages=stages,completed=len(ok),failed=sum(z['status']=='failed' for z in ledger),transport_interrupted=sum(z['status']=='interrupted_for_backoff' for z in ledger),unclosed=sum(z['status']=='started' for z in ledger),
             failed_attempts=[{j:z.get(j) for j in ['paper','call','started_utc','seconds','error']} for z in ledger if z['status']=='failed'],
             model_counts=dict(Counter(z['model'] for z in ok)),all_distinct_stateless_sessions=True,
             tokens=dict(sum((Counter(z['usage']) for z in ok),Counter())),human_pairwise_ratings_found=0,
             certainties=dict(fact='source-backed',importance='independent model proxy',style='independent semantic check',repeat='byte identity'),
             inputs=f['input_sha256'],result_hashes={s:sig(ROOT/s) for s in ['prior_recount.json','validation.json','systems.json','validation_ratings.json','validation_ballots.json','retrospective_ballots.json','expert_cases.json']})
    assert not out['unclosed']
    write(ROOT/'provenance.json',out)
    write(ROOT/'progress.json',dict(status='complete',validation_pairs=40,retrospective_papers=40,validated_ballot_orders=160,completed_model_sessions=len(ok),
          files=dict(controlled='validation.json',controlled_raw='validation_ratings.json',controlled_ballots='validation_ballots.json',
                     systems='systems.json',system_ballots='retrospective_ballots.json',diagnostic='deep_readings.json',provenance='provenance.json')))

if __name__=='__main__':main()
