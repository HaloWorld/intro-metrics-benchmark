"""Seal the anonymous adjudications before joining them to method identities."""
from design import LOCAL, REPORT, hashed, read, write

def main():
    cohort=read(REPORT/'cohort.json')
    records={}
    key_hashes={}
    for paper in cohort['primary']+cohort['regression']:
        folder=LOCAL/'derived'/paper
        free=read(folder/'judgment.json')
        fixed=read(folder/'fixed-audit.json')
        loc=read(folder/'location-audit.json')
        trail=folder/'masked-citation-recovery.json'
        fixed_answers={mid:read(folder/(arm+'-fixed.json')) for arm,mid in fixed['key'].items()}
        records[paper]=dict(free_packet=free['packet'],free_judgments=free['judgment'],
            free_source_checks=free['source_checks'],target_only_judgments=loc,
            fixed_question=read(folder/'reference.json')['quote'],fixed_answers=fixed_answers,
            fixed_verdicts=fixed['groups'],fixed_source_checks=fixed['source_checks'],
            physical_citation_recovery=read(trail) if trail.exists() else [])
        key_hashes[paper]=hashed([free['key'],fixed['key']])
    write(REPORT/'blind_verdicts.json',records)
    write(REPORT/'blind_lock.json',dict(anonymous_records_sha256=hashed(records),
        per_paper_sha256={p:hashed(v) for p,v in records.items()},method_key_sha256=key_hashes))
    print('Locked anonymous source adjudications for',len(records),'papers.')

if __name__=='__main__':
    main()
