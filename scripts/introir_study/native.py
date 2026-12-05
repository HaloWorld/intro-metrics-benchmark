"""Run the frozen Stage 5B method on registered papers using its existing components."""
import argparse
import os
from pathlib import Path
from design import LOCAL, REPORT, features, ir_path, read, write
from pipeline import fullpaper as fp, fullpaper_protocol as spec, fulltext, sentence_oof as oof
from scripts import audit_stage5b as prior, backtest_fullpaper as stage5, stage5_collect as sc

def locations(key):
    row=features()[key]
    sids=[s['sid'] for s in row['sentences']]
    texts={s['sid']:s['text'] for s in read(ir_path(key))['layer1_structure']['sentences']}
    pure=fp.top_ids(key,sids,dict(zip(sids,fp.clean_scores(row),strict=True)),1)[0]
    return sids,texts,pure

def collect_group(keys,cache,credential):
    inputs={}
    for k in keys:
        intro,query=fp.manuscript('dev',features()[k])
        inputs[k]=fp.safe_intro(intro),query
    ranks=cache.batch('study','intro',{k:fp.request('intro',v[0]) for k,v in inputs.items()},credential)
    packets={k:fp.verify_packet(features()[k],*inputs[k],ranks[k]['ranking'],
                                fulltext.safe_chunks(fulltext.read_body('dev',k))) for k in keys}
    ver=cache.batch('study','verify',{k:fp.request('verify',v) for k,v in packets.items()},credential)
    predictions={}
    for k in keys:
        unique={}
        for v in sorted(ranks[k]['ranking'],key=lambda r:-r['risk_score']):
            unique.setdefault(v['sid'],v)
        predictions[k]=dict(ranking=list(unique.values()),verified=sc.located_verdicts(ver[k],packets[k]))
    return predictions

def compute(mode='formal',credential=None):
    config=read(REPORT/'cohort.json')
    if mode=='formal':
        from run import require_seal
        require_seal()
    old,_,archived,columns,main,_=prior.cached_inputs()
    published=read(prior.REPORT)['papers']
    if mode=='pilot':
        # A separate, already-cached non-study manuscript exercises the exact native selection.
        k=next(k for k in old['corpus']['dev_draw'] if k not in config['regression'])
        keys=[k]
    else:
        keys=config['primary']+config['regression']
    training=[columns[k] for k in main]
    cache=sc.Cache(LOCAL/'native-cache.jsonl',limit=100)
    failures=[]
    missing=[k for k in keys if k not in archived]
    predictions={k:archived[k] for k in keys if k in archived}
    if credential or cache.rows:
        for i in range(0,len(missing),4):
            chunk=missing[i:i+4]
            try:
                predictions.update(collect_group(chunk,cache,credential))
            except (RuntimeError,ValueError) as exc:
                # A provider failure is not an abstention. Recover completed documents separately.
                for k in chunk:
                    try:
                        predictions.update(collect_group([k],cache,None))
                    except (RuntimeError,ValueError):
                        failures.append((k,str(exc)))
                if str(exc) in ('HTTP_401','HTTP_403','HTTP_429','HTTP_404'):
                    failures.extend((k,str(exc)) for k in missing[i+4:])
                    break
    for k in keys:
        ids,texts,pure=locations(k)
        result=dict(pure_sid=pure,pure_quote=texts[pure])
        if k in predictions:
            pred=predictions[k]
            cols,_,_=stage5.inputs({k:features()[k]}, {},{k:pred})
            ranks=oof.predict(training,[cols[k]],[0,1,2])['rank'][0]
            top=fp.top_ids(k,ids,dict(zip(ids,ranks,strict=True)),1)[0]
            if k in published and (top!=published[k]['arms'][prior.RANK] or pure!=published[k]['arms'][prior.IR]):
                raise ValueError('native replay does not match published selections')
            result.update(status='available',origin='verified historical cache' if k in archived else 'fresh native call',
                          sid=top,quote=texts[top],verdict=pred['verified'].get(top),
                          intro_screen=next((v for v in pred['ranking'] if v['sid']==top),None),
                          pool=list(pred['verified']),verified=pred['verified'])
        else:
            result.update(status='unavailable',reason=dict(failures).get(k,'CREDENTIAL_REQUIRED'))
        write(LOCAL/'derived'/k/'A.json',result)
    print('native top-1 verified',len(predictions),'/',len(keys),'pure IR',len(keys))
    if failures:
        print('native provider failures:',sorted(set(r for _,r in failures)))

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('phase',choices=['formal','pilot'])
    args=ap.parse_args()
    compute(args.phase,os.getenv('OPENAI_API_KEY'))
