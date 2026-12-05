"""Run from the repo root. Each provider response is checkpointed immediately."""
import argparse
import concurrent.futures
import random
import sys
from pathlib import Path
from design import LOCAL, REPORT, digest, hashed, read, write
import reader

def roster():
    return read(REPORT/'cohort.json')

def task_seal():
    files=['cohort.json','protocol.json','references.json']
    paths=[REPORT/n for n in files]+[Path(__file__).with_name(n) for n in ('design.py','client.py','reader.py','protocol.py','native.py','blind.py','run.py','summarize.py','repair_ref.py')]
    return {p.name:digest(p.read_bytes()) for p in paths}

def require_seal():
    expected=read(REPORT/'freeze.json')['sha256']
    if expected!=task_seal():
        raise RuntimeError('Formal run requires the registered inputs and implementation hashes.')

def perform(job):
    key,phase=job
    root=LOCAL/'derived'/key
    if phase=='reference':
        value=reader.ref_select(key)
        write(root/'reference.json',value)
    elif phase=='audit':
        import blind
        value=blind.judge(key)
        write(root/'judgment.json',value)
        write(root/'fixed-audit.json',blind.judge_fixed(key))
        write(root/'location-audit.json',blind.judge_locations(key))
    else:
        arm,task=phase.split('-')
        if task=='fixed':
            claim=read(root/'reference.json')['quote'] if key==roster()['pilot'] else read(REPORT/'references.json')[key]['quote']
        else:
            claim=None
        value=reader.review(key,arm,task,claim)
        write(root/(phase+'.json'),value)
    return key,phase

def batch(jobs,workers):
    errors=[]
    shuffle=random.Random(763057)
    shuffle.shuffle(jobs)
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        futures={pool.submit(perform,j):j for j in jobs}
        for n,f in enumerate(concurrent.futures.as_completed(futures),1):
            try:
                f.result()
                print(f'{n}/{len(jobs)} OK',*futures[f],flush=True)
            except Exception as exc:
                errors.append([*futures[f],str(exc)])
                print(f'{n}/{len(jobs)} FAILED',*errors[-1],flush=True)
    return errors

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('phase',choices=('pilot','reference','review','audit','seal'))
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--only',nargs='+')
    args=parser.parse_args()
    r=roster()
    ids=r['primary']+r['regression']
    if args.only and not set(args.only)<=set(ids):
        parser.error('only registered papers permitted')
    if args.only:
        ids=args.only
    if args.phase=='pilot':
        key=r['pilot']
        errors=batch([(key,'reference'),(key,'B-free'),(key,'C-free')],3)
        if not errors:
            errors=batch([(key,'B-fixed'),(key,'C-fixed')],2)
    elif args.phase=='seal':
        if args.only:
            parser.error('cannot seal a subset')
        refs={k:read(LOCAL/'derived'/k/'reference.json') for k in ids}
        for k,v in refs.items():
            if not all(ok for _,ok in v['source_checks']):
                raise ValueError('Unresolved reference evidence: '+k)
        write(REPORT/'references.json',refs)
        write(REPORT/'freeze.json',{'sha256':task_seal()})
        return
    elif args.phase=='reference':
        errors=batch([(k,'reference') for k in ids],args.workers)
    else:
        require_seal()
        phases=['B-free','C-free','B-fixed','C-fixed'] if args.phase=='review' else ['audit']
        errors=batch([(k,s) for k in ids for s in phases],args.workers)
    if errors:
        write(LOCAL/('failures-'+args.phase+'.json'),errors)
        sys.exit(1)

if __name__=='__main__':
    main()
