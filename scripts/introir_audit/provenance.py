"""Verify source versions, model calls, masking and time of every formal stage."""
from datetime import datetime
from collections import Counter
from study import *

def timestamp(v):return datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
def main():
    reg=plan();rows=read(R/'papers.json');calls=read(R/'calls.json');done=[r for r in calls if r['status']=='completed']
    assert len({(r['paper'],r['call']) for r in done})==len(done)
    assert all(set(r['client_item_types'])<={'agent_message','reasoning','plan_update'} for r in done)
    assert len({r['thread'] for r in done})==len(done)
    times={name:timestamp(read(R/(name+'_lock.json'))['utc']) for name in ['control_keys','cached_references','new_references','exam_answers']}
    prior=read(OLD/'cohort.json');meta={x['id']:x for x in prior['roster']}
    strict=set(read(R/'prospective_roster.json')['sample'])
    old_ids=set(reg['primary']+reg['regression'])
    population=[]
    for v in prior['roster']:
        k=v['id']
        screen='previous_60' if k in old_ids else 'strict_unread' if k in strict else 'previous_exposure_or_missing'
        population.append(dict(id=k,area=v['area'],history=v['history'],prior_group=v['group'],prior_exclusions=v['exclusion'],
                               pdf_sha256=v.get('pdf_sha256'),ir_sha256=v.get('ir_sha256'),screen=screen))
    write(R/'population_audit.json',dict(fixed_dev=len(population),counts=dict(Counter(v['screen'] for v in population)),
         excluded_57_previous_status=dict(Counter(', '.join(v['prior_exclusions']) or v['prior_group'] for v in population if v['screen']=='previous_exposure_or_missing')),
         records=population))
    for r in rows:
        k=r['id'];assert filehash(d.pdf_path(k))==r['pdf_sha256']==meta[k]['pdf_sha256']
        if r['group']=='new':assert filehash(d.ir_path(k))==meta[k]['ir_sha256']
    first={}
    def starts(name,subset,locks):
        selected=[r for r in done if subset(r)]
        if not selected:raise RuntimeError('missing '+name)
        first[name]=min(r['started_utc'] for r in selected)
        assert all(timestamp(r['started_utc'])>=times[k]-1 for r in selected for k in locks)
    starts('old_judge_exam',lambda r:r['call'].startswith('s') and r['model']==JUDGE,['control_keys'])
    starts('regrade',lambda r:r['call'].startswith('f-'),['cached_references','exam_answers'])
    starts('prospective_read',lambda r:r['call'] in ('B-free-read','C-free-read'),['new_references','exam_answers'])
    ids=[v['id'] for v in rows if v['group']=='new']
    assert set(ids).isdisjoint(reg['primary']+reg['regression']+reg['controls'])
    lookup={}
    for a in 'BC':
        reviews=[r for r in done if r['call'] in (a+'-free-read',a+'-free-decision')]
        assert len(reviews)==2*len(ids) and {r['paper'] for r in reviews}==set(ids)
        assert all(r['model']==MODEL and r['effort']=='high' for r in reviews)
        lookup[a]=dict(turns=len(reviews),page_images=sum(len(r['page_images']) for r in reviews),model=MODEL,effort='high',
            pages_by_paper={r['paper']:r['page_images'] for r in reviews if r['call'].endswith('decision')},
            explicit_ir_queries={k:read(L/'calls'/k/(a+'-free-read.json'))['output']['sentence_ids'][:3] if a=='C' else [] for k in ids})
    original={f:filehash(OLD/f)==h for f,h in reg['previous_files'].items()}
    maskcounts={}
    natural_errors=[]
    for g in ('primary','regression','new'):
        rs=[r for r in rows if r['group']==g]
        maskcounts[g]=dict(papers=len(rs),submitted=sum(len(r['methods']) for r in rs),
            distinct_opinions=sum(len({m['mask'] for m in r['methods'].values() if m['mask']}) for r in rs),
            reference_counts=dict(Counter(str(len(r['reference']['issues'])) for r in rs)),
            papers_with_reference_issue_omitted=sum(bool(r['reference']['omitted']) for r in rs))
        for r in rs:
            for arm,v in r['methods'].items():
                if (v['old'] or {}).get('quality')!='effective' or v['final']['fact']!='wrong':continue
                k=r['id'];quotes=v['answer'].get('evidence',[])
                texts=d.manuscript(k)[1]
                anchored=sum(1 for ev in quotes if 1<=ev['page']<=ev.get('end_page',ev['page'])<=len(texts)
                             and reader.match(ev['quote'],' '.join(texts[ev['page']-1:ev.get('end_page',ev['page'])])))
                natural_errors.append(dict(paper=k,group=g,arm=arm,submitted_quotes=len(quotes),literal_quotes=anchored,
                                           independent_recheck=bool(v['cross']),missed_step=v['final']['reason']))
    write(R/'provenance.json',dict(previous_artifacts_intact=original,first_calls_utc=first,unique_sessions=len(done),
         checked_manuscripts=len(rows),prospective=lookup,scoring_counts=maskcounts,old_effective_now_factually_wrong=natural_errors,
         group_hashes={k:filehash(R/k) for k in ['papers.json','exam_answers.json','exam_independent.json','calls.json','summary.json','source_checks.json']}))
if __name__=='__main__':main()
