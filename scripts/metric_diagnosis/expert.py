"""Create an answer-free offline expert packet, optionally with every frozen manuscript."""
import argparse, hashlib, json, random, zipfile
from pathlib import Path
from html import escape
R=Path(__file__).resolve().parents[2]
O=R/'reports/introir_metric_diagnosis'
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pack():
    config=read(O/'registration.json')
    rows={v['id']:v for v in read(R/'reports/introir_vs_llm/papers.json')}
    ctr=read(O/'controlled.json');groups={'fact':['ft','ff'],'importance':['major','minor'],'style':['major','style'],'repeat':['major','copy']}
    rng=random.Random(config['seed']+941);pairs=[]
    for k in config['primary']:
        pairs.append((k,'natural',['B','C'],{a:rows[k]['free'][a]['answer'] for a in 'BC'}))
    for k in config['holdout']:
        for g,names in groups.items():pairs.append((k,g,names,ctr[k]['messages']))
    rng.shuffle(pairs);export=[];mapping={}
    for k,g,names,opinions in pairs:
        order=list(names);rng.shuffle(order);ticket='E'+str(rng.getrandbits(45)).zfill(14)
        def opinion(side):
            return {field:opinions[side][field] for field in ('quote','interpretation','judgment','evidence','importance')}
        export.append(dict(code=ticket,paper=k,title=rows[k]['title'],url=rows[k]['url'],pdf_sha256=rows[k]['pdf_sha256'],
                           left=opinion(order[0]),right=opinion(order[1])))
        mapping[ticket]=dict(paper=k,comparison=g,order=order)
    return export,mapping
def html(items,pdfroot):
    esc=lambda v:escape(str(v),quote=True)
    def card(x,k):
        ev=''.join(f'<li>“{esc(e["quote"])}”　<a href="{pdfroot}/{k}.pdf#page={e["page"]}">原稿第 {e["page"]} 页</a></li>' for e in x['evidence'])
        return f'<blockquote>{esc(x["quote"])}</blockquote><p>{esc(x["interpretation"])}</p><p>{esc(x["judgment"])}</p><p>{esc(x["importance"])}</p><ul>{ev}</ul>'
    rendered=[]
    for i,v in enumerate(items):
        k=v['paper'];key=v['code']
        radios=''.join(f'<label><input type="radio" name="vote-{key}" value="{val}"> {lab}</label>' for val,lab in [('left','左侧更有价值'),('right','右侧更有价值'),('equal','都同样有价值'),('neither','都没有编辑价值'),('insufficient','证据不足')])
        fs='<label>左侧核心事实<select name="left_fact"><option value="">请选择</option><option>正确</option><option>错误</option><option>待核</option></select></label><label>右侧核心事实<select name="right_fact"><option value="">请选择</option><option>正确</option><option>错误</option><option>待核</option></select></label>'
        rendered.append(f'<details class="item" data-id="{key}"><summary>{i+1}　{key}　{esc(v["title"])}</summary><p><a href="{pdfroot}/{k}.pdf">本版原稿</a>　<a href="{esc(v["url"])}">登记来源</a></p><div class="cols"><article><h3>左侧意见</h3>{card(v["left"],k)}</article><article><h3>右侧意见</h3>{card(v["right"],k)}</article></div><fieldset><legend>事实与编辑选择</legend>{fs}<div>{radios}</div><label>决定性页码、选择理由、尚未核实的附带估计<textarea name="reason" rows="3"></textarea></label></fieldset></details>')
    script="""const rows=[...document.querySelectorAll('details.item')];const saveKey='intro-metric-expert-v1';
let marks={};try{marks=JSON.parse(localStorage.getItem(saveKey)||'{}')}catch(e){}
function note(){document.getElementById('status').textContent='已选择 '+Object.values(marks).filter(x=>x.vote).length+' / '+rows.length+' 对';}
for(const row of rows){const k=row.dataset.id;const data=marks[k]||{};for(const el of row.querySelectorAll('select,textarea,input')){const n=el.type==='radio'?'vote':el.name;if(el.type==='radio')el.checked=data.vote===el.value;else el.value=data[n]||'';el.addEventListener('input',()=>{(marks[k]||={})[n]=el.value;try{localStorage.setItem(saveKey,JSON.stringify(marks))}catch(e){}note()})}}
document.getElementById('export').onclick=()=>{const a=document.createElement('a');const u=URL.createObjectURL(new Blob([JSON.stringify(marks,null,2)],{type:'application/json'}));a.href=u;a.download='anonymous-expert-verdicts.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};note();"""
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>匿名编辑评审包</title><style>body{margin:0 auto;max-width:1040px;padding:24px;background:#f5f5ef;color:#1d333b;font:16px/1.65 -apple-system,"PingFang SC",sans-serif}h1{line-height:1.25}.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px}article,fieldset,details{padding:12px;border:1px solid #cdd9d4;background:#fffefa;border-radius:7px;min-width:0}details{margin:9px 0}summary{cursor:pointer;font-weight:650}label,button{display:inline-block;margin:5px}textarea{display:block;min-width:min(420px,70vw);width:100%}a{color:#205c71}blockquote,p,li{overflow-wrap:anywhere}blockquote{margin:4px 0;border-left:3px solid #608477;padding-left:9px}button{padding:8px 14px;cursor:pointer}@media(max-width:720px){.cols{grid-template-columns:1fr}body{padding:12px}}</style><h1>如果编辑只能收到一条意见</h1><p>先看论文的原句、上下文及正文证据，再分别判定左、右意见的核心科学事实。如果忽略其中一条，编辑对哪个具体结论会产生不同理解？附带估计存疑时请单独记录。可判同样有价值、均无价值或证据不足。</p><p>每对独立作答。选择保存在本机浏览器，导出后可交回组织者。没有自动提交。</p><button id="export">导出已填判词</button>　<span id="status"></span>'+''.join(rendered)+'<script>'+script+'</script></html>'
def main(portable=False):
    items,labels=pack()
    for name,data in [('expert_cases.json',items),('expert_mapping_organizer.json',labels)]:
        (O/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    (O/'expert_review.html').write_text(html(items,'../../local/seed120/pdfs')+'\n')
    if portable:
        out=R/'local/introir-metric-diagnosis/anonymous-expert-packet.zip';out.parent.mkdir(exist_ok=True,parents=True)
        with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
            z.writestr('评审入口.html',html(items,'papers'));z.write(O/'expert_cases.json','cases.json')
            for k,digest in {v['paper']:v['pdf_sha256'] for v in items}.items():
                path=R/'local/seed120/pdfs'/(k+'.pdf');assert sha(path)==digest;z.write(path,'papers/'+k+'.pdf',compress_type=zipfile.ZIP_STORED)
        print(out,out.stat().st_size)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--portable',action='store_true');main(parser.parse_args().portable)
