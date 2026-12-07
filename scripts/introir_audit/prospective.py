"""Freeze the previously unexamined manuscripts; run the original reader with one new question."""
from study import *

def register_strict():
    cfg=plan();base=read(OLD/'cohort.json')
    by={r['id']:r for r in base['roster']}
    ids=random_order(cfg['undisturbed_remaining'],'strict-new')
    assert all(by[k]['group']=='excluded' and by[k]['history']==['factor_runs_only_in_available_scientific_review_records'] for k in ids)
    assert set(ids).isdisjoint(cfg['primary']+cfg['regression']+cfg['controls'])
    for k in ids:
        assert filehash(d.pdf_path(k))==by[k]['pdf_sha256'] and filehash(d.ir_path(k))==by[k]['ir_sha256']
    record=dict(utc=utc(),rule='All remaining manuscripts in the registered 120 with factor-only research exposure and no prior individual readback, tuning, controls, regrade or former cohort. This common stratum is fixed under every proposed expansion. No substitution by outcome.',sample=ids,records=[by[k] for k in ids],question=q.QUESTION,
                model=MODEL,effort=p.EFFORT,reader_file=filehash(PRE/'reader.py'),plan=p.PLAN,final=p.FINAL,primary_rule=cfg['protocol']['scoring'])
    file=R/'prospective_roster.json'
    if file.exists():assert read(file)['sample']==ids
    else:write(file,record)

def execute(ph,n):
    cfg=read(R/'prospective_roster.json');ks=cfg['sample']
    if ph=='new-refs':parallel(ks,reference,n)
    elif ph=='new-lock':lock('new_references',ks,'reference')
    elif ph=='new-read':
        sealed('exam_answers')
        sealed('new_references')
        # This process runs only free reviews; every other phase is a distinct process.
        # Reuse exactly the original read, search, image, IR and final response path.
        p.FREE=q.QUESTION
        def work(task):
            k,arm=task
            put(k,'new-'+arm,reader.review(k,arm,'free'))
        parallel(random_order([(k,a) for k in ks for a in ('B','C')],'new-read'),work,n)
    elif ph=='new-grade':
        from assess import run_grade
        run_grade(['new'],n)
    elif ph=='new-check':
        from assess import cross_groups
        cross_groups(['new'],n)

if __name__=='__main__':register_strict()
