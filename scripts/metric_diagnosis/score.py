"""Paper-paired counts. Uncertainties and counterbalanced disagreement stay in the denominator."""
from layout import *
from scripts.metric_diagnosis import run as ex
import numpy as np
from scipy.stats import beta, binomtest
from functools import lru_cache

METRICS=['legacy','decisive','pair']
TIES={'equal_useful','both_no_value','tie'}
CATS=['correct','reversed','tie','undetermined']
def preserve_result(name, data):
    path=ROOT/name
    if path.exists():
        if read(path)!=data:
            raise ValueError(f'Frozen result differs from recovered cache: {name}')
    else:
        write(path,data)
def mirrored(ballots):
    sides=[]
    for b in ballots:
        raw=b['output']['choice']
        sides.append(b['order'][['left','right'].index(raw)] if raw in ('left','right') else raw)
    if not all(b['source_ok'] for b in ballots):value,why='undetermined','source'
    elif 'insufficient' in sides:value,why='undetermined','insufficient'
    elif all(t in TIES for t in sides):value,why='tie',sides[0] if sides[0]==sides[1] else 'tie_subtype_differs'
    elif sides[0]==sides[1]:value,why=sides[0],'agreed_direction'
    else:value,why='undetermined','order_or_session_disagreement'
    return dict(value=value,cause=why,individual=sides)
def paired_scores(x,y,names):
    if x is None or y is None:return 'undetermined'
    if x==y:return 'tie'
    return names[0] if x else names[1]
def frozen_ratings(k,n):
    v=ex.load(k,'legacy-'+n)
    mid=ex.opaque(k,n,'decisive')
    initial=prior.get(k,'grade-'+mid);ck=prior.paper_out(k,'cross-'+mid)
    check=read(ck) if ck.exists() else None
    alt=(check['resolution'] or (initial if initial['fact']['source_ok'] else check['second'])) if check else initial
    return dict(legacy=v,decisive=dict(initial=initial,cross=check,final=audited.fields(alt,check)))
def outcomes(k,kind,ratings,ballots,key):
    names=ex.KINDS[kind]
    old=lambda x:x['legacy']['output']['groups'][0]['quality']=='effective' if x['legacy']['source_ok'] else None
    crit=lambda x:x['decisive']['final']['hit']
    fields={}
    for title,rule in [('legacy',old),('decisive',crit)]:
        x,y=[rule(ratings[k][n]) for n in names]
        fields[title]=dict(value=paired_scores(x,y,names),states=[x,y],any_state_change=x!=y)
    fields['pair']=mirrored(ballots[k][kind])
    for m,v in fields.items():
        outcome=v['value']
        if not key['certified'] or outcome=='undetermined':c='undetermined'
        elif outcome=='tie':c='tie'
        elif kind in ('style','repeat'):c='artificial'
        else:c='correct' if outcome==key['expected'] else 'reversed'
        v['result']=c
    return fields
def cluster_ci(by):
    keys=sorted(by)
    a=np.array([float(np.mean(by[k])) for k in keys]);rng=np.random.default_rng(SEED)
    return np.quantile(a[rng.integers(0,len(a),size=(19999,len(a)))].mean(axis=1),[.025,.975]).tolist()
def zero_upper(n):return float(beta.ppf(.975,1,n)) if n else None
def frequency(count,n):
    return {'count':count,'n':n,'ci':audited.ci_wilson(count,n)}
def validation_stats(rows):
    stats={};gates={}
    for m in METRICS:
        stat={}
        for t in [*TARGETS,'weakened','noise']:
            types=['fact','importance'] if t=='weakened' else ['style','repeat'] if t=='noise' else [t]
            sub=[r for r in rows if r['kind'] in types];nn=len(sub)
            counter=Counter(r['metrics'][m]['result'] for r in sub)
            values={k:[r['metrics'][m]['result']=='correct' for r in sub if r['paper']==k] for k in sorted({r['paper'] for r in sub})}
            noisy=t in ('style','repeat','noise')
            indicator='artificial' if noisy else 'correct'
            for k in values:values[k]=[r['metrics'][m]['result']==indicator for r in sub if r['paper']==k]
            raw=Counter(r['metrics'][m]['value'] for r in sub)
            stat[t]=dict(n=nn,certified=sum(r['certified'] for r in sub),counts=dict(counter),
                raw_directional=sum(n for c,n in raw.items() if c not in ('tie','undetermined')),raw_tie=raw['tie'],raw_unknown=raw['undetermined'],
                changes_including_pending=sum(r['metrics'][m].get('any_state_change',False) for r in sub) if m!='pair' else None,
                order_or_session_disagreement=sum(r['metrics'][m].get('cause')=='order_or_session_disagreement' for r in sub) if m=='pair' else None,
                direction_ci=audited.ci_wilson(counter[indicator],nn) if len(types)==1 else cluster_ci(values),
                zero_paper_upper=zero_upper(len(values)) if counter[indicator]==0 else None)
        def cnt(t,c):return stat[t]['counts'].get(c,0)
        test=dict(reference_minimum=all(stat[t]['certified']>=5 for t in ('fact','importance')),
                  each_damage=all(2*cnt(t,'correct')>=stat[t]['n'] for t in ('fact','importance')),
                  damage=3*cnt('weakened','correct')>=2*stat['weakened']['n'],reversals=cnt('weakened','reversed')<=1,
                  equal=3*cnt('noise','tie')>=2*stat['noise']['n'],false_direction=4*cnt('noise','artificial')<=stat['noise']['n'])
        gates[m]=dict(eligible=all(test.values()),tests=test);stats[m]=stat
    diffs={}
    for left,right in [('legacy','decisive'),('legacy','pair'),('decisive','pair')]:
        cmp={}
        for types,key,positive in [(['fact','importance'],'weakened','correct'),(['style','repeat'],'noise','artificial')]:
            entries={}
            for r in rows:
                if r['kind'] in types:entries.setdefault(r['paper'],[]).append(int(r['metrics'][right]['result']==positive)-int(r['metrics'][left]['result']==positive))
            cmp[key]=dict(delta=float(np.mean([np.mean(v) for v in entries.values()])),ci=cluster_ci(entries),papers=len(entries))
        diffs[right+' minus '+left]=cmp
    return dict(metrics=stats,gate=gates,differences=diffs)
def validation(bundle=True):
    cfg=fixed();keys=read(ROOT/'reference_keys.json')
    if bundle:
        ex.locked()
        ratings={k:{n:frozen_ratings(k,n) for n in ex.PRES} for k in cfg['holdout']}
        ballots={k:{t:[ex.load(k,'control-'+t+'-'+str(j)) for j in (0,1)] for t in TARGETS} for k in cfg['holdout']}
        preserve_result('validation_ratings.json',ratings)
        preserve_result('validation_ballots.json',ballots)
    else:ratings=read(ROOT/'validation_ratings.json');ballots=read(ROOT/'validation_ballots.json')
    rows=[dict(paper=k,kind=t,certified=keys[k][t]['certified'],metrics=outcomes(k,t,ratings,ballots,keys[k][t])) for k in cfg['holdout'] for t in TARGETS]
    return dict(rows=rows,**validation_stats(rows))
def count_system(rows):
    result={}
    for m in METRICS:
        categories=Counter(r['metrics'][m]['value'] for r in rows);n=len(rows)
        net={r['id']:[int(r['metrics'][m]['value']=='C')-int(r['metrics'][m]['value']=='B')] for r in rows}
        wins=categories['C']-categories['B'];pending=categories['undetermined']
        focus=categories['C']+categories['B']
        result[m]=dict(n=n,counts={x:categories[x] for x in ['B','C','tie','undetermined']},
            subtypes=dict(Counter(r['metrics'][m].get('cause','') for r in rows)),net=wins/n,ci=cluster_ci(net),
            unresolved_range=[(wins-pending)/n,(wins+pending)/n],exact_direction_p=binomtest(categories['C'],focus).pvalue if focus else 1.,
            discordance_upper=zero_upper(n) if focus==0 and not pending else None)
    return result
def natural(bundle=True):
    cfg=fixed();hist=read(ROOT/'prior_recount.json')['papers'];raw=read_rows(OLD/'papers.json');old=read_rows(AUD/'papers.json')
    if bundle:
        votes={k:[ex.load(k,'natural-'+str(j)) for j in (0,1)] for k in cfg['primary']}
        deep={k:ex.load(k,'reading') for k in cfg['diagnostic_different']+cfg['diagnostic_same']+['B03-2024']}
        preserve_result('retrospective_ballots.json',votes)
        preserve_result('deep_readings.json',deep)
    else:votes=read(ROOT/'retrospective_ballots.json');deep=read(ROOT/'deep_readings.json')
    allrows=[]
    for k in cfg['primary']:
        metrics={'pair':mirrored(votes[k])}
        for m,t in [('legacy','useful'),('decisive','decisive')]:
            states=[hist[k][a][t] for a in 'BC'];metrics[m]=dict(value=paired_scores(*states,list('BC')),states=states)
        methods={a:dict(answer=raw[k]['free'][a]['answer'],legacy=raw[k]['free'][a]['judge_reason'],decisive=old[k]['methods'][a]['final']) for a in 'BC'}
        allrows.append(dict(id=k,title=raw[k]['title'],area=raw[k]['area'],pdf_sha256=raw[k]['pdf_sha256'],url=raw[k]['url'],metrics=metrics,methods=methods,
            diagnostic='different' if k in cfg['diagnostic_different'] else 'same' if k in cfg['diagnostic_same'] else None,
            heldout_control=k in cfg['holdout'],source_reading=deep.get(k),partial_uncertainty_example=k=='B03-2024'))
    return dict(rows=allrows,summary=count_system(allrows),nonvalidation_sensitivity=count_system([r for r in allrows if not r['heldout_control']]))
def main():
    phase=sys.argv[1];verify()
    if phase=='validation':
        f=ROOT/'validation.json';v=validation()
        if f.exists():assert read(f)==v
        else:write(f,v)
        fingerprints={name:sig(ROOT/name) for name in ('validation.json','validation_ratings.json','validation_ballots.json','reference_keys.json','execution_notes.json')}
        lock=ROOT/'validation_result_lock.json'
        if lock.exists():assert read(lock)['sha256']==fingerprints
        else:write(lock,dict(utc=now(),sha256=fingerprints))
        print({m:{k:v['metrics'][m][k]['counts'] for k in ['weakened','noise']} for m in METRICS},v['gate'])
    elif phase=='natural':
        v=natural();preserve_result('systems.json',v)
        ledger=[read(f) for f in sorted((LOCAL/'attempts').glob('*/*.json'))]
        rate_failed=[r for r in ledger if r['status']=='failed' and '429' in r.get('diagnostic','')]
        events=LOCAL/'pacing/rate_events.jsonl'
        statuses=Counter(r['status'] for r in ledger)
        write(ROOT/'transport.json',dict(concurrent_slots=4,minimum_start_interval_seconds=3,
              original_wall_timeout_seconds=420,recovery_wall_timeout_seconds=1800,
              failures_with_429=len(rate_failed),attempt_states=dict(statuses),
              rate_events=[json.loads(line) for line in events.read_text().splitlines()] if events.exists() else [],
              retry_policy='Native client honors Retry-After. New starts share the requested cooldown. No account change. Each result must contain a completed structured response.'))
        for entry in ledger:
            if 'diagnostic' in entry:entry.pop('diagnostic')
        write(ROOT/'calls.json',sorted(ledger,key=lambda r:(r['started_utc'],r['paper'],r['call'])))
        print(v['summary'])
    elif phase=='replay':
        assert history()==read(ROOT/'prior_recount.json')
        ex.locked()
        assert all(sig(ROOT/n)==h for n,h in read(ROOT/'validation_result_lock.json')['sha256'].items())
        assert validation(False)==read(ROOT/'validation.json')
        assert natural(False)==read(ROOT/'systems.json')
        done=[x for x in read(ROOT/'calls.json') if x['status']=='completed']
        assert len({v['thread'] for v in done})==len(done)
        assert all(x['effort']=='high' and not set(x['client_item_types'])-{'agent_message','plan_update','reasoning'} for x in done)
        print('Verified original raw ratings, frozen references, both ballot orders, all validation and retrospective counts.')
    else:raise ValueError(phase)
if __name__=='__main__':main()
