"""Source-only recovery before freezing. Preserve the original, failed comparison."""
import argparse
import re
from design import LOCAL,REPORT,manuscript,read,write
from client import call
from reader import evidence_pages,encode,match,source_checks
import protocol as p

def repair(key):
    root=LOCAL/'derived'/key
    path=root/'reference.json'
    if path.exists():
        current=read(path)
        if all(ok for _,ok in current['source_checks']):
            return
        pages=evidence_pages(key,current['evidence'])
        prompt=p.CHECK+'\n'+p.LABEL_RULES+'\nClaim: '+current['quote']+'''
A previous source transcription did not match one physical page. Independently check this claim. Use one or two SHORT contiguous body text strings from the supplied transcription, ideally plain ASCII prose or an exact caption. Inspect original page images. Supply the actual physical page and exact source text; use no editorial ellipses.'''
        answer=call(key,'reference-source-recovery',p.READER,prompt,p.FIX_SCHEMA,pages[:5])
        checks=source_checks(key,answer)
        if not all(ok for _,ok in checks):
            raise ValueError('unresolved source transcription '+key)
        write(root/'reference-before-source-recovery.json',current)
        current.update(label=answer['label'],interpretation=answer['interpretation'],reason=answer['reason'],
                       evidence=answer['evidence'],source_checks=checks,source_recovery=True,
                       initially_disagreed=current['initially_disagreed'] or current['label']!=answer['label'])
        write(path,current)
    else:
        first=read(LOCAL/'calls'/key/'ref-proposal.json')['output']
        # Select the exact matching material from the registered intro before any method sees a question.
        from difflib import SequenceMatcher
        intro=manuscript(key)[0]
        clean=re.sub(r'(?<=\w)-\s*\n(?=\w)','',intro)
        clean=' '.join(clean.split())
        spans=re.split(r'(?<=[.!?])\s+(?=[A-Z(])',clean)
        from design import normalized
        q=normalized(first['quote'])
        spans=[s for s in spans if match(s,intro)]
        choices=sorted(spans,key=lambda s:SequenceMatcher(None,q,normalized(s),autojunk=False).ratio(),reverse=True)[:6]
        if not choices:
            raise ValueError('missing original intro span '+key)
        schema=p.obj(index=p.I,label=p.enum(p.LABELS),interpretation=p.S,reason=p.S,evidence=p.EVID)
        v=call(key,'reference-intro-transcription',p.READER,p.SELECT+'\n'+p.LABEL_RULES+
            '\nSelect exactly one numbered literal span from these candidate original introduction sentences, giving its zero-based index. Prefer the same scientific claim as the prior candidate. Prior candidate: '+first['quote']+'\nCandidates: '+encode(choices),schema)
        if not 0<=v['index']<len(choices):
            raise ValueError('invalid original index')
        quote=choices[v['index']]
        w=call(key,'reference-transcription-blind-check',p.READER,p.CHECK+'\n'+p.LABEL_RULES+'\nClaim: '+quote,
             p.FIX_SCHEMA,evidence_pages(key,v['evidence'])[:4])
        if v['label']!=w['label']:
            w=call(key,'reference-transcription-resolve',p.READER,p.RESOLVE+'\n'+p.LABEL_RULES+'\nClaim: '+quote+
                   '\nAnonymous interpretations: '+encode([v,w]),p.RESOLVE_SCHEMA,evidence_pages(key,v['evidence']+w['evidence'])[:5])
        result=dict(quote=quote,label=w['label'],interpretation=w['interpretation'],reason=w['reason'],
                evidence=w['evidence'],source_checks=source_checks(key,w),initially_disagreed=v['label']!=w['label'],
                contested=w.get('contested',False),source_recovery=True,focus='original assigned focus; repaired verbatim transcription')
        write(path,result)
        repair(key)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('keys',nargs='+')
    args=parser.parse_args()
    if (REPORT/'freeze.json').exists():
        raise SystemExit('References have already been sealed.')
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(repair,args.keys))
