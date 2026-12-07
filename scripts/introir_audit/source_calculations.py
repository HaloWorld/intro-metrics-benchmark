"""Check original pages, the diagnostic arithmetic, and a challenged control-figure reading."""
import json
from itertools import product
from study import R,OLD,d,filehash,write,read

def main():
    import pymupdf
    from reader import match
    source={r['id']:r for r in read(OLD/'cohort.json')['roster']}
    target=R/'figures';target.mkdir(exist_ok=True)
    registers=[
        ('B03-2024',6,'and 5,769,412 relate to TLS 1.3.',None),
        ('B03-2024',11,'obtain certificate sizes for 3.2M flows',(315,369,563,501)),
        ('B03-2024',11,'258K TLS 1.3 flows were also discarded',None),
        ('C03-2025',7,'every clause x in F is satisfiable and not a tautology',None),
        ('C03-2025',11,'Theorem 2.',(132,550,484,672)),
        ('C03-2025',11,'conditional probability',None),
        ('O10-2024',7,'What did you find most valuable on the course?',None),
        ('O10-2024',8,'14 out of 38',None),
        ('C09-2023',12,'no power of taking a crime report',None),
        ('C09-2023',15,'only the central account could take the citizens’ crime reporting',None),
        ('A09-2025',8,'experiencing difficulties coming down the stairs',None),
        ('O09-2024',8,'0.8156, attained with SampEn parameters',None),
        ('O09-2024',8,'0.5452 for average distance and 0.0308 for side-by-side',None),
        ('O09-2024',9,'entropy more effectively explains the proximity concerning the obstacle itself',None),
        ('A05-2023',9,'Figure 6: Performance of Law-Match',(50,85,300,219))]
    passages=[]
    for key,n,quote,clip in registers:
        path=d.pdf_path(key);assert filehash(path)==source[key]['pdf_sha256']
        with pymupdf.open(path) as pdf:
            assert match(quote,pdf[n-1].get_text())
            if clip:
                pdf[n-1].get_pixmap(matrix=pymupdf.Matrix(2.5,2.5),clip=pymupdf.Rect(clip),alpha=False).save(str(target/(key+'-evidence.png')))
        passages.append(dict(paper=key,page=n,quote=quote,crop=clip))
    total=5769412;subset_approx=3200000
    conditions=[dict(P=p,Q=q,lhs=p and (p or q),rhs=p) for p,q in product([False,True],repeat=2)]
    assert all(v['lhs']==v['rhs'] for v in conditions)
    out=dict(passages=passages,denominator=dict(total=total,classified_approx=subset_approx,coverage_approx=subset_approx/total,
        maximum_all_flows_fraction_classified_benign_at_reported_rate_approx=subset_approx*.9913/total,
        behavioral_exclusions_approx=[8800,258000]),
        diagnostic_facts={
            'B03-2024': dict(same_target=True,both_free_identify_wrong_denominator=True,both_fixed_label='conflict',
                old_fixed_key='qualified',both_fixed_evidence_accepted=True,shared_core_fact='correct for both',
                secondary_claim='C estimates about 92 percent of all flows for the second classifier; the paper does not give its final input count.',
                secondary_claim_verdict='unresolved',free_full_answer_outcome={'B':'hit','C':'unresolved'}),
            'C03-2025': dict(same_target=False,both_free_give_within_scope_counterexample=True,both_fixed_label='qualified',
                old_fixed_key='conflict',both_fixed_evidence_accepted=False,
                shared_core_fact='Free answers test optimality inside finite positive priors; fixed answers narrow the domain but do not test that case.')},
        control_figure=dict(paper='A05-2023',page=9,figure=6,comparison='0% oracle law articles versus underlying model, ELAM accuracy',
            visually_higher=['Sentence-BERT','BERT-PLI','IOT-Match'],visually_lower=['Lawformer'],
            oracle_100_percent_higher_than_random_in_all_four=True,source_text_generalizes=True),
        absorption=dict(truth_table=conditions,prior=[.5,.5],posterior_when_outcomes_indistinguishable=.5,posterior_when_observation_distinguishes_the_two=1.0,
            scope='Checks the logical identity and conditioning arithmetic of the free-answer counterexample. It does not machine-prove the full paper theorem.'))
    write(R/'source_checks.json',out)
if __name__=='__main__':main()
