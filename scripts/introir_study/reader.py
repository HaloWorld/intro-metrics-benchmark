"""Select references, make two equal-budget reads, and resolve manuscript evidence."""
import json
import re
from difflib import SequenceMatcher
from design import LOCAL, REPORT, dev, hashed, manuscript, normalized, raw_ir_query, read, summary_ir
from client import call
import protocol as p

def encode(v):
    return json.dumps(v,ensure_ascii=False,separators=(',',':'))

def evidence_pages(key,ev):
    return list(dict.fromkeys(x['page'] for x in ev if 1<=x['page']<=len(manuscript(key)[1])))

def match(quote,source):
    a,b=normalized(quote),normalized(source)
    return len(a)>=8 and a in b

def source_checks(key,answer,check_intro=False):
    intro,pages=manuscript(key)
    results=[]
    if check_intro:
        results.append(('introduction',match(answer['quote'],intro)))
    for v in answer['evidence']:
        n=v['page']
        results.append((n,1<=n<=len(pages) and match(v['quote'],pages[n-1])))
    if not answer['evidence']:
        results.append(('no evidence',False))
    return results

def ref_select(key):
    focus=p.FOCUS[int(hashed(['focus',key])[:8],16)%len(p.FOCUS)]
    proposal=call(key,'ref-proposal',p.READER,p.SELECT+'\n'+p.LABEL_RULES+'\nAssigned focus: '+focus,p.REF_SCHEMA)
    if not match(proposal['quote'],manuscript(key)[0]):
        proposal=call(key,'ref-exact-quote',p.READER,p.SELECT+'\n'+p.LABEL_RULES+
            '\nThe transcription of this candidate sentence did not match the registered introduction. Select the exact corresponding original sentence, or another verifiable one if necessary. Candidate: '+proposal['quote'],p.REF_SCHEMA)
        if not match(proposal['quote'],manuscript(key)[0]):
            raise ValueError('reference intro needs source transcription: '+key)
    ref=call(key,'ref-blind-check',p.READER,p.CHECK+'\n'+p.LABEL_RULES+'\nClaim: '+proposal['quote'],
             p.FIX_SCHEMA,evidence_pages(key,proposal['evidence'])[:4])
    contested=ref['label']!=proposal['label']
    flags=source_checks(key,ref)
    answer=ref
    if contested or not all(ok for _,ok in flags):
        variants=[proposal,ref]
        variants.sort(key=hashed)
        answer=call(key,'ref-resolve',p.READER,p.RESOLVE+'\n'+p.LABEL_RULES+
                    '\nClaim: '+proposal['quote']+'\nAnonymous interpretations: '+encode(variants),
                    p.RESOLVE_SCHEMA,evidence_pages(key,proposal['evidence']+ref['evidence'])[:6])
    return dict(quote=proposal['quote'],label=answer['label'],interpretation=answer['interpretation'],
                reason=answer['reason'],evidence=answer['evidence'],source_checks=source_checks(key,answer),
                initially_disagreed=contested,contested=answer.get('contested',False),focus=focus)

def search_pages(key,words):
    pages=manuscript(key)[1]
    result=[]
    for phrase in words[:4]:
        if len(phrase.strip())<2:
            continue
        pattern=r'\s+'.join(re.escape(w) for w in phrase.strip().split())
        found=[]
        for n,text in enumerate(pages,1):
            m=re.search(pattern,text,re.I)
            if m:
                found.append([n,text[max(0,m.start()-120):m.end()+160]])
        result.append([phrase,found[:12]])
    return result

def review(key,arm,task,claim=None):
    assert arm in ('B','C') and task in ('free','fixed') and bool(claim)==(task=='fixed')
    question=p.FREE if task=='free' else p.FIXED+'\n'+p.LABEL_RULES+'\nClaim: '+claim
    ir='\nOptional original IntroIR and existing derived features:\n'+encode(summary_ir(key)) if arm=='C' else ''
    name=arm+'-'+task
    plan=call(key,name+'-read',p.MODEL,question+'\n'+p.PLAN+ir,p.PLAN_SCHEMA)
    cap=len(manuscript(key)[1])
    pages=list(dict.fromkeys(n for n in plan['pages'] if 1<=n<=cap))[:4]
    search=search_pages(key,plan['search'])
    sids=plan['sentence_ids'][:3] if arm=='C' else []
    extra='\nRequested IR records:\n'+encode(raw_ir_query(key,sids)) if sids else ''
    task=question+'\n'+p.FINAL+'\nWorking notes:\n'+plan['notes']+'\nSearch hits: '+encode(search)+ir+extra
    result=call(key,name+'-decision',p.MODEL,task,p.FREE_SCHEMA if name.endswith('free') else p.FIX_SCHEMA,pages)
    return result

def sentence_id(key,quote):
    # Only for joining outputs to native A after review, never for creating B's manuscript.
    from design import ir_path
    target=normalized(quote)
    if not target:
        return None
    texts=[(s['sid'],normalized(s['text'])) for s in read(ir_path(key))['layer1_structure']['sentences']]
    matches=[sid for sid,s in texts if target==s]
    if len(matches)==1:
        return matches[0]
    ranked=sorted(((SequenceMatcher(None,target,s,autojunk=False).ratio(),sid) for sid,s in texts),reverse=True)
    if ranked and ranked[0][0]>=.93 and (len(ranked)==1 or ranked[1][0]<ranked[0][0]-.03):
        return ranked[0][1]
    return None
