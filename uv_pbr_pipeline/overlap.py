# SPDX-License-Identifier: GPL-3.0-or-later
"""Confirm UV overlap via triangle clipping (same-edge contact is not overlap).
Pair area sum is not union: mixed triple overlaps can count more than once.
"""
from collections import defaultdict
from pathlib import Path
import itertools,json,sys
import numpy as np
def cross(ax,ay,bx,by): return ax*by-ay*bx
def signed(p):
    return sum(cross(*a,*b) for a,b in zip(p,p[1:]+p[:1]))*.5
def ccw(p):
    return p if signed(p)>0 else list(reversed(p))
def clip_area(p,q):
    for (ax,ay),(bx,by) in zip(q,q[1:]+q[:1]):
        ux,uy=bx-ax,by-ay
        vals=[cross(ux,uy,x-ax,y-ay) for x,y in p]
        out=[]
        for s,e,fs,fe in zip(p[-1:]+p[:-1],p,vals[-1:]+vals[:-1],vals):
            if (fs>=0)!=(fe>=0):
                t=fs/(fs-fe);out.append((s[0]+t*(e[0]-s[0]),s[1]+t*(e[1]-s[1])))
            if fe>=0:out.append(e)
        p=out
        if len(p)<3:return 0.
    return abs(signed(p))
def audit(d,policy):
    n=d['atlas_px']; ngrid=128
    t=np.asarray([x['new'] for x in d['triangles']])
    parents=list(range(len(t)))
    def root(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]]
            i=parents[i]
        return i
    edges={}
    for i,(tri,info) in enumerate(zip(t,d['triangles'])):
        keys=[(ix,round(p[0],7),round(p[1],7)) for ix,p in zip(info['v'],tri)]
        for a,b in zip(keys,[keys[1],keys[2],keys[0]]):
            edge=tuple(sorted((a,b))); other=edges.setdefault(edge,i)
            if other!=i:parents[root(i)]=root(other)
    charts=[root(i) for i in range(len(t))]
    mins=t.min(1);maxs=t.max(1); cells=defaultdict(list)
    lo=np.floor(mins*ngrid).astype(int);hi=np.floor(maxs*ngrid).astype(int)
    pairs=0; chartpairs=0; area=0.; intra_area=0.;largest=[]
    tri=[ccw([tuple(q) for q in p]) for p in t]
    for i in range(len(t) if policy=="unique" else 0):
        near=set()
        for key in itertools.product(range(lo[i,0],hi[i,0]+1),range(lo[i,1],hi[i,1]+1)):
            near.update(cells[key]);cells[key].append(i)
        for j in near:
            if (maxs[i]<=mins[j]).any() or (maxs[j]<=mins[i]).any():continue
            a=clip_area(tri[i],tri[j])
            if a>1e-11:
                pairs+=1;area+=a
                same=charts[i]==charts[j]
                if same:intra_area+=a
                else:chartpairs+=1
                largest.append((a,i,j,same))
    largest.sort(reverse=True)
    out={'triangles':len(t),'overlap_triangle_pairs':pairs,'cross_chart_pairs':chartpairs,'same_chart_pairs':pairs-chartpairs,
    'pair_area_sum_in_1k_pixels':round(area*1024**2,4),'same_chart_pair_area_sum_in_1k_pixels':round(intra_area*1024**2,4),
    'excluded_pair_area_below_uv':1e-11,'largest_5':[(round(a*n*n,4),i,j,same) for a,i,j,same in largest[:5]]}
    out.update(layout_policy=policy,
        degenerate=int((np.abs((t[:,1,0]-t[:,0,0])*(t[:,2,1]-t[:,0,1])-(t[:,1,1]-t[:,0,1])*(t[:,2,0]-t[:,0,0]))<=2e-10).sum()),
        outside_tile=int(((t < -1e-6)|(t > 1+1e-6)).any((1,2)).sum()),
        islands=len(set(charts)),uv_set=d.get('uv','UV_GAME'),
        overlap_evaluated=policy=="unique",
        interpretation='Review topology, materials and target mip. Intentional-stack policy skips overlap; no automatic approval.')
    return out

if __name__=='__main__':
    src,dst,mode=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
    assert mode in {'unique','tiled'}
    data=json.loads(Path(src).read_text(encoding='utf-8'))
    result=audit(data,mode)
    Path(dst).write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))
