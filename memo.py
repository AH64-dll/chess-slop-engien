"""Count redundant network calls after Stockfish's normal TT reuse."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import random
import sys
import time

import chess
import chess.engine
import numpy as np

from experiment import open_engine,BASE
from replicate import digest

MEMO=".work/memo"
DATA=Path("evidence/memo.jsonl")
BOOK=Path("evidence/memo_book.json")
MODES=("stock","off","cache","count")


def positions():
    with open("evidence/transfer_book.json") as f:
        book=json.load(f)
    with open("evidence/transfer.jsonl") as f:
        for g in map(json.loads,f):
            if g["policy"]!="flat" or not g["white"]:
                continue
            i=g["index"]
            b=chess.Board()
            for san in book["openings"][i]["opening"].split():
                b.push_san(san)
            moves=g["moves"]
            for j,(m,*_) in enumerate(moves):
                if j in (0,len(moves)//3,2*len(moves)//3):
                    yield dict(i=i,ply=j,history=[a.uci() for a in b.move_stack],
                               budget=1000000 if i%8==0 else 100000)
                b.push_uci(m)


def measure(e,b,n):
    trace=None
    start=time.monotonic_ns()
    with e.analysis(b,chess.engine.Limit(nodes=n),game=object()) as stream:
        for info in stream:
            if info.get("string","").startswith("memo "):
                trace=list(map(int,info["string"].split()[1:]))
        move=stream.wait().move
        elapsed=time.monotonic_ns()-start
        x=stream.info
        assert move in b.legal_moves
        return dict(trace=trace,wall=elapsed,ms=round(x["time"]*1000),
                    search=[x["nodes"],x["depth"],str(x["score"].relative),
                            move.uci(),[m.uci() for m in x["pv"]]])


def run():
    core=min(os.sched_getaffinity(0))
    book=dict(core=core,hashes={p:digest(p) for p in (MEMO,BASE)},cases=list(positions()))
    with BOOK.open("x") as f:
        json.dump(book,f,separators=(",",":"))
    with ExitStack() as stack, DATA.open("x") as out:
        engines={}
        for j,k in enumerate(MODES):
            e=stack.enter_context(open_engine(MEMO if j else BASE))
            if j:
                e.configure({"EvalMemo":j-1})
            # Set affinity for every engine thread, including the worker.
            for t in Path(f"/proc/{e.transport.get_pid()}/task").iterdir():
                os.sched_setaffinity(int(t.name),{core})
            measure(e,chess.Board(),50000)
            engines[k]=e
        rng=random.Random(571)
        for j,c in enumerate(book["cases"]):
            b=chess.Board()
            for m in c["history"]:
                b.push_uci(m)
            order=rng.sample(MODES,len(MODES))
            results={k:measure(engines[k],b,c["budget"]) for k in order}
            print(json.dumps(dict(j=j,results=results),separators=(",",":")),file=out,flush=True)


def verify(row):
    r=row["results"]
    assert set(r)==set(MODES)
    assert all(v["search"]==r["stock"]["search"] for v in r.values())
    assert r["stock"]["trace"] is None and r["off"]["trace"] is None
    calls,hits,unique=r["count"]["trace"]
    assert [calls,hits,0]==r["cache"]["trace"]
    assert 0<=hits<=calls-unique<=calls
    return [calls,hits,unique,*[r[k]["ms"] for k in MODES],*[r[k]["wall"] for k in MODES]]


def report():
    book=json.loads(BOOK.read_text())
    assert list(positions())==book["cases"]
    with DATA.open() as f:
        rows=list(map(json.loads,f))
    assert [r["j"] for r in rows]==list(range(len(book["cases"])))
    assert len(rows)==96
    all_cases=np.array([verify(r) for r in rows]).reshape(32,3,-1)
    for phase,a in zip(("start","third","two-thirds"),all_cases.transpose(1,0,2)):
        calls,hits,unique=a.sum(axis=0)[:3]
        print(phase,"repeats",1-unique/calls,"hits",hits/calls)
    # Resample whole game trajectories within budget strata.
    rng=np.random.default_rng(7761)
    times=all_cases[:,:,7:11].sum(axis=1)
    large=np.arange(32)%8==0
    boot=sum(times[rng.choice(group,(10000,len(group)))].sum(axis=1)
             for group in (np.flatnonzero(large),np.flatnonzero(~large)))
    for i in (0,1):
        print("wall cache /",MODES[i],times[:,2].sum()/times[:,i].sum(),
              np.quantile(boot[:,2]/boot[:,i],[.025,.975]))
    for n in (100000,1000000):
        samples=np.array([verify(r) for r,c in zip(rows,book["cases"]) if c["budget"]==n])
        calls,hits,unique,*t=samples.sum(axis=0)
        print(n,len(samples),calls,hits,unique,"hit fraction",hits/calls,"repeat fraction",
              1-unique/calls,"search ms",t[:4],"wall ratios",np.array(t[4:])/t[4])


if __name__=="__main__":
    if "--run" in sys.argv:
        run()
    report()
