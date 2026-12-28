import numpy as np, json, sys, itertools
d=sys.argv[1]; cap=json.load(open(d+'/capture.json')); out={}
def bits(w,n): return ((w[...,None]>>np.arange(n,dtype=np.uint32))&1).astype(np.uint8)
maj={}
for j,v in cap['jobs'].items():
    b=bits(np.load(f'{d}/{j}_resp_u32.npy'),min(32,v['positions']))
    if v['positions']>32: b=np.concatenate([b,bits(np.load(f'{d}/{j}_resp_hi_u32.npy'),v['positions']-32)],2)
    R=b.shape[1]; o=b.sum(1); m=(2*o>R).astype(np.uint8); maj[j]=m
    hd=np.array([(m[:,a]!=m[:,c]).mean() for a,c in itertools.combinations(range(m.shape[1]),2)])
    rel=np.maximum(o,R-o).mean(0)/R; u=m.mean(0)
    same=((m.sum(1)==0)|(m.sum(1)==m.shape[1])).mean()
    s=dict(positions=int(m.shape[1]),n=int(m.shape[0]),uniqueness=hd.mean(),hd_min=hd.min(),hd_max=hd.max(),ones_mean=u.mean(),ones_min=u.min(),ones_max=u.max(),rel_mean=rel.mean(),rel_min=rel.min(),all_positions_agree=same)
    try:
        t=bits(np.load(f'{d}/{j}_tap_u32.npy'),32); to=t.sum(1); tm=(2*to>R)
        s.update(tap_ones=tm.mean(),tap_ones_min=tm.mean(0).min(),tap_ones_max=tm.mean(0).max(),tap_rel=(np.maximum(to,R-to)/R).mean(),tap_hd=np.mean([(tm[:,a]!=tm[:,c]).mean() for a,c in itertools.combinations(range(32),2)]))
    except FileNotFoundError: pass
    out[j]={k:(round(float(x),4) if not isinstance(x,int) else x) for k,x in s.items()}; print(j,out[j])
for a,c in itertools.combinations([j for j in maj if j!='apuf_k16'],2): 
    x=(maj[a]!=maj[c]).mean(0); print('same-position design difference',a,c,'mean %.3f min %.3f max %.3f'%(x.mean(),x.min(),x.max()))
json.dump(out,open(d+'/pilot_stats.json','w'),indent=1)
