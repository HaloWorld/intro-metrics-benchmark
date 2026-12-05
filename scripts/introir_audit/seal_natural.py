"""Seal anonymized natural votes and arm joins before the reporting code unmasks them."""
from assess import *

def seal(group):
    votes={};joins={}
    mandated=read(R/(group+'_verification_selection.json'))
    for k,(masks,_) in group_data(group).items():
        record={};join={}
        for mid,v in masks.items():
            initial=get(k,'grade-'+mid)
            path=paper_out(k,'cross-'+mid);secondary=read(path) if path.exists() else None
            if k in mandated and secondary is None:raise ValueError('incomplete selected recheck '+k)
            record[mid]=dict(message_hash=H(v['msg']),initial=initial,secondary=secondary)
            for a in v['arms']:join[a]=mid
        votes[k]=H(record);joins[k]=H(join)
    value=dict(votes=votes,method_join=joins,required_cross=H(mandated))
    path=R/(group+'_natural_lock.json')
    if path.exists():
        old=read(path);assert old['sha256']==H(value)
    else:write(path,dict(utc=utc(),sha256=H(value),**value))
    print('Sealed blinded natural decisions:',group,len(votes))
if __name__=='__main__':
    for group in sys.argv[1:]:seal(group)
