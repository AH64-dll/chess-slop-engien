"""Cross-anchor calibration of several views of the same decision."""
from collections import defaultdict
import json
import numpy as np
from local_views import VIEWS, DATA


def load():
    rows=[]
    cost=0
    with VIEWS.open() as views,DATA.open() as data:
        for v,d in zip(map(json.loads,views),map(json.loads,data),strict=True):
            assert v["seed"]==d["seed"]
            cost+=v["cost"]
            groups=defaultdict(list)
            for (path,*x),(p,base,extra,target) in zip(v["rows"],d["rows"],strict=True):
                assert p==path and base[0]==x[-1]
                groups[tuple(path[:2])].append([*x,extra[0],target[0]])
            for group in groups.values():
                if len(group)>1:
                    rows.append((v["seed"],np.array(group,dtype=float)))
    return rows,cost


def calibrate(rows,columns):
    # Fit relative utilities on other openings. Avoid learning opening identity.
    ids=np.array([i for i,a in rows for _ in a])
    mat=np.vstack([a-a.mean(axis=0) for _,a in rows])
    x=np.clip(mat[:,columns]-mat[:,4:5],-100,100)
    y=np.clip(mat[:,-1]-mat[:,4],-100,100)
    out=mat[:,4].copy()
    for i in np.unique(ids):
        test=ids==i
        train=x[~test]
        w=np.linalg.solve(train.T@train+10000*np.eye(len(columns)),train.T@y[~test])
        out[test]+=x[test]@w
    return np.split(out,np.cumsum([len(a) for _,a in rows])[:-1])


def report(rows,cost):
    methods={name:[a[:,col] for _,a in rows] for name,col in
             (("parent",0),("base",4),("extra",5))}
    methods["trajectory"]=calibrate(rows,[1,2,3])
    methods["combined"]=calibrate(rows,[0,1,2,3])
    seeds=sorted(set(i for i,a in rows))
    ids=np.random.default_rng(927).integers(len(seeds),size=(10000,len(seeds)))
    scores={}
    for k,values in methods.items():
        byseed=defaultdict(list)
        for (i,a),s in zip(rows,values,strict=True):
            y=a[:,-1]
            byseed[i].append(y.max()-y[np.argmax(s)])
        scores[k]=np.array([np.mean(byseed[i]) for i in seeds])
    out=dict(parent_nodes=cost,groups=len(rows),seeds=len(seeds),methods={})
    for k,s in scores.items():
        out["methods"][k]=dict(regret=round(s.mean(),5),**{
          "vs_"+other:np.quantile((s-scores[other])[ids].mean(axis=1),[.025,.975]).round(5).tolist()
          for other in ("base","extra")})
    return out


if __name__=="__main__":
    print(json.dumps(report(*load()),indent=2))
