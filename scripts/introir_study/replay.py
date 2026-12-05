"""Recompute all paper-level results from the portable artifacts, without corpus or network."""
from collections import Counter
from pathlib import Path
import json
from design import ROOT,REPORT,read,digest,hashed,normalized
from summarize import compute, pairing
from run import require_seal

def verify_secondary(rows):
    from robustness import material
    plan=read(REPORT/'secondary_protocol.json')
    report=read(REPORT/'secondary.json')
    by={r['id']:r for r in rows}
    assert hashed(plan['source_prompt'])==plan['source_prompt_sha256']
    assert len({by[k]['area'] for k in plan['primary_check']})==len(plan['primary_check'])==10
    assert {r['id'] for r in rows if r['group']=='regression'}==set(plan['regression'])
    for subset in ('primary_check','regression'):
        section=report[subset]
        data=section['papers']
        assert list(data)==plan[subset] and len(data)==section['n']
        for k,v in data.items():
            packet,mask=material(by[k])
            assert v['packet']==packet and v['key']==mask
            assert sorted(mid for g in v['judgments'] for mid in g['ids'])==sorted(packet)
            verdicts={}
            for g,checks in zip(v['judgments'],v['source_checks'],strict=True):
                assert [c[0] for c in checks]==[e['page'] for e in g['evidence']]
                quality=g['quality'] if checks and all(ok for _,ok in checks) else 'unreviewed'
                verdicts.update({mid:quality for mid in g['ids']})
            assert v['qualities']=={arm:verdicts[mid] for arm,mid in mask.items()}
        for arm,counts in section['counts'].items():
            assert Counter(v['qualities'][arm] for v in data.values())==counts
        def effective(arm):
            return [v['qualities'][arm]=='effective' if v['qualities'][arm]!='unreviewed' else None for v in data.values()]
        for a,b in [('A','A_full'),('A_full','B'),('A','B'),('B','C')]:
            if a in section['counts'] and b in section['counts']:
                assert pairing(effective(a),effective(b))==section['paired'][a+'_'+b]
    calls=report['ledger']
    assert {r['paper'] for r in calls}==set(plan['primary_check']+plan['regression'])
    assert all(r['model']==plan['model'] and r['effort']==plan['reasoning'] and r['status']=='completed' for r in calls)

def main():
    require_seal()
    rows=read(REPORT/'papers.json')
    summary=read(REPORT/'summary.json')
    cohort=read(REPORT/'cohort.json')
    refs=read(REPORT/'references.json')
    masked=read(REPORT/'blind_verdicts.json')
    lock=read(REPORT/'blind_lock.json')
    assert hashed(masked)==lock['anonymous_records_sha256']
    for row in rows:
        key=row['id']
        anon=masked[key]
        assert hashed(anon)==lock['per_paper_sha256'][key]
        targets={normalized(q):tid for tid,q in anon['free_packet']['targets'].items()}
        target_key={a:targets[normalized(r['quote'])] for a,r in row['selection'].items()}
        message_key={a:r['blind_id'] for a,r in row['free'].items() if 'blind_id' in r}
        fixed_key={}
        for a in ('B','C'):
            val=row['fixed'][a]
            if val:
                fixed_key[a]=next(mid for mid,ans in anon['fixed_answers'].items() if ans==val['answer'])
                judge=next(g for g in anon['fixed_verdicts'] if fixed_key[a] in g['ids'])
                assert judge['grounded']==val['grounded']
                assert val['correct']==(val['answer']['label']==refs[key]['label'] and judge['grounded'])
        for arm,mid in message_key.items():
            judge=next(g for g in anon['free_judgments']['groups'] if mid in g['ids'])
            assert judge['quality']==row['free'][arm]['quality']
        for arm,tid in target_key.items():
            assert anon['target_only_judgments'][tid]['worth']==row['selection'][arm]['worth']
        assert hashed([{'targets':target_key,'messages':message_key},fixed_key])==lock['method_key_sha256'][key]
    for group in ('primary','regression'):
        subset=[r for r in rows if r['group']==group]
        assert [r['id'] for r in subset]==cohort[group]
        assert len(subset)==len(set(r['pdf_sha256'] for r in subset))
        for r in subset:
            k=r['id']
            assert r['reference']['quote']==refs[k]['quote'] and r['reference']['label']==refs[k]['label']
            assert all(ok for _,ok in r['reference']['source_checks'])
        assert compute(subset)==summary[group],f'{group} metrics changed'
    assert set(cohort['primary']).isdisjoint(cohort['regression'])
    old=read(ROOT/'data/reports/stage5b_positive_audit.json')['historical']['lopo']
    assert summary['historical']=={k:old[k] for k in summary['historical']}
    ledger=read(REPORT/'calls.json')
    for name,keys in [('formal',set(refs)),('pilot',{cohort['pilot']})]:
        calls=[r for r in ledger if r['paper'] in keys]
        assert len(calls)==summary['usage'][name]['attempts']
        counts=Counter(r['status'] for r in calls)
        assert counts['completed']==summary['usage'][name]['completed']
        assert counts['failed']==summary['usage'][name]['failed']
    successful=[r for r in ledger if r['status']=='completed']
    assert len({(r['paper'],r['call']) for r in successful})==len(successful)
    for r in successful:
        assert set(r['client_item_types'])<=set(('agent_message','reasoning','plan_update'))
    verify_secondary(rows)
    print('Reproduced both cohorts, endpoints, flips, confusion matrices, freeze hashes, call counts and second blind review.')

if __name__=='__main__':
    main()
