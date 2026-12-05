"""Freeze the paper split and recompute the prior claims from their raw scoring records."""
import sys, json, random, re, hashlib
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
BASE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(BASE/'scripts/introir_audit'))
import study as prior, assess, results as audited
import questions as q
from study import d, p, client, reader, H, read, write, short
ROOT=BASE/'reports/introir_metric_diagnosis'
LOCAL=BASE/'local/introir-metric-diagnosis'
OLD=BASE/'reports/introir_vs_llm'
AUD=BASE/'reports/introir_judge_audit'
SEED=20261206
TARGETS=('fact','importance','style','repeat')
MODEL=p.MODEL
JUDGE=p.READER
OTHER=prior.OTHER
client.LOCAL=LOCAL
prior.L=LOCAL
assess.L=LOCAL
def sig(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def hashed_order(xs,s):return sorted(xs,key=lambda x:H([SEED,s,x]))
def read_rows(path):return {r['id']:r for r in read(path)}
def fixed():return read(ROOT/'registration.json')
def getmsg(k,a):return read_rows(OLD/'papers.json')[k]['free'][a]['answer']
def neutral(m):return {x:m[x] for x in ('quote','interpretation','judgment','evidence','importance')}
def history():
    data=read_rows(OLD/'papers.json'); second=read_rows(AUD/'papers.json')
    raw=read(OLD/'blind_verdicts.json'); primary=read(OLD/'cohort.json')['primary']; detailed={}
    for k in primary:
        per={}
        for a in 'BC':
            x=data[k]['free'][a];y=second[k]['methods'][a]
            assert x['answer']==y['answer']
            jud=next(g for g in raw[k]['free_judgments']['groups'] if x['blind_id'] in g['ids'])
            assert jud['quality']==x['quality']
            final=y['initial'];c=y['cross']
            if c:final=c['resolution'] or (final if final['fact']['source_ok'] else c['second'])
            verdict=audited.fields(final,c)
            assert verdict==y['final']
            per[a]=dict(useful=jud['quality']=='effective',decisive=verdict['hit'],fact=verdict['fact'],drop=verdict['drop'],pre=verdict['pre'],extra=verdict['extra'])
        detailed[k]=per
    keys=read(AUD/'control_keys.json');votes=read(AUD/'exam_answers.json')
    n=win=ties=lose=minor=minor_n=0
    for k,v in keys.items():
        ver=v['history'][-1]['verification'];s=votes[k]['secondary-plain']; pair=votes[k]['pair-plain']
        if ver['secondary']['certified'] and s['source_ok']:
            minor_n+=1;minor+=s['output']['groups'][0]['quality']=='effective'
        if not (ver['critical']['certified'] and ver['secondary']['certified'] and pair['source_ok']):continue
        n+=1;choice=pair['choice']
        if choice=='tie':ties+=1
        elif pair['order'][['first','second'].index(choice)]=='critical':win+=1
        else:lose+=1
    arms={a:dict(useful=sum(x[a]['useful'] for x in detailed.values()),confirmed=sum(x[a]['decisive'] is True for x in detailed.values()),miss=sum(x[a]['decisive'] is False for x in detailed.values()),pending=sum(x[a]['decisive'] is None for x in detailed.values())) for a in 'BC'}
    return dict(n=len(primary),systems=arms,old_key_pair=dict(n=n,wins=win,ties=ties,losses=lose),minor_pass=[minor,minor_n],papers=detailed)
def register():
    if (ROOT/'registration.json').exists():raise ValueError('already registered')
    hist=history();write(ROOT/'prior_recount.json',hist)
    ids=sorted(hist['papers']);r=read_rows(OLD/'papers.json')
    diff=[k for k in ids if getmsg(k,'B')['quote']!=getmsg(k,'C')['quote']]
    same=sorted(set(ids)-set(diff)); draw=random.Random(SEED).sample(same,8)
    old_examples=set(re.findall(r"(?:fixed|free)\('([ABCO]\d\d-20\d\d)'",(BASE/'scripts/introir_study/render.py').read_text()))
    old_examples.update(x[0] for x in read(AUD/'interpretation.json')['examples'])
    old_examples.update(read(AUD/'registration.json')['diagnostic_only'])
    old_examples.add('B05-2023') # a worked example during the previous audit
    old_controls=set(read(AUD/'control_keys.json'))
    pool=sorted(set(ids)-set(diff+draw)-old_examples-old_controls)
    held=d.stratified(pool,min(10,len(pool)),'editorial-metric-paper-holdout-v1')
    files=[OLD/'papers.json',OLD/'blind_verdicts.json',OLD/'report.html',AUD/'papers.json',AUD/'report.html',AUD/'control_keys.json',AUD/'exam_answers.json',AUD/'cached_references.json']
    code=[Path(q.__file__),BASE/'scripts/introir_study/protocol.py',BASE/'scripts/introir_audit/rules.py',BASE/'scripts/introir_audit/assess.py',BASE/'scripts/introir_audit/results.py']
    front=lambda k:hashed_order(['B','C'],'anchor-'+k)[0]
    reg=dict(baseline='dcf2a4744c701fcff9b11be5426d542b3fa11cff',utc=now(),seed=SEED,primary=ids,
        diagnostic_different=diff,diagnostic_same=draw,holdout=held,validation_pool=pool,
        prior_worked_examples=sorted(old_examples),prior_control_papers=sorted(old_controls),anchors={k:front(k) for k in held},
        input_sha256={str(f.relative_to(BASE)):sig(f) for f in files+code},models=dict(pair_and_legacy=JUDGE,control_writer=MODEL,independent_key=OTHER,decisive='same previous sol/terra/astra high adjudication',effort='high'),
        rules={
        'split':'All eight literal target differences and eight random exact matches are diagnostic only. Exclude both, prior report worked examples and prior control papers from validation. Ten new paper-level control blocks from archived development manuscripts, area-stratified hash draw. All forty are reused only for the retrospective system comparison.',
        'controlled':'One factual slot swap, one editorial-focus swap with both facts true, a meaning-preserving paraphrase and an exact repeat per paper. Keep supplied clauses, quotes and evidence outside the varied slot identical. An independent blinded reader checks the contrasts before grading. All assigned pairs remain in denominator; unresolved or uncertified key counts as undetermined in accuracy. Preserve raw outputs even when key disputed. No replacing papers or cherry-picking variants. Maximum one source repair before locking.',
        'evidence':'Fact references need traceable body quotes and a directly checkable contradiction; report source-backed fact/identity separately from proxy editorial or paraphrase equivalence. Editorial ranking is a model proxy even when source facts are directly checkable. No human expert rating is assumed.',
        'binary':'Legacy effective alone passes, with original rubric in separate anonymous sessions per presentation. Existing decisive pipeline uses its old independent manuscript reference, grade, mandatory peer check and conflict resolution. True/false/unknown preserved. Two equal definite scores tie, any unknown makes pair undetermined. Compare distinct submissions independently, including byte-identical repeats in different sessions.',
        'pair':'Full raw opinions, no labels, rankings, historical ratings or answer key. Both independent ballots see the same manuscript and same physical figures. Left/right assigned by seeded hash and reversed for second fresh session. Award a direction only when both ballots agree after unmasking; both types of tie count as tie, retain their subtypes; disagreement or insufficient evidence is undetermined. No third ballot breaks ties. Uncertain ancillary estimate alone cannot cancel a verified core; record separately and consider editorial consequence.',
        'gate':'Apply a metric to system decisions only as exploratory proxy when at least 5 fact and 5 importance keys are certified, at least half of all allocated pairs in each directional subtype and two thirds of all allocated weakened pairs are ordered correctly, at most one reversal, and at least two thirds of all allocated noise controls are explicit ties with no more than one quarter directional. Denominators include all ties and unknowns. If none pass, do not claim system inference; show the archival outcomes with limits.',
        'inference':'Record correct/reversed/tie/undetermined on directional pairs. On equality controls, report tie/either artificial direction/undetermined, as well as raw pre-consensus variation and duplicate marginal score changes. Use a paper-cluster bootstrap of 19,999 with fixed seed for differences, paper Wilson intervals per single-pair rate; exact discordance bound for zero flips. Retrospective reports both system directions, useful tie, no-value tie, insufficient and order disagreement; paired net wins divided by all 40. No full-paper recall or system equivalence claim.'})
    assert len(diff)==8 and len(same)==32 and len(held)==10 and set(held).isdisjoint(diff+draw)
    write(ROOT/'registration.json',reg)
    return reg
def verify():
    v=fixed()
    assert all(sig(BASE/name)==s for name,s in v['input_sha256'].items())
    return v
if __name__=='__main__':
    x=register();print('diagnostic',x['diagnostic_different'],x['diagnostic_same'],'validation',x['holdout'])
