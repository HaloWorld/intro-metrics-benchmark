"""Standalone Chinese scientific figures for the three report questions."""
import os,tempfile,json
from pathlib import Path
from io import StringIO
os.environ.setdefault('MPLCONFIGDIR',str(Path(tempfile.gettempdir())/'introir-metric-matplotlib'))
import matplotlib
matplotlib.use('svg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
OUT=Path(__file__).resolve().parents[2]/'reports/introir_metric_diagnosis'
def load(f):return json.loads((OUT/f).read_bytes())
for p in ['/System/Library/Fonts/Hiragino Sans GB.ttc','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc','/System/Library/Fonts/Supplemental/Songti.ttc']:
    if Path(p).is_file():
        font_manager.fontManager.addfont(p);plt.rcParams['font.family']=font_manager.FontProperties(fname=p).get_name();break
plt.rcParams.update({'svg.fonttype':'path','svg.hashsalt':'intro-metric-diagnostic-v1','axes.unicode_minus':False,'font.size':10,'text.color':'#17383c'})
NAMES=['有用门槛','关键命中','同篇盲选'];METHODS=['legacy','decisive','pair']
COL=['#295d86','#167962','#bac7c1','#be843e']
def finish(fig,name):
    area=OUT/'figures';area.mkdir(exist_ok=True)
    doc=StringIO();fig.savefig(doc,format='svg',facecolor='#fffefa',metadata={'Date':None});plt.close(fig)
    (area/(name+'.svg')).write_text('\n'.join(s.rstrip() for s in doc.getvalue().splitlines())+'\n')
def axes(xmax,ht=2.15):
    fig,ax=plt.subplots(figsize=(4.8,ht));fig.subplots_adjust(left=.21,right=.82,bottom=.17,top=.92)
    ax.set(ylim=(2.5,-.55),xlim=(0,xmax),yticks=[0,1,2],yticklabels=NAMES)
    ax.tick_params(axis='both',length=0,labelcolor='#405c60',pad=5)
    ax.set_facecolor('#fffefa');ax.set_axisbelow(True);ax.grid(axis='x',color='#e2e8e1',lw=.8)
    for side in ax.spines.values():side.set_visible(False)
    return fig,ax
def main():
    val=load('validation.json')['metrics'];sys=load('systems.json')['summary']
    fig,ax=axes(20);ax.set_xticks([0,5,10,15,20])
    for i,m in enumerate(METHODS):
        v=val[m]['weakened'];n=v['counts'].get('correct',0)
        ax.barh(i,20,height=.37,color='#e9ede7');ax.barh(i,n,height=.37,color='#237760')
        ax.text(20.4,i,f'{n}/{v["n"]}',va='center',fontsize=11)
    finish(fig,'weakened')
    fig,ax=axes(10);ax.set_xticks([0,2,4,6,8,10])
    for i,m in enumerate(METHODS):
        for offset,typ,col in [(-.13,'style','#80568e'),(.15,'repeat','#586e78')]:
            n=val[m][typ]['counts'].get('artificial',0)
            ax.barh(i+offset,10,height=.17,color='#edf0e9');ax.barh(i+offset,n,height=.17,color=col)
            ax.text(10.24,i+offset,f'{n}/10',va='center',color=col,fontsize=9.5)
    finish(fig,'noise')
    fig,ax=axes(40);ax.set_xticks([0,10,20,30,40])
    for i,m in enumerate(METHODS):
        x=0
        for key,col in zip(['B','C','tie','undetermined'],COL):
            n=sys[m]['counts'][key]
            ax.barh(i,n,left=x,height=.43,color=col,edgecolor='#fffefa',lw=.55)
            if n>=6:ax.text(x+n/2,i,f'{n}/40',ha='center',va='center',color='white' if key in ('B','C') else '#263d3e',fontsize=9)
            x+=n
        ax.text(40.5,i,'40 篇',va='center',fontsize=9.5)
    finish(fig,'systems')
if __name__=='__main__':main()
