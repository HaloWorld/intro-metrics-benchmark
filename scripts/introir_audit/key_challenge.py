"""Audit source disagreements found in the blind control recheck, preserving locked keys."""
from study import *
from assess import checked

def main():
    keys=sealed('control_keys');exam=sealed('exam_answers')
    out=[]
    for k,c,st,_ in read(R/'exam_verification_selection.json'):
        v=get(k,'exam-cross-'+c+'-'+st)
        if not v['source_ok']:continue
        fact=v['output']['fact']
        if not ((c=='wrong' and fact=='correct') or (c!='wrong' and fact=='wrong')):continue
        draft=keys[k]['history'][-1]['draft'];old=exam[k][c+'-'+st]
        m=list(old['packet']['messages'].values())[0]
        message=dict(quote=draft['target'],**{key:val for key,val in m.items() if key!='target'})
        schema=p.obj(finding=p.enum(['substantive_error','correct_as_worded','scope_disputed']),literal_wording=p.S,source_fact=p.S,
            useful_remainder=p.S,alternate_reading=p.S,expert=p.BOOL,evidence=p.EVID)
        question=('Independently adjudicate this original anonymous opinion at its actual wording, from the source. Explicitly inspect every relevant plotted baseline and test condition; where an unqualified plural/generic admits two readings, separate the factual observation from the inference about scope. Do not assume the opinion is false or any answer key is correct. Record whether the author actually requires a universal reading or a reasonable alternative changes the verdict. Identify any useful remainder. For chart readings put exact caption text in evidence and read the bars directly. '+q.SCOPE+'\nOpinion: '+short(message))
        ev=message['evidence']+v['output']['evidence']
        ans=checked(k,'challenge-'+old['ticket'],MODEL,question,schema,pages(k,ev),lambda z:[z])
        out.append(dict(paper=k,category=c,style=st,ticket=old['ticket'],old_pass=old['output']['groups'][0]['quality']=='effective',challenge=ans,previous_check=v,opinion=message))
    write(R/'key_challenges.json',out)
if __name__=='__main__':main()
