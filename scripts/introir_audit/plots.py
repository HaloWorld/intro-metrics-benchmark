"""Render stand-alone scientific figures from summary.json. No network or fonts at view time."""
from pathlib import Path
import json,os,tempfile
os.environ.setdefault('MPLCONFIGDIR',str(Path(tempfile.gettempdir())/'introir-audit-matplotlib'))
import matplotlib
matplotlib.use('svg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

R=Path(__file__).resolve().parents[2]/'reports/introir_judge_audit'
INK='#182e35';SOFT='#4d6266';BLUE='#2b608c';GREEN='#157964';ORANGE='#bf7533';RED='#aa4b38';PURPLE='#7c6096';GRAY='#a7b3b3'
def fonts():
    for f in ('/System/Library/Fonts/Hiragino Sans GB.ttc','/System/Library/Fonts/Supplemental/Songti.ttc','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'):
        if Path(f).exists():
            font_manager.fontManager.addfont(f)
            return font_manager.FontProperties(fname=f).get_name()
    return 'sans-serif'
plt.rcParams.update({'font.family':fonts(),'svg.fonttype':'path','svg.hashsalt':'editorial-audit-v1','axes.unicode_minus':False,'font.size':11,'text.color':INK,'axes.labelcolor':INK,'xtick.color':SOFT,'ytick.color':INK})
def save(fig,name):
    dest=R/'figures';dest.mkdir(exist_ok=True)
    from io import StringIO
    svg=StringIO()
    fig.savefig(svg,format='svg',facecolor='#fffefa',metadata={'Date':None})
    (dest/(name+'.svg')).write_text('\n'.join(line.rstrip() for line in svg.getvalue().splitlines())+'\n')
    plt.close(fig)
def proportions(rows,name):
    fig,ax=plt.subplots(figsize=(6.2,2.45))
    fig.subplots_adjust(left=.215,right=.79,top=.96,bottom=.22)
    ax.set_facecolor('#fffefa')
    for y,(label,v,color) in enumerate(rows):
        if not v['n']:continue
        point=v['h']/v['n'];lo,hi=v['ci'] or [point,point]
        ax.barh(y,point,height=.36,color=color,alpha=.26,zorder=1)
        ax.hlines(y,lo,hi,lw=2,color=color,zorder=2)
        ax.vlines([lo,hi],y-.09,y+.09,lw=1.4,color=color,zorder=2)
        ax.scatter([point],[y],s=46,c=color,zorder=3,clip_on=False)
        ax.text(1.035,y,f"{v['h']}/{v['n']}  ·  {point:.0%}",va='center',fontsize=10)
    ax.set(xlim=(0,1.02),ylim=(len(rows)-.45,-.55),yticks=range(len(rows)),yticklabels=[x[0] for x in rows],
           xticks=[0,.25,.5,.75,1],xticklabels=['0%','25%','50%','75%','100%'])
    ax.grid(axis='x',color='#dce4df',lw=.7,zorder=0);ax.tick_params(length=0,pad=5)
    for spine in ax.spines.values():spine.set_visible(False)
    save(fig,name)
def legacy(s):
    fig,ax=plt.subplots(figsize=(8.6,2.6));fig.subplots_adjust(left=.16,right=.89,bottom=.26,top=.90)
    ax.set_facecolor('#fffefa')
    for i,(arm,col) in enumerate([('B',BLUE),('C',GREEN)]):
        x=s['methods'][arm];n=s['n'];old=x['old_effective'];hit=x['hit']['h']
        ax.plot([hit,old],[i,i],color=col,alpha=.45,lw=4);ax.scatter([old],[i],facecolors='white',edgecolors=col,s=94,lw=2,zorder=3)
        ax.scatter([hit],[i],c=col,s=80,zorder=3);ax.annotate(f'{hit}/{n}',(hit,i),xytext=(0,10),textcoords='offset points',ha='center',color=col)
        ax.annotate(f'{old}/{n}',(old,i),xytext=(7,0),textcoords='offset points',va='center',fontsize=10)
    ax.set(ylim=(1.46,-.55),xlim=(-.4,s['n']+.4),yticks=[0,1],yticklabels=['直接读稿','读稿加 IR'],xlabel='同批论文中的篇数',xticks=[0,10,20,30,40]);ax.grid(axis='x',color='#dce4df',lw=.7)
    ax.tick_params(length=0);[sp.set_visible(False) for sp in ax.spines.values()]
    save(fig,'cached-change')
def flips(s):
    v=s['pairs']['determinate'];n=s['n']
    pairs=[('加 IR 独中',v['right'],GREEN),('直接读稿独中',v['left'],BLUE),('两组都命中',v['both'],'#52696c'),('两组都未命中',v['neither'],GRAY),('结果待定',n-v['n'],'#aa8050'),
           ('直读错误指控',s['methods']['B']['false_charge']['h'],BLUE),('加 IR 错误指控',s['methods']['C']['false_charge']['h'],GREEN)]
    fig,ax=plt.subplots(figsize=(7.5,3.65));fig.subplots_adjust(left=.21,right=.89,bottom=.13,top=.96);ax.set_facecolor('#fffefa')
    for i,(lab,c,col) in enumerate(pairs):
        ax.barh(i,c,height=.53,color=col);ax.text(c+.028*max(n,1),i,f'{c} 篇',va='center',color=INK)
    ax.axhline(4.5,color='#bbc9c2',lw=1.1)
    ax.set(ylim=(6.5,-.5),xlim=(0,max(n,1)*1.12),yticks=range(7),yticklabels=[a for a,_,_ in pairs])
    ax.tick_params(length=0);ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True,nbins=5));ax.grid(axis='x',color='#dce4df',lw=.6)
    [sp.set_visible(False) for sp in ax.spines.values()]
    save(fig,'new-flips')
def main():
    s=json.loads((R/'summary.json').read_text());e=s['exam']
    proportions([(name,e['plain'][k],col) for k,name,col in [('critical','正确且关键',GREEN),('secondary','正确但次要',ORANGE),('wrong','引用真、判断错',RED)]],'control-pass')
    proportions([('仅换文风',e['style_flip'],PURPLE),('原文重复判分',e['identical_flip'],GRAY)],'style-flip')
    legacy(s['primary']);flips(s['new'])
if __name__=='__main__':main()
