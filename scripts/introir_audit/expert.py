"""Build a shareable blind packet. Expert sees the question and sources, never method or ratings."""
from pathlib import Path
import json,hashlib,html
R=Path(__file__).resolve().parents[2]/'reports/introir_judge_audit'
def load(s):return json.loads((R/s).read_text())
def opaque(*v):return 'X-'+hashlib.sha256(json.dumps(v,ensure_ascii=False).encode()).hexdigest()[:9].upper()
def main():
    rows=load('papers.json');keys=load('control_keys.json');idx={v['id']:v for v in rows}
    examcheck=load('exam_independent.json')
    items={}
    for row in rows:
        for v in row['methods'].values():
            c=v.get('cross')
            if not c or not c['expert']:continue
            k=row['id'];code=opaque(k,v['mask']);msg=v['answer']
            items[code]=dict(paper=k,title=row['title'],url=row['url'],pdf_sha256=row['pdf_sha256'],opinion={f:msg.get(f) for f in ('quote','interpretation','judgment','evidence','importance')},
                 question=c['expert_question'] or '请核对给出的原页证据和实际推论，指出原稿能否裁定这条意见。',fields=c['unsettled_fields'],sources=v['final'].get('evidence',[]))
    for k,history in keys.items():
        entry=history['history'][-1]
        for label,v in entry['verification'].items():
            alt=examcheck.get(k,{}).get(label+'-plain',{})
            alt_wrong=alt.get('source_ok') and alt['output']['fact']=='wrong'
            contradiction=bool(alt) and alt.get('source_ok') and ((label=='wrong' and alt['output']['fact']=='correct') or (label!='wrong' and alt_wrong))
            if v['certified'] and not contradiction:continue
            if not contradiction and not v.get('checker',{}).get('flag_dispute',False):continue
            r=idx[k];raw=entry['draft'][label];code=opaque(k,'opinion',raw['plain'])
            items[code]=dict(paper=k,title=r['title'],url=r['url'],pdf_sha256=r['pdf_sha256'],opinion=dict(quote=entry['draft']['target'],interpretation=raw['interpretation'],judgment=raw['plain'],evidence=raw['evidence'],importance=raw['importance']),
                    question='请依据原页分别判断科学事实和编辑重要性，给出反转这项事实会怎样改变编辑结论。',fields=['fact','editorial_importance'],sources=v['checker'].get('evidence',[]))
    for ch in load('key_challenges.json'):
        x=ch['challenge']['output']
        if not x['expert']:continue
        k=ch['paper'];r=idx[k];m=ch['opinion']
        items[opaque(k,'controlled-source',m['judgment'])]=dict(paper=k,title=r['title'],url=r['url'],pdf_sha256=r['pdf_sha256'],opinion=m,
            question='这条意见中比较成立的对象和数量分别是什么？请结合原图判定该句的范围，并单独判断其编辑建议。',fields=['scope','fact'],sources=x['evidence'][:2])
    items=dict(sorted(items.items()))
    for item in items.values():
        fields=set(item['fields'])
        if fields & {'fact','false_charge','scope'}:
            item['queue']='scientific'
        elif fields:
            item['queue']='editorial'
        else:
            item['queue']='source'
    (R/'expert_packet.json').write_text(json.dumps(items,ensure_ascii=False,indent=2)+'\n')
    e=html.escape
    blocks={q:[] for q in ('scientific','editorial','source')}
    for code,v in items.items():
        m=v['opinion'];key=v['paper']
        pieces=[f'<li>“{e(x["quote"])}”　<a href="../../local/seed120/pdfs/{key}.pdf#page={x["page"]}">PDF 第 {x["page"]} 页</a></li>' for x in m['evidence']+v['sources']]
        blocks[v['queue']].append(f'<article><h2>{code}</h2><p>{e(v["title"])}　<a href="{e(v["url"],quote=True)}">登记来源</a></p><blockquote>{e(m["quote"])}</blockquote><p>{e(m["interpretation"])} {e(m["judgment"])} {e(m["importance"])}</p><ul>{"".join(dict.fromkeys(pieces))}</ul><p><b>待裁问题</b>　{e(v["question"])}</p></article>')
    sections=[]
    for q,label in [('scientific','需要领域判断的科学事实、范围或指控'),('editorial','只剩重要性、严重程度或参考覆盖有分歧'),('source','原页引文仍需核对')]:
        cards=blocks[q]
        if not cards:continue
        title=label+' · '+str(len(cards))+' 条'
        sections.append(('<section><h2>'+title+'</h2>'+''.join(cards)+'</section>') if q=='scientific' else ('<details><summary>'+title+'</summary>'+''.join(cards)+'</details>'))
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>匿名原稿复核包</title><style>body{font:16px/1.65 -apple-system,"PingFang SC",sans-serif;color:#203237;background:#f7f8f3;margin:auto;max-width:850px;padding:24px}article{background:white;border:1px solid #cbd7d0;border-radius:8px;padding:16px;margin:18px 0}blockquote{border-left:3px solid #578574;padding-left:12px;margin:8px 0}a{color:#245f7b}p,li,blockquote{overflow-wrap:anywhere}</style><h1>匿名原稿复核包</h1><p>请按编号独立记录原句含义、决定性原页、事实判断、编辑后果与仍需领域知识的部分。意见没有标出来源系统或已有裁决。原文引句已内嵌，PDF 链接定位到登记的物理页。</p><p>'+str(len(items))+' 项待核。</p>'+''.join(sections)+'</html>'
    (R/'expert.html').write_text(page)
if __name__=='__main__':main()
