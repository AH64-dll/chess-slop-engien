import json
import chess
import numpy as np
from local_report import folds, kernel, patch, cases, DATA, BOOK
from view_report import calibrate, load, report


def test_join_purged():
    paths=[("a","x"),("a","y"),("b","x"),("b","z")]
    for train,test in folds(paths,["join","p","join","q"]):
        assert train.sum()==1 and test.sum()==2
        assert not train[0] and not train[2]


def test_intercept_and_no_target_leak():
    k=np.eye(4)
    train=np.array([True,True,False,False])
    out=patch(k,train,~train,np.array([12,12,np.nan,np.nan]))
    np.testing.assert_allclose(out,[12,12])


def test_kernel():
    root=chess.Board()
    boards=[root.copy() for _ in range(3)]
    for b,m in zip(boards,["e2e4","e2e3","g1f3"]):
        b.push_uci(m)
    np.testing.assert_equal(kernel(root,boards),[[2,1,0],[1,2,0],[0,0,2]])
    assert np.linalg.eigvalsh(kernel(root,boards,True)).min()>=-1e-9


def test_anchor_exclusion():
    rows,_=load()
    pred=calibrate(rows,[0,1,2,3])
    for i,a in rows:
        if i==rows[0][0]:
            a[:,-1]*=-1
    new=calibrate(rows,[0,1,2,3])
    for (i,_),p,q in zip(rows,pred,new):
        if i==rows[0][0]:
            np.testing.assert_allclose(p,q)


def test_views_replay():
    rows,cost=load()
    assert report(rows,cost)==json.loads(DATA.with_name("view_report.json").read_text())
    anchors=json.loads(BOOK.read_text())["anchors"]
    with DATA.open() as f:
        results=[cases(a,d) for a,d in zip(anchors,map(json.loads,f),strict=True)]
    assert len(results)==64 and sum(a["n"] for a in results)==4076
    for a in results:
        assert a["stats"]["shift"][1:]==a["stats"]["base"][1:]
