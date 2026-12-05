"""Recompute all paper-level results from the portable artifacts, without corpus or network."""
from collections import Counter
from pathlib import Path
import json
from design import ROOT,REPORT,read,digest
from summarize import compute
from run import require_seal

def main():
    require_seal()
    rows=read(REPORT/'papers.json')
    summary=read(REPORT/'summary.json')
    cohort=read(REPORT/'cohort.json')
    refs=read(REPORT/'references.json')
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
    print('Reproduced both cohorts, endpoints, flips, confusion matrices, all freeze hashes and call counts.')

if __name__=='__main__':
    main()
