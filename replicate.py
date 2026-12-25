"""Fixed 64-pair replication. Freeze before starting any games."""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import random
import sys

import chess
import chess.engine
import chess.pgn
import numpy as np

from experiment import BASE, open_engine
from match import pair
from pool_study import POOL

BOOK = Path("evidence/replication.json")
GAMES = Path("evidence/replication.pgn")


def digest(path):
    with open(path,"rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def sample_openings(start, count):
    rows, seen = [], set()
    counts = [0,0]
    with open_engine(BASE) as sf:
        for seed in range(start,start+2000):
            rng = random.Random(seed)
            b = chess.Board()
            san = []
            for _ in range(10):
                if b.is_game_over():
                    break
                lines = sf.analyse(b,chess.engine.Limit(depth=4),multipv=4,game=object())
                move = rng.choice(lines)["pv"][0]
                san.append(b.san(move))
                b.push(move)
            identity = tuple(b.fen().split()[:4])
            if identity in seen or b.is_game_over(claim_draw=True):
                continue
            rating = sf.analyse(b,chess.engine.Limit(nodes=10000),game=object())
            score = abs(rating["score"].relative.score(mate_score=29999))
            if score <= 35:
                group = 0
            elif 65 <= score <= 150:
                group = 1
            else:
                continue
            if counts[group] == count:
                continue
            counts[group] += 1
            seen.add(identity)
            rows.append(dict(seed=seed, opening=" ".join(san), cp=score, group=group))
            if len(rows)==2*count:
                break
    assert counts == [count,count]
    return rows


def freeze():
    rows = sample_openings(12000,32)
    with BOOK.open("x") as f:
        json.dump(dict(binaries={p:digest(p) for p in (BASE,POOL)}, mode=1,
                       nodes=50000, openings=rows),f,indent=2)


def play(item):
    i,row,path = item
    return pair(i,pool_mode=1,opening=row["opening"],pool_path=path)


def target_screen(pair_scores):
    """Exploratory fixed-sample test of mean >= +100 logistic Elo.

    Assuming independent pairs, each nonnegative product has expectation
    at most one under the null by AM-GM, even for unequal pair means.
    Average five predetermined wagers before comparing with 1 / alpha.
    """
    target = 1 / (1 + 10 ** (-100/400))
    outcomes = np.asarray(pair_scores,dtype=float)
    if outcomes.ndim != 1 or not np.all((outcomes >= 0) & (outcomes <= 1)):
        raise ValueError("expected paired scores in [0,1]")
    return float(np.mean([np.prod(1 + fraction*(target-outcomes)/(1-target))
                          for fraction in (.1,.25,.5,.75,.9)]))


def report(rows):
    identities = set()
    points = []
    assert len(rows)==64
    with GAMES.open() as f:
        for i,row in enumerate(rows):
            b = chess.Board()
            for san in row["opening"].split():
                b.push_san(san)
            identity = tuple(b.fen().split()[:4])
            assert len(b.move_stack) == 10 and identity not in identities
            assert (row["group"]==0 and 0 <= row["cp"] <= 35) or (
                row["group"]==1 and 65 <= row["cp"] <= 150)
            identities.add(identity)
            scores = []
            for white in (True,False):
                g = chess.pgn.read_game(f)
                assert g and not g.errors and g.headers["Round"]==str(i+1)
                assert g.headers["White" if white else "Black"]=="Pool1"
                assert g.headers["Black" if white else "White"]=="sf19"
                assert list(g.mainline_moves())[:10]==b.move_stack
                end = g.end().board()
                assert end.result(claim_draw=True)==g.headers["Result"]
                assert end.outcome(claim_draw=True).termination.name==g.headers["Termination"]
                v = {"1-0":1,"0-1":0,"1/2-1/2":.5}[g.headers["Result"]]
                scores.append(v if white else 1-v)
            points.append(scores)
        assert chess.pgn.read_game(f) is None
    for group in (0,1,None):
        p = np.array([pair for row,pair in zip(rows,points) if group is None or row["group"]==group])
        assert len(p)==(64 if group is None else 32)
        rng = np.random.default_rng(302)
        if group is None:
            strata = [np.array([pair for row,pair in zip(rows,points) if row["group"]==k])
                      for k in (0,1)]
            boot = np.mean([rng.choice(a.mean(axis=1),(20000,len(a))).mean(axis=1)
                            for a in strata],axis=0)
            print("exploratory e-value against +100",target_screen(p.mean(axis=1)))
        else:
            boot = rng.choice(p.mean(axis=1),(20000,len(p))).mean(axis=1)
        print(group,[int((p==v).sum()) for v in (1,.5,0)],p.mean(),np.quantile(boot,[.025,.975]))


if __name__ == "__main__":
    if "--freeze" in sys.argv:
        freeze()
    meta = json.loads(BOOK.read_text())
    rows = meta["openings"]
    if "--play" in sys.argv:
        assert meta["mode"]==1 and meta["nodes"]==50000
        path = next((p for p in (POOL,POOL+"-frozen")
                     if Path(p).exists() and digest(p)==meta["binaries"][POOL]),None)
        assert path and digest(BASE)==meta["binaries"][BASE], "frozen binary mismatch"
        with GAMES.open("x") as f, ProcessPoolExecutor(4) as pool:
            for games in pool.map(play,[(i,r,path) for i,r in enumerate(rows)]):
                for g in games:
                    print(g,end="\n\n",file=f,flush=True)
    if "--play" in sys.argv or "--report" in sys.argv:
        report(rows)
