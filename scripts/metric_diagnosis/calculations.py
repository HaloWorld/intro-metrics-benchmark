"""Small independent checks on the diagnostic manuscripts, kept separate from editorial votes."""
from itertools import combinations, product
from layout import *
from scripts.metric_diagnosis.sources import raw_context

def check_page(k,n,fragments):
    pages=d.manuscript(k)[1];context=[raw_context(pages[n-1],s) for s in fragments]
    assert all(context),(k,n,fragments)
    return dict(page=n,quotes=fragments,context=context)
def graph():
    vertices=set(range(4));edges=[(0,1),(1,2),(2,0)]
    def connected(v):
        if not v:return False
        visited={min(v)}
        for _ in v:visited|={w for x,y in edges for u,w in [(x,y),(y,x)] if u in visited and w in v}
        return visited==v
    def two_color(v):
        return any(all(bits[x]!=bits[y] for x,y in edges if x in v and y in v) for bits in product([0,1],repeat=4))
    return [list(s) for size in range(1,5) for s in combinations(sorted(vertices),size) if connected(set(s)) and two_color(vertices-set(s))]
def main():
    b=5769412;seen=3200000
    out={}
    out['B03-2024']=dict(core_coverage=seen/b,all_flows_observed_benign_approx=seen*.9913/b,
        conditional_all_flow_benign_approx=(b-8800-258000)*.9635/b,
        conditional_assumption='Only the two specified exclusions reduce the second classifier input. Its final count is not reported.',
        sources=[check_page('B03-2024',6,['5,769,412 relate to TLS 1.3']),check_page('B03-2024',11,['obtain certificate sizes for 3.2M flows','258K TLS 1.3 flows were also discarded'])])
    modulus=9;radix=16;x=y=3;mprime=(-pow(modulus,-1,radix))%radix;value=x*y;q0=value*mprime%radix
    value=(value+q0*modulus)//radix
    assert value==9 and value%modulus==0
    out['O06-2023']=dict(modulus=modulus,radix=radix,input=[x,y],printed_algorithm=value-modulus if value>modulus else value,
        canonical=value%modulus,math='The printed strict inequality leaves M as the representative of zero.',
        sources=[check_page('O06-2023',1,['5. if (P > M): 6. P = P − M','Output: P = ABR']),check_page('O06-2023',4,['a divide by R (a right shift by n bits'])])
    feasible=graph();assert {len(s) for s in feasible}=={1,2,3}
    out['O06-2025']=dict(vertices=4,edges=[[0,1],[1,2],[2,0]],allowed_budget=4,all_feasible_vertex_sets=feasible,
          exact_size_four_feasible=False,sources=[check_page('O06-2025',4,['size at most b']),check_page('O06-2025',11,['a weight w such that','d-SAT problem cannot be solved'])])
    out['B06-2023']=dict(k=1,scaled_floor=(1+2)//4,denominator=2*((1+2)//4),same_theorem=True,
        sources=[check_page('B06-2023',9,['this implies that for all k ≥ 2, we have'])])
    out['B05-2025']=dict(identity='L minus L equals the empty relation for any L',illustrative_checks=[sorted(set(range(i))-set(range(i))) for i in range(4)],
        sources=[check_page('B05-2025',9,['is not safe and hence not effectively safe']),check_page('B05-2025',10,['it defines a decidable class of safe and computable queries'])])
    out['A04-2024']=dict(peak_platform_excess=8/4.28-1,sources=[check_page('A04-2024',4,['75% in LLaMA2 (SwiGLU)-70B are responsible for 80%']),
        check_page('A04-2024',10,['for Falcon-40B, up to 11.69']),check_page('A04-2024',11,['On a lower-end setup (PC-Low)'])])
    write(ROOT/'diagnostic_calculations.json',out)
    # Keep the printed heat-map, including both axis labels and its caption, with the offline report.
    import pymupdf
    figures=ROOT/'figures';figures.mkdir(exist_ok=True)
    with pymupdf.open(d.pdf_path('B04-2025')) as doc:
        page=doc[6];clip=pymupdf.Rect(43,334,302,559)
        region=page.get_textbox(clip)
        assert all(s in region for s in ['0.74','0.05','0.48','0.07','Normalized Category Co-occurrence'])
        page.get_pixmap(matrix=pymupdf.Matrix(2.5,2.5),clip=clip,alpha=False).save(figures/'B04-2025-fig3.png')


def typeset_ballot_check():
    from scripts.metric_diagnosis import run as ex,score
    import pymupdf
    k='C06-2024'
    if any(not ex.out(k,'control-fact-'+str(i)).exists() for i in (0,1)):return
    ballots=[ex.load(k,'control-fact-'+str(i)) for i in (0,1)]
    settled=score.mirrored(ballots)
    assert settled==dict(value='undetermined',cause='source',individual=['ft','ft'])
    e=next(e for e in ballots[0]['output']['decisive_evidence'] if e['page']==9)
    assert '∃' in e['quote']
    box=pymupdf.Rect(130,495,487,606)
    with pymupdf.open(d.pdf_path(k)) as doc:
        pg=doc[8];text=pg.get_textbox(box)
        assert '∃' in text and '∀' in text and '(3)' in text
        pg.get_pixmap(matrix=pymupdf.Matrix(2.4,2.4),clip=box,alpha=False).save(ROOT/'figures/C06-2024-definition6.png')
    write(ROOT/'typeset_ballot_check.json',dict(paper=k,kind='fact',pdf_sha256=sig(d.pdf_path(k)),page=9,location='Definition 6, equations (2) and (3)',original_crop='figures/C06-2024-definition6.png',physical_clip_points=list(box),
          judged_tickets=[b['ticket'] for b in ballots],preferences=settled,literal_fragment=e['quote'],original_page_interpretation='式 (2) 用全称量词要求维持原有胜局，式 (3) 的量词是存在，满足至少一个可能世界从败转胜即可。两张正式票都选择这个有据的解释。',
          note='正式共识仍为待定。一张票的第 9 页数学原引在原版中可定位，但用线性文本无法按原规则匹配。此处为看票后的物理页检查。'))
if __name__=='__main__':
    main()
    typeset_ballot_check()
