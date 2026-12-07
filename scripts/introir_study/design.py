"""Resolve development-only provenance, PDF versions and clean experimental inputs."""
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pymupdf
from pipeline import fullpaper as fp, sources

REPORT = ROOT / 'reports/introir_vs_llm'
LOCAL = ROOT / 'local/introir-study'
BASE = 'b403a2e0487e88a0c4a51157ac56b4b24e06da21'
SEED = 'introir-paper-trial-v1'
ID = re.compile(r'\b[ABCO]\d{2}-202[345]\b')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def hashed(obj):
    return digest(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())

def read(path):
    return json.loads(Path(path).read_bytes())

def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    tmp.replace(path)

def keyed(path, field):
    return {r[field]:r for r in sources.rows(path)}

@lru_cache(maxsize=1)
def dev():
    return keyed(ROOT / 'data/benchmark/dev.jsonl','id')

@lru_cache(maxsize=1)
def features():
    return fp.ir_rows('dev')

def pdf_path(key):
    return ROOT / 'local/seed120/pdfs' / (key+'.pdf')

def ir_path(key):
    return ROOT / features()[key]['bundle'] / 'ir.json'

def stratified(pool, n, salt):
    groups = defaultdict(list)
    for k in pool:
        groups[dev()[k]['area_index']].append(k)
    order = lambda k: hashed([SEED,salt,k])
    for group in groups.values():
        group.sort(key=order)
    areas = sorted(groups,key=order)
    selected = []
    while len(selected)<n and any(groups.values()):
        for area in areas:
            if groups[area] and len(selected)<n:
                selected.append(groups[area].pop(0))
    return selected

def roster():
    tags = defaultdict(set)
    def mark(ids, name):
        for k in ids:
            if k in dev():
                tags[k].add(name)
    def ids_in(name):
        return set(ID.findall((ROOT / name).read_text()))
    mark(fp.SEEN,'pilot_or_comparator_development')
    s2 = read(ROOT/'data/reports/stage2_summary.json')['readings']
    for group in ('audit','wrong_predicate','incidental_misses'):
        mark([s.split('/')[0] for s in s2[group]],'stage2_scientific_readback')
    mark([p.stem for p in (ROOT/'local/corpus-review').glob('*.jpg')],'known_layout_inspection')
    mark(ids_in('local/stage2/repaired-examples.log'),'known_parser_repair')
    mark(ids_in('local/stage3-readback.log'),'stage3_readback')
    mark([r['doc_id'] for r in read(ROOT/'data/reports/stage4_backtest.json')['dev_audit']['judgments']],'stage4_blind_read')
    stage5 = read(ROOT/'data/reports/stage5_backtest.json')['corpus']['dev_draw']
    mark(stage5,'stage5_and_5b_blind_read')
    # Technical source inspection is recorded separately from scientific adjudication.
    mark(ids_in('docs/STAGE2_DEV_ANALYSIS.md')-set(k for k in tags if 'stage2_scientific_readback' in tags[k]),'stage2_named_example')
    for name in ('local/stage4-pdf-readback.py','local/stage5-field-audit.py','local/stage5-field-audit-clean.py','local/stage3-check-quotes.py'):
        mark(ids_in(name),'named_technical_check')
    usable = {}
    for k,r in dev().items():
        reasons = []
        pdf = pdf_path(k)
        if not pdf.is_file() or digest(pdf.read_bytes()) != r['source']['sha256']:
            reasons.append('PDF missing or mismatched')
        if k not in features() or not ir_path(k).exists():
            reasons.append('no matching Stage 4 factor row/IR')
        intro = ROOT/'data/benchmark'/r['txt']
        if not intro.is_file() or digest(intro.read_bytes()) != r['txt_sha256']:
            reasons.append('introduction missing or mismatched')
        usable[k] = reasons
    clean = [k for k in dev() if not tags[k] and not usable[k]]
    primary = stratified(clean,40,'primary')
    regression = stratified([k for k in stage5 if not usable[k]],20,'regression')
    pilot = sorted(k for k in dev() if not usable[k] and 'stage4_blind_read' in tags[k] and k not in stage5)[0]
    assert len(primary)==40 and len(regression)==20 and pilot not in primary+regression
    rows = []
    for k,r in dev().items():
        group = 'primary' if k in primary else 'regression' if k in regression else 'pilot' if k==pilot else 'excluded'
        rows.append(dict(id=k,group=group,area=r['area'],area_index=r['area_index'],year=r['year'],
            title=r['title'],url=r['source']['url'],version=r['source']['version'],pages=r['source']['pages'],
            pdf_sha256=r['source']['sha256'],intro_sha256=r['txt_sha256'],
            ir_sha256=digest(ir_path(k).read_bytes()) if k in features() and ir_path(k).exists() else None,
            history=sorted(tags[k]) or ['factor_runs_only_in_available_scientific_review_records'],
            exclusion=usable[k] or ([] if group!='excluded' else ['prior exposure' if tags[k] else 'stratified draw'])))
    return dict(baseline=BASE,seed=SEED,primary=primary,regression=regression,pilot=pilot,roster=rows)

def normalized(s):
    s=unicodedata.normalize('NFKD',s).casefold()
    return ''.join(c for c in s if c.isalnum())

@lru_cache(maxsize=128)
def manuscript(key):
    r=dev()[key]
    p=pdf_path(key)
    sources.check_source(p,r['source']['sha256'])
    with pymupdf.open(p) as doc:
        pages=[page.get_text("text") for page in doc]
        assert len(pages)==r['source']['pages']
    intro=(ROOT/'data/benchmark'/r['txt']).read_text()
    return intro,pages

def summary_ir(key):
    row=features()[key]
    ir=read(ir_path(key))
    scores=fp.clean_scores(row)
    bysid={s['sid']:i for i,s in enumerate(row['sentences'])}
    sentences=[]
    for sent in ir['layer1_structure']['sentences']:
        sid=sent['sid']
        if sid in bysid:
            i=bysid[sid]
            sentences.append([sid,sent['block_id'],sent['text'],round(float(scores[i]),4),
                [row['scores'][c][i] for c in fp.spec.CLEAN]])
    entities=ir['layer2_entities']
    return dict(columns=['sid','block','raw IR sentence','IR_clean within-paper score','native features in listed order'],
        features=list(fp.spec.CLEAN),sentences=sentences,
        quantities=entities['quant_values'],crossrefs=entities['crossrefs'],acronyms=entities['acronym_defs'],
        edge_types=sorted({e['type'] for e in ir['layer4_graph']['edges']}))

def raw_ir_query(key,sids):
    ir=read(ir_path(key))
    sids=set(sids)
    valid={s['sid'] for s in ir['layer1_structure']['sentences']}
    sids &= valid
    syntax=[s for s in ir['layer3_syntax'] if s['sid'] in sids]
    edges=[e for e in ir['layer4_graph']['edges'] if any(t.split(':')[0] in sids for t in (e['src'],e['dst']))]
    refs={t['node_ref'] for s in syntax for t in s['tokens'] if t.get('node_ref')}
    nodes={k:[v for v in vs if v.get('id') in refs or v.get('sid') in sids or sids.intersection(v.get('sids',[]))]
           for k,vs in ir['layer2_entities'].items()}
    return dict(syntax=syntax,graph=edges,entities=nodes)

if __name__=='__main__':
    value=roster()
    write(REPORT/'cohort.json',value)
    print('primary',len(value['primary']),'regression',len(value['regression']),'pilot',value['pilot'])
