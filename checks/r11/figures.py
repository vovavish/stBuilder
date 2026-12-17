"""Publication figures. Dependencies used on the stand are matplotlib 3.6.2 and numpy 1.23.5."""
import json,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.ticker import FuncFormatter
import numpy as np

C=['#2366a4','#a3460b','#007668']
INK='#183045';SOFT='#425d72';LIGHT='#dfe9ec'
fmt=lambda n,p=1:f'{n:.{p}f}'.replace('.',',')
modes=['A1','A2','A3']
names=['Комплект','Опрос API','События']
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'text.color':INK,'axes.labelcolor':SOFT,
    'axes.titlecolor':INK,'axes.titleweight':'bold','axes.titlesize':13,'axes.titlepad':15,
    'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
    'xtick.color':SOFT,'ytick.color':SOFT,'xtick.major.size':0,'ytick.major.size':0,
    'axes.edgecolor':LIGHT,'axes.axisbelow':True,'legend.frameon':False,'svg.fonttype':'none',
    'svg.hashsalt':'r11','grid.color':LIGHT,'grid.linewidth':.8})

def save(fig,d,name):
    for ext in ('svg','png'):
        fig.savefig(d/(name+'.'+ext),dpi=210,bbox_inches='tight',pad_inches=.18,facecolor='white',
                    metadata={'Date':None} if ext=='svg' else {})
    path=d/(name+'.svg')
    path.write_text('\n'.join(s.rstrip() for s in path.read_text(encoding='utf8').splitlines())+'\n',encoding='utf8',newline='\n')
    plt.close(fig)
def panes(n=1,h=4.1,w=10):
    fig,axs=plt.subplots(1,n,figsize=(w,h),squeeze=False)
    fig.subplots_adjust(wspace=.29)
    return fig,axs[0]
def plots(obj,d):
    d.mkdir(exist_ok=True,parents=True)
    g=obj['E2']['groups'];rows=obj['E2']['delays']
    fig,(ax,mini)=panes(2,4.0,10.4)
    for j,m in enumerate(modes):
        xs=sorted(v['latencyMs']/1000 for v in rows if v['latencyMs'] is not None and v['mode']==m)
        ys=np.arange(1,len(xs)+1)*100/len(xs)
        for a in (ax,mini):
            if a is mini and m!='A3':continue
            a.step([0]+xs+[max(xs[-1],70)],[0]+list(ys)+[100],where='post',lw=2.1,color=C[j],ls=['-','--','-'][j],
                   label=m+'    '+fmt(g[j]['time']['p95']/1000,2)+' с')
            a.scatter(g[j]['time']['p95']/1000,95,s=47,facecolor=C[j],edgecolor='white',zorder=5)
    for a,title in [(ax,'Все способы'),(mini,'A3 в увеличенном масштабе')]:
        a.set_title(title,loc='left')
        a.set_xlabel('Задержка готовности, с',labelpad=9)
        a.set_ylim(0,104);a.set_yticks([0,25,50,75,95]);a.grid(axis='y')
        a.axhline(95,ls='--',lw=1,color='#68849a')
        a.xaxis.set_major_formatter(FuncFormatter(lambda n,_:fmt(n,2).rstrip('0').rstrip(',')))
    ax.set_ylabel('Доля завершённых обновлений, %',labelpad=10)
    ax.set_xlim(0,max(70,5+max(x['time']['max']/1000 for x in g)))
    mini.set_xlim(0,1.08*g[2]['time']['max']/1000)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda n,_:fmt(n,0)))
    ax.legend(loc='lower right',fontsize=10,title='95-й процентиль',title_fontsize=10)
    save(fig,d,'01-distribution')
    fig,axes=panes(3,3.65,11)
    for ax,size in zip(axes,[10,100,1000]):
        limit=0
        for j,m in enumerate(modes):
            r=next(v for v in obj['E1']['groups'] if v['size']==size and v['mode']==m)
            values=np.array([v['readyMs'] for v in obj['E1']['rows'] if v['size']==size and v['mode']==m])/1000
            limit=max(limit,max(values))
            ax.scatter(j+np.linspace(-.12,.12,len(values)),values,s=16,color=C[j],alpha=.40,zorder=2)
            ax.vlines(j,*[v/1000 for v in r['ciMedian']],color=C[j],lw=3)
            y=r['time']['median']/1000
            ax.scatter(j,y,edgecolor='white',color=C[j],s=55,zorder=4)
            ax.annotate(fmt(y,2 if y<10 else 1),(j,max(values)),xytext=(0,7),ha='center',textcoords='offset points',color=C[j],fontweight='bold')
        ax.set_title(str(size)+' изделий',loc='left')
        ax.set_xticks(range(3),modes);ax.grid(axis='y');ax.set_xlim(-.46,2.46);ax.set_ylim(0,limit*1.21)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda n,_:fmt(n,2).rstrip('0').rstrip(',')))
    axes[0].set_ylabel('До готовности каталога, с',labelpad=11)
    save(fig,d,'02-initial')
    fig,(a,b)=panes(2,3.3,10.6)
    for ax,lab,key,div,prec in [(a,'Запросы к PDM','requests',1,0),(b,'Ответы PDM, Мбайт','sourceBytes',1e6,2)]:
        ax.set_title(lab,loc='left')
        top=max(x[key]/div for x in g)
        for j,x in enumerate(g):
            y=2-j;v=x[key]/div
            idle=x['idle'][key]/div
            ax.barh(y,v-idle,color=C[j],height=.43)
            ax.barh(y,idle,left=v-idle,color='white',edgecolor=C[j],hatch='////',height=.43)
            ax.text(v+top*.03,y,fmt(v,prec),va='center',fontweight='bold',color=C[j])
            if idle>top*.16:
                ax.text(v-idle/2,y,fmt(idle,prec if prec==0 else 1),ha='center',va='center',fontsize=9,
                    bbox={'facecolor':'white','edgecolor':'none','pad':1})
        ax.set_yticks([2,1,0],modes);ax.set_xlim(0,top*1.25);ax.set_ylim(-.6,2.6);ax.grid(axis='x')
    save(fig,d,'03-load')
    fig,(a,b)=panes(2,3.05,10.6)
    for ax,ixs,title in [(a,(0,1),'A1 и A2'),(b,(2,),'A3')]:
        ax.set_title(title,loc='left')
        for j in ixs:
            left=0
            for v,col,label in zip(g[j]['meanStagesMs'],['#1d517e','#3c917e','#b15016'],['До обнаружения','До получения файлов','До готовности']):
                ax.barh(1-j if ax is a else 0,v/1000,left=left,height=.38,color=col,label=label if j==0 else None)
                left+=v/1000
            ax.text(left*1.02,1-j if ax is a else 0,fmt(left,2),va='center',fontweight='bold')
        ax.set_yticks([1,0] if ax is a else [0],['A1','A2'] if ax is a else ['A3'])
        ax.set_xlabel('Средняя задержка, с',labelpad=9)
        ax.xaxis.set_major_formatter(FuncFormatter(lambda n,_:fmt(n,2).rstrip('0').rstrip(',')))
        ax.set_ylim(-.65,1.65 if ax is a else .65);ax.set_xlim(0,max(sum(g[j]['meanStagesMs']) for j in ixs)*.00121)
        ax.grid(axis='x')
    fig.legend(loc='upper center',ncol=3,bbox_to_anchor=(.5,1.24),fontsize=10)
    save(fig,d,'04-stages')
    fig,(a,b)=panes(2,3.05,10.4)
    samples=obj['E6']['models']
    for ax,title,key,unit in ((a,'Вызов конвертера, с','totalMs',1000),(b,'Пиковая память процесса, МиБ','maxRSSKiB',1024)):
        ax.set_title(title,loc='left')
        high=max(x[key] for x in samples)/unit
        for i,x in enumerate(samples):
            value=x[key]/unit
            ax.barh(2-i,value,height=.39,color='#206990' if ax is a else '#007668')
            ax.text(value+.027*high,2-i,fmt(value,2 if ax is a else 1),va='center',fontweight='bold')
        ax.set_yticks([2,1,0],[x['code'] for x in samples])
        ax.set_xlim(0,high*1.25);ax.grid(axis='x')
        ax.xaxis.set_major_formatter(FuncFormatter(lambda n,_:fmt(n,2).rstrip('0').rstrip(',')))
    save(fig,d,'05-step')
if __name__=='__main__':
    plots(json.loads(Path(sys.argv[1]).read_text(encoding='utf8')),Path(sys.argv[2]))
