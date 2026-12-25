"""Leave out entire first moves and purge transpositions across the split."""
from collections import defaultdict
import json
import chess
import numpy as np
from local_eval import BOOK, DATA


def state(b):
    return tuple(b.fen().split()[:4])


def features(b,relations):
    pieces=b.piece_map()
    out={(sq,p.symbol()) for sq,p in pieces.items()}
    if relations:
        for src,p in pieces.items():
            for dst in b.attacks(src):
                if dst in pieces:
                    out.add((src,p.symbol(),dst,pieces[dst].symbol()))
    return out


def kernel(anchor,boards,relations=False):
    base=features(anchor,relations)
    vectors=[]
    columns={}
    for b in boards:
        delta=features(b,relations)^base
        vectors.append([columns.setdefault(k,len(columns)) for k in delta])
    x=np.zeros((len(boards),len(columns)))
    for row,ids in enumerate(vectors):
        x[row,ids]=1
    # A changed square always has the same sign relative to a fixed anchor.
    return x@x.T


def folds(paths,keys):
    for move in sorted(set(p[0] for p in paths)):
        test=np.array([p[0]==move for p in paths])
        blocked={k for t,k in zip(test,keys) if t}
        train=np.array([k not in blocked for k in keys])
        assert train.any() and not np.any(test & train)
        yield train,test


def patch(k,train,test,residual):
    y=np.clip(residual[train],-100,100)
    # Ridge regression with an unpenalized local intercept.
    gram=k[train][:,train]
    design=np.block([[gram+8*np.eye(len(y)),np.ones((len(y),1))],
                     [np.ones((1,len(y))),np.zeros((1,1))]])
    w=np.linalg.solve(design,np.r_[y,0])
    return w[-1]+k[test][:,train]@w[:-1]


def cases(anchor,record):
    assert record["seed"]==anchor["seed"]
    root=chess.Board()
    for m in anchor["moves"]:
        root.push_uci(m)
    assert root.turn==chess.WHITE
    paths,boards,observations=[],[],[]
    for path,*labels in record["rows"]:
        if any(v is None or v[0] is None for v in labels):
            continue
        b=root.copy()
        for m in path:
            b.push_uci(m)
        boards.append(b)
        paths.append(tuple(path))
        observations.append(labels)
    assert len(paths)==len(set(paths))
    values,nodes=np.array(observations,dtype=float).transpose(2,0,1)
    base,extra,target=values.T
    pred=dict(base=base,extra=extra)
    for key in ("shift","piece","relation","shuffle"):
        pred[key]=base.copy()
    residual=target-base
    keys=[state(b) for b in boards]
    simple=kernel(root,boards)
    rich=kernel(root,boards,True)
    rng=np.random.default_rng(anchor["seed"])
    costs=[]
    for train,test in folds(paths,keys):
        costs.append(nodes[train,2].sum()/nodes[test,0].sum())
        pred["shift"][test]+=np.mean(np.clip(residual[train],-100,100))
        pred["piece"][test]+=patch(simple,train,test,residual)
        pred["relation"][test]+=patch(rich,train,test,residual)
        shuffled=residual.copy()
        shuffled[train]=rng.permutation(residual[train])
        pred["shuffle"][test]+=patch(rich,train,test,shuffled)
    groups=defaultdict(list)
    for i,p in enumerate(paths):
        groups[p[:2]].append(i)
    groups=[g for g in groups.values() if len(g)>1]
    stats={}
    for name,s in pred.items():
        regret=[max(target[g])-target[g[np.argmax(s[g])]] for g in groups]
        stats[name]=[float(np.mean(abs(s-target))),float(np.mean(regret)),float(np.mean(np.array(regret)>=25))]
    return dict(seed=record["seed"],n=len(paths),groups=len(groups),stats=stats,
                nodes=nodes.sum(axis=0).tolist(),teacher_ratio=float(np.mean(costs)))


def report(rows):
    def array(k):
        return np.array([r["stats"][k] for r in rows])
    ids=np.random.default_rng(927).integers(len(rows),size=(10000,len(rows)))
    result={}
    for k in rows[0]["stats"]:
        diff=(array(k)-array("base"))[ids].mean(axis=1)
        result[k]=dict(mean=array(k).mean(axis=0).round(5).tolist(),
                       delta_interval=np.quantile(diff,[.025,.975],axis=0).round(5).tolist())
    return dict(positions=sum(r["n"] for r in rows),groups=sum(r["groups"] for r in rows),
                anchors=len(rows),nodes=np.sum([r["nodes"] for r in rows],axis=0).tolist(),
                teacher_ratio=np.mean([r["teacher_ratio"] for r in rows]),methods=result)


if __name__=="__main__":
    anchors=json.loads(BOOK.read_text())["anchors"]
    with DATA.open() as f:
        rows=[cases(a,r) for a,r in zip(anchors,map(json.loads,f),strict=True)]
    print(json.dumps(report(rows),indent=2))
