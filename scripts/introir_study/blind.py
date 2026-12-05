"""Prepare coded, shuffled records, then adjudicate against the original manuscript."""
import random
import re
from design import LOCAL, REPORT, hashed, manuscript, normalized, read, write
from client import call
import protocol as p
from native import locations
from reader import encode, evidence_pages, match, source_checks

NATIVE_TEXT={'supported_by_body':'The manuscript supports this statement.','background_or_non_claim':'This is background or a non-claim.',
    'needs_qualification':'The statement needs qualification.','unsupported_or_overclaimed':'The statement is unsupported or overclaimed.'}
def native_message(a):
    v=a.get('verdict')
    if not v:
        return None
    item=v.get('body_evidence_ref')
    evidence=[]
    if item:
        pages=[int(n) for n in re.findall(r'\d+',item['page_or_lines'])]
        evidence=[dict(page=pages[0],end_page=pages[-1],quote=item['excerpt'],section=item['section'])] if pages else []
    return dict(quote=a['quote'],interpretation='',judgment=NATIVE_TEXT[v['verdict']]+' '+v['actionable_fix'],
                evidence=evidence,importance='')

def prepare(key,pilot=False):
    root=LOCAL/'derived'/key
    a=read(root/'A.json') if (root/'A.json').exists() else {}
    if pilot and not a:
        _,texts,pure=locations(key)
        a=dict(status='unavailable',pure_quote=texts[pure],pure_sid=pure)
    native=native_message(a)
    msgs={}
    targets={'IR':a['pure_quote']}
    if a.get('status')=='available':
        targets['A']=a['quote']
        if native:
            msgs['A']=native
    for arm in ('B','C'):
        path=root/(arm+'-free.json')
        if not path.exists():
            continue
        raw=read(path)
        if not raw['abstain']:
            targets[arm]=raw['quote']
            msgs[arm]={k:v for k,v in raw.items() if k!='abstain'}
    unique={}
    for quote in targets.values():
        unique.setdefault(normalized(quote),quote)
    rng=random.Random(hashed(['mask-v1',key]))
    quotes=list(unique.values())
    rng.shuffle(quotes)
    locs={f'T{i+1}':q for i,q in enumerate(quotes)}
    code={normalized(q):t for t,q in locs.items()}
    # Remove explicit method self-identification in explanatory fields only. Original quotes and
    # evidence stay verbatim. Unedited answers remain in the per-paper result artifact.
    for m in msgs.values():
        for field in ('interpretation','judgment','importance'):
            m[field]=re.sub(r'(?i)\b(?:IntroIR|IR_clean|Hybrid_clean_rank)\b','[辅助材料]',m[field])
    grouped={}
    for arm,msg in msgs.items():
        grouped.setdefault(hashed(msg),[]).append(arm)
    groups=list(grouped.values())
    rng.shuffle(groups)
    blind,keymap={},{}
    for i,arms in enumerate(groups,1):
        msg=msgs[arms[0]]
        m=f'M{i}'
        blind[m]=dict(target=code[normalized(msg['quote'])],interpretation=msg['interpretation'],judgment=msg['judgment'],
                        evidence=msg['evidence'],importance=msg['importance'])
        for arm in arms:
            keymap[arm]=m
    mapout=dict(targets={arm:code[normalized(q)] for arm,q in targets.items()},messages=keymap)
    return dict(targets=locs,messages=blind),mapout

def judge(key,pilot=False):
    packet,mapping=prepare(key,pilot)
    if not packet['messages']:
        # A paper can still have a pure IR location with no issued opinions.
        from protocol import obj,arr,enum,S,BOOL
        schema=obj(targets=arr(obj(id=enum(packet['targets']),worth=BOOL,reason=S)),groups=arr(S))
    else:
        schema=p.audit_schema(packet['targets'],packet['messages'])
    ev=[item for m in packet['messages'].values() for item in m['evidence']]
    pages=evidence_pages(key,ev)
    for item in ev:
        if 'end_page' in item and 1<=item['end_page']<=len(manuscript(key)[1]) and item['end_page'] not in pages:
            pages.append(item['end_page'])
    prompt=p.BLIND+'\nAnonymized material:\n'+encode(packet)
    def validate_answer(v):
        if sorted(x['id'] for x in v['targets'])!=sorted(packet['targets']):
            return False
        mids=[mid for group in v['groups'] for mid in group['ids']]
        return sorted(mids)==sorted(packet['messages']) and all(group['ids'] for group in v['groups'])
    answer=call(key,'masked-audit',p.READER,prompt,schema,pages[:8])
    valid=validate_answer(answer)
    badsource=[group for group in answer['groups'] if not all(ok for _,ok in source_checks(key,group))]
    if not valid or badsource:
        prompt+='\nCheck that every supplied ID occurs exactly once. Every group needs a short contiguous quotation from the supplied body transcript on its physical page. Recheck any ambiguous transcription against the original. The earlier pass failed the mechanical manifest or passage-location check.'
        additional=[x['page'] for g in badsource for x in g['evidence'] if 1<=x['page']<=len(manuscript(key)[1])]
        answer=call(key,'masked-audit-source-check',p.READER,prompt,schema,list(dict.fromkeys(additional+pages))[:8])
        if not validate_answer(answer):
            raise ValueError('masked audit missing or duplicate ID: '+key)
    return dict(packet=packet,key=mapping,judgment=answer,
                source_checks=[source_checks(key,g) for g in answer['groups']])

def judge_fixed(key):
    root=LOCAL/'derived'/key
    ref=read(root/'reference.json')
    orders=['B','C']
    random.Random(hashed(['fixed-mask-v1',key])).shuffle(orders)
    answers={}
    mapping={}
    for arm in orders:
        path=root/(arm+'-fixed.json')
        if path.exists():
            v=read(path)
            existing=next((k for k,w in answers.items() if v==w),None)
            mid=existing or f'R{len(answers)+1}'
            answers[mid]=v
            mapping[arm]=mid
    if not answers:
        return dict(key={},groups=[])
    evidence=[e for v in answers.values() for e in v['evidence']]
    pages=evidence_pages(key,evidence+ref['evidence'])
    prompt=p.FIXED_AUDIT+'\nClaim: '+ref['quote']+'\nAnonymous responses: '+encode(answers)
    schema=p.fixed_audit_schema(answers)
    result=call(key,'masked-fixed-evidence',p.READER,prompt,schema,pages[:8])
    def checked(v):
        return (sorted(i for g in v['groups'] for i in g['ids'])==sorted(answers) and
                all(g['ids'] and all(ok for _,ok in source_checks(key,g)) for g in v['groups']))
    if not checked(result):
        extra=[e['page'] for g in result['groups'] for e in g['evidence'] if 1<=e['page']<=len(manuscript(key)[1])]
        result=call(key,'masked-fixed-source-check',p.READER,prompt+
            '\nVerify every ID exactly once. Your own source passages must match the physical PDF page text.',
            schema,list(dict.fromkeys(extra+pages))[:8])
    if sorted(i for g in result['groups'] for i in g['ids'])!=sorted(answers):
        raise ValueError('missing fixed evidence audit IDs')
    return dict(key=mapping,groups=result['groups'],source_checks=[source_checks(key,g) for g in result['groups']])

def judge_locations(key,pilot=False):
    from design import dev
    packet,_=prepare(key,pilot)
    targets=packet['targets']
    schema=p.obj(targets=p.arr(p.obj(id=p.enum(targets),worth=p.BOOL,reason=p.S,evidence=p.EVID)))
    prompt="""Independently inspect these introduction sentences and the manuscript. Each ID is simply a location, with no submitted verdict, scores or method visible. For each, could an author or editor receive a scientifically substantial accurate observation specifically about this sentence in context (scope overreach, omitted material condition or supported contribution seriously understated)? Mere checkability, style, novelty adjectives and generic caveats do not suffice. Specify the concrete opportunity, or why none is supported. Use a short exact BODY quotation with its physical PDF page for each finding. Return each supplied ID exactly once.\nTargets: """+encode(targets)
    images=dev()[key]['intro_pages'][:4]
    v=call(key,'masked-locations-only',p.READER,prompt,schema,images)
    def valid(row):
        return sorted(x['id'] for x in row['targets'])==sorted(targets) and all(
            all(ok for _,ok in source_checks(key,t)) for t in row['targets'])
    if not valid(v):
        ev=[e for t in v['targets'] for e in t['evidence']]
        v=call(key,'masked-locations-source-check',p.READER,prompt+
            '\nCheck the physical pages carefully; use exact short body passages and cover every ID once.',
            schema,evidence_pages(key,ev)[:8])
    if sorted(t['id'] for t in v['targets'])!=sorted(targets):
        raise ValueError('target-only audit does not cover registered targets')
    return {t['id']:dict(**t,source_checks=source_checks(key,t)) for t in v['targets']}
