"""Fixed-node controls and cross-turn credit experiments on identical openings."""
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import chess
import chess.engine
import numpy as np

from experiment import open_engine, BASE
from replicate import digest, sample_openings

CARRY = ".work/carry"
BOOK = Path("evidence/carry_book.json")
LOG = Path("evidence/carry_match.jsonl")
# key -> (native mode, node credit per move, maximum per request)
ARMS = {"fixed":(0,23000,23000), "save":(2,23000,50000), "invest":(3,48000,100000)}


def cpu(engine):
    stat = Path(f"/proc/{engine.transport.get_pid()}/stat").read_text().rsplit(")",1)[1].split()
    return int(stat[11])+int(stat[12])


def turn(e,b,token,nodes):
    trace = None
    with e.analysis(b,chess.engine.Limit(nodes=nodes),game=token) as stream:
        for info in stream:
            if info.get("string","").startswith("carry "):
                trace = list(map(int,info["string"].split()[2::2]))
        move = stream.wait().move
        assert move in b.legal_moves
        return move,stream.info["nodes"],trace


def play(item):
    index,opening,arm = item
    mode,credit,maximum = ARMS[arm]
    records = []
    with open_engine(BASE) as sf, open_engine(CARRY if mode else BASE) as contender:
        if mode:
            contender.configure({"Carry":mode,"CarryCredit":credit,"CarryTrace":True})
        for color in [True,False]:
            game = object()
            b = chess.Board()
            for san in opening.split():
                b.push_san(san)
            turns = []
            before = [cpu(e) for e in (contender,sf)]
            while not b.is_game_over(claim_draw=True):
                ours = b.turn==color
                m,n,t = turn(contender if ours else sf,b,game,maximum if ours else 50000)
                assert bool(t)==bool(mode and ours)
                turns.append([m.uci(),n,t])
                b.push(m)
            ticks = [cpu(e)-v for e,v in zip((contender,sf),before)]
            records.append(dict(index=index,arm=arm,white=color,ticks=ticks,turns=turns,
                                result=b.result(claim_draw=True)))
    return records


def bootstrap(pairs, groups):
    """Draw openings, preserving both colors, arm pairing and group counts."""
    rng = np.random.default_rng(7215)
    indices = np.concatenate([rng.choice(ids,(20000,len(ids))) for ids in
                              (np.flatnonzero(groups==g) for g in (0,1)) if len(ids)],axis=1)
    samples = pairs[indices].sum(axis=1)
    return np.column_stack([samples[:,0]/len(pairs),samples[:,1]/samples[:,2],
                            samples[:,3]/samples[:,4]])


def report(book,records):
    assert len(records)==len(book["openings"])*2*len(ARMS)
    seen = set()
    groups = np.array([r["group"] for r in book["openings"]])
    results = {}
    for arm,(mode,credit,maximum) in ARMS.items():
        scores, cpu_ticks, nodes = [], np.zeros(2),np.zeros(2)
        pairs = np.zeros((len(groups),5))
        reasons,counts,hits = np.zeros(4,dtype=int),[0,0],0
        for r in records:
            if r["arm"]!=arm:
                continue
            key = arm,r["index"],r["white"]
            assert key not in seen
            seen.add(key)
            b = chess.Board()
            for san in book["openings"][r["index"]]["opening"].split():
                b.push_san(san)
            assert all(v>0 for v in r["ticks"])
            cpu_ticks += r["ticks"]
            pairs[r["index"],3:] += r["ticks"]
            bank = 0
            for move,n,t in r["turns"]:
                side = int(b.turn != r["white"])
                assert n>0
                nodes[side]+=n
                pairs[r["index"],1+side]+=n
                counts[side]+=1
                if not side and mode:
                    hit,reason,limit,balance = t
                    assert limit == min(maximum,max(1,bank+credit))
                    assert balance == min(2*credit,bank+credit-n), (key,bank,n,t)
                    bank = balance
                    reasons[reason]+=1
                    hits+=hit
                else:
                    assert t is None
                b.push_uci(move)
            assert b.result(claim_draw=True)==r["result"]
            score = {"1-0":1,"1/2-1/2":.5,"0-1":0}[r["result"]]
            scores.append(score if r["white"] else 1-score)
            pairs[r["index"],0]+=scores[-1]/2
        p = pairs[:,0]
        results[arm] = bootstrap(pairs,groups)
        interval = np.quantile(results[arm][:,0],[.025,.975])
        print("one-sided 95% resource upper bounds",np.quantile(results[arm][:,1:],.95,axis=0))
        print(arm, [scores.count(i) for i in [1,.5,0]], p.mean(), interval,
              "node ratio",nodes[0]/nodes[1],"CPU ratio",cpu_ticks[0]/cpu_ticks[1],
              "nodes per turn",nodes/counts,"reasons",reasons,"hits",hits)


    print("save minus fixed score interval",
          np.quantile(results["save"][:,0]-results["fixed"][:,0],[.025,.975]))


if __name__ == "__main__":
    if "--freeze" in sys.argv:
        openings = sample_openings(15000,12)
        with BOOK.open("x") as f:
            json.dump(dict(openings=openings,arms=ARMS,tick_hz=os.sysconf("SC_CLK_TCK"),
                           hashes={p:digest(p) for p in (CARRY,BASE)}),f,indent=2)
    book=json.loads(BOOK.read_text())
    assert {k:tuple(v) for k,v in book["arms"].items()}==ARMS
    if "--play" in sys.argv:
        assert all(digest(p)==v for p,v in book["hashes"].items())
        items=[(i,o["opening"],arm) for i,o in enumerate(book["openings"]) for arm in ARMS]
        with LOG.open("x") as f, ProcessPoolExecutor(4) as pool:
            for pair in pool.map(play,items):
                for r in pair:
                    print(json.dumps(r,separators=(",",":")),file=f,flush=True)
    if "--report" in sys.argv or "--play" in sys.argv:
        with LOG.open() as f:
            report(book,list(map(json.loads,f)))
