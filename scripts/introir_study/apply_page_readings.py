"""Replay the four masked original-page transcriptions checked before unblinding."""
from design import LOCAL,REPORT,digest,hashed,read,write
from client import render
from reader import match
from design import manuscript

def main():
    for r in read(REPORT/'page_readings.json'):
        k,kind,ids=r['paper'],r['kind'],r['ids']
        base=LOCAL/'derived'/k
        path=base/({'fixed':'fixed-audit','free':'judgment','location':'location-audit'}[kind]+'.json')
        record=read(path)
        if kind=='location':
            g=record[ids[0]]
            i=None
        else:
            groups=record['groups'] if kind=='fixed' else record['judgment']['groups']
            i,g=next((i,g) for i,g in enumerate(groups) if g['ids']==ids)
        assert hashed({k:v for k,v in g.items() if k not in ('source_checks','evidence')})==r['locked_decision_sha256']
        trail=read(base/'masked-citation-recovery.json')
        assert next(e for e in trail if e['kind']==kind and e['ids']==ids)['recovery']['substantiated']
        pages=manuscript(k)[1]
        for source in r['evidence']:
            n=source['page']
            assert digest(render(k,n).read_bytes())==r['image_sha256'][str(n)]
            if source['check']=='text':
                assert match(source['quote'],pages[n-1])
            else:
                assert source['check']=='original_page_visual' and source['panel']
        g['evidence']=[{f:e[f] for f in ('quote','page')} for e in r['evidence']]
        checks=[[e['page'],True] for e in r['evidence']]
        if kind=='location':
            g['source_checks']=checks
        else:
            record['source_checks'][i]=checks
        write(path,record)
    print('Replayed 4 blinded physical page readings; all original decisions retained.')

if __name__=='__main__':
    main()
