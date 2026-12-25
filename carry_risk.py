"""Cross-fit the value of continuing a search on the pilot trajectories only.

The offline quota comparison ranks decision points using predictions, with
future work used only for budget accounting. It is not an online engine.
"""
from dataclasses import dataclass
import json

import chess
import numpy as np

from carry_audit import gain, read
from carry_trace import examples, prefix, qualifies


@dataclass(frozen=True)
class Observation:
    family: int
    ply: int
    x: tuple
    short: int
    full: int
    value: float
    consensus: bool


def features(b, part, hint, reply):
    """Available before choosing whether to keep searching."""
    last = part[-1]
    pv = last.pv[0]
    match = bool(hint and hint[0][1]==reply)
    same = bool(match and hint[0][2]==pv)
    prior = min(200,abs(last.cp-hint[2])) if match else 0
    recent = part[-5:]
    changes = sum(a.pv[0]!=c.pv[0] for a,c in zip(recent,recent[1:]))
    span = max(l.cp for l in recent)-min(l.cp for l in recent)
    move = b.parse_uci(pv)
    return (last.depth, min(400,abs(last.cp)), abs(last.cp)<50, abs(last.cp)>200,
            changes,min(span,200),match,same,prior,b.is_check(),b.is_capture(move),
            b.gives_check(move),b.legal_moves.count(),len(b.piece_map()),
            b.halfmove_clock>=8, min(last.nodes,20000)/2500)


def collect():
    rows,labels = read()
    for row in rows:
        b = chess.Board()
        for i,ply,actual,n,lines,prev,hint in examples([row]):
            for m in row["history"][len(b.move_stack):ply]:
                b.push_uci(m)
            part=lines[:prefix(lines,2500)]
            early=part[-1].pv[0]
            value=gain(labels[i]["values"].get(str(ply)),early,actual)
            assert 0 < part[-1].nodes <= n
            yield Observation(i//2,ply,features(b,part,hint,prev),part[-1].nodes,n,
                              value,qualifies(part,hint,prev,2500))


def fit(train_x,train_y):
    """Ridge logistic regression on the probability of losing >=5 WDL points."""
    mean=train_x.mean(axis=0)
    sd=np.maximum(train_x.std(axis=0),1e-6)
    def design(x):
        return np.column_stack([np.ones(len(x)),np.clip((x-mean)/sd,-5,5)])
    x=design(train_x)
    w=np.zeros(x.shape[1])
    mask=np.eye(len(w))*10.
    mask[0,0]=0
    for _ in range(20):
        p=1/(1+np.exp(-np.clip(x@w,-30,30)))
        matrix=(x.T*(p*(1-p)))@x + mask
        change=np.linalg.solve(matrix, x.T@(p-train_y)+mask@w)
        w-=change
        if np.max(np.abs(change))<1e-7:
            break
    return mean,sd,w


def predict(train_x,train_y,test_x):
    mean,sd,w=fit(train_x,train_y)
    logits=w[0]+np.clip((test_x-mean)/sd,-5,5)@w[1:]
    return 1/(1+np.exp(-np.clip(logits,-30,30)))


def export():
    data=list(collect())
    x=np.array([a.x for a in data],dtype=float)
    y=np.array([a.value>=.05 for a in data],dtype=float)
    mean,sd,w=fit(x,y)
    logits=w[0]+np.clip((x-mean)/sd,-5,5)@w[1:]
    with open("risk_model.h","w") as f:
        print("// Generated from the 32 pilot trajectories by carry_risk.py --export.",file=f)
        for name,values in (("RiskMean",mean),("RiskSd",sd),("RiskWeight",w)):
            print(f"constexpr double {name}[] = {{" + ", ".join(map(str,values)) + "};",file=f)
        print(f"constexpr double RiskCut = {np.quantile(logits,.57)};",file=f)


def crossfit(data):
    x=np.array([a.x for a in data],dtype=float)
    y=np.array([a.value>=.05 for a in data],dtype=float)
    families=np.array([a.family for a in data])
    risk=np.empty(len(data))
    for family in np.unique(families):
        test=families==family
        risk[test]=predict(x[~test],y[~test],x[test])
    return risk


def quota(data,values,target):
    # Within each held-out family, fund complete searches until the
    # resource allowance runs out. Do not transfer between test folds.
    full=np.array([a.full for a in data])
    short=np.array([a.short for a in data])
    keep=np.zeros(len(data),dtype=bool)
    families=np.array([a.family for a in data])
    for family in np.unique(families):
        ids=np.flatnonzero(families==family)
        left=int(target*full[ids].sum())-short[ids].sum()
        for i in ids[np.argsort(-values[ids],kind="stable")]:
            if full[i]-short[i]<=left:
                keep[i]=True
                left-=full[i]-short[i]
    return keep


def metrics(data,keep):
    cost=sum((a.full if k else a.short) for a,k in zip(data,keep))/sum(a.full for a in data)
    loss=np.array([a.value for a,k in zip(data,keep) if not k])
    return dict(cost=round(cost,5), stopped=len(loss), misses=int((loss>=.05).sum()),
                improved=int((loss<=-.05).sum()), net_loss=round(float(loss.sum()),5))


def study():
    data=list(collect())
    risk=crossfit(data)
    true=np.array([a.value for a in data])
    result={"consensus":metrics(data,[not a.consensus for a in data])}
    for fraction in (.5,.65):
        random_runs=[metrics(data,quota(data,np.random.default_rng(s).random(len(data)),fraction))
                     for s in range(100)]
        result[str(fraction)]={"model":metrics(data,quota(data,risk,fraction)),
           "random_mean":{k:round(float(np.mean([r[k] for r in random_runs])),5) for k in random_runs[0]},
           "hindsight":metrics(data,quota(data,true,fraction))}
    return result


if __name__=="__main__":
    import sys
    if "--export" in sys.argv:
        export()
    else:
        print(json.dumps(study(),indent=2))
