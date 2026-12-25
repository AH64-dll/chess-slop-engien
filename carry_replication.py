"""Frozen cross-turn policy versus fixed and position-independent node allocations."""
import json
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import numpy as np

from carry_match import BASE, CARRY, LOG, bootstrap, cpu, open_engine, turn
from replicate import digest, sample_openings, target_screen

MANIFEST = Path("evidence/transfer_book.json")
GAMES = Path("evidence/transfer.jsonl")
POLICIES = ("carry", "flat", "shuffle")


def freeze():
    # Use only earlier games to specify both controls. No replication outcomes.
    with LOG.open() as f:
        samples = [n for g in map(json.loads,f) if g["arm"]=="invest"
                   for move,n,trace in g["turns"] if trace]
    assert len(samples)==2617
    data = dict(openings=sample_openings(18000,16), samples=samples,
                hashes={p:digest(p) for p in (BASE,CARRY)},
                fixed=round(np.mean(samples)), credit=48000, cap=100000,
                baseline=50000, tick_hz=os.sysconf("SC_CLK_TCK"))
    with MANIFEST.open("x") as f:
        json.dump(data,f, separators=(",",":"))


def schedule(book, index, policy):
    if policy=="risk":
        while True:
            yield book["cap"]
    if policy=="shuffle":
        # The same exogenous sequence is used for both colors of each pair.
        rng=random.Random(44000+index)
        bag=book["samples"].copy()
        while True:
            rng.shuffle(bag)
            for n in bag:
                yield min(book["cap"],n)
    elif policy in ("flat","carry"):
        while True:
            yield book["fixed"] if policy=="flat" else book["cap"]
    else:
        raise ValueError(policy)


def task(job):
    i,policy,*manifest=job
    book=json.loads((manifest[0] if manifest else MANIFEST).read_text())
    native=policy in ("carry","risk")
    engine=".work/risk" if policy=="risk" else CARRY
    with open_engine(BASE) as sf, open_engine(engine if native else BASE) as contender:
        if native:
            contender.configure({"Carry":4 if policy=="risk" else 3,"CarryCredit":book["credit"],"CarryTrace":True})
        output=[]
        for color in (True,False):
            token=object()
            b=chess.Board()
            for san in book["openings"][i]["opening"].split():
                b.push_san(san)
            budgets=schedule(book,i,policy)
            moves=[]
            before=[cpu(e) for e in (contender,sf)]
            while not b.is_game_over(claim_draw=True):
                ours=b.turn==color
                budget=next(budgets) if ours else book["baseline"]
                move,n,t=turn(contender if ours else sf,b,token,budget)
                moves.append([move.uci(),budget,n,t])
                b.push(move)
            ticks=[cpu(e)-t for e,t in zip((contender,sf),before)]
            output.append(dict(index=i,policy=policy,white=color,ticks=ticks,
                               result=b.result(claim_draw=True),moves=moves))
    return output


def verify_game(book,g):
    i=g["index"]
    mode=g["policy"]
    budgets=schedule(book,i,mode)
    b=chess.Board()
    for san in book["openings"][i]["opening"].split():
        b.push_san(san)
    bank=0
    nodes=[0,0]
    moves=[0,0]
    for m,request,n,trace in g["moves"]:
        side=int(b.turn!=g["white"])
        assert request==(book["baseline"] if side else next(budgets))
        assert n>0 and not b.is_game_over(claim_draw=True)
        if not side and mode in ("carry","risk"):
            hit,reason,limit,balance=trace
            assert hit in (0,1) and reason in (0,1,4 if mode=="risk" else 2) and (reason!=2 or hit)
            credit=book["credit"]
            assert limit==min(request,max(1,bank+credit))
            bank=min(2*credit,bank+credit-n)
            assert bank==balance
        else:
            assert trace is None
        nodes[side]+=n
        moves[side]+=1
        move=chess.Move.from_uci(m)
        assert move in b.legal_moves
        b.push(move)
    assert b.result(claim_draw=True)==g["result"] and min(g["ticks"])>0
    point={"1-0":1,"1/2-1/2":.5,"0-1":0}[g["result"]]
    return [point if g["white"] else 1-point,*nodes,*g["ticks"],*moves]


def report(book,records,policies=POLICIES):
    groups=np.array([o["group"] for o in book["openings"]])
    assert np.bincount(groups).tolist()==[16,16]
    games={(g["policy"],g["index"],g["white"]):verify_game(book,g) for g in records}
    assert len(games)==len(records)==2*len(groups)*len(policies)
    boots={}
    means={}
    for policy in policies:
        raw=np.array([[games[policy,i,c] for c in (True,False)] for i in range(len(groups))])
        a=raw.sum(axis=1)
        a[:,0]/=2
        samples=bootstrap(a,groups)
        boots[policy]=samples
        means[policy]=a[:,0].mean()
        totals=a.sum(axis=0)
        print(policy, "WDL", [int((raw[:,:,0]==x).sum()) for x in (1,.5,0)],
              "score",means[policy],"score interval",np.quantile(samples[:,0],[.025,.975]),
              "nodes/turn",round(totals[1]/totals[5]),"ratios",totals[[1,3]]/totals[[2,4]],
              "ratio upper",np.quantile(samples[:,1:],.95,axis=0),
              "e-value against 100",target_screen(a[:,0]))
    first=policies[0]
    for p in policies[1:]:
        print(first,"minus",p,means[first]-means[p],
              np.quantile(boots[first][:,0]-boots[p][:,0],[.025,.975]))


if __name__=="__main__":
    if "--freeze" in sys.argv:
        freeze()
    book=json.loads(MANIFEST.read_text())
    if "--play" in sys.argv:
        assert all(digest(p)==h for p,h in book["hashes"].items())
        jobs=[(i,p) for i in range(len(book["openings"])) for p in POLICIES]
        with GAMES.open("x") as f, ProcessPoolExecutor(5) as pool:
            for pair in pool.map(task,jobs):
                for row in pair:
                    print(json.dumps(row,separators=(",",":")), file=f,flush=True)
    with GAMES.open() as f:
        report(book,list(map(json.loads,f)))
