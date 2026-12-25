"""Matched schedules for challenger-first, incumbent-first and cache-only."""
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from statistics import mean
import numpy as np
import chess.pgn
from match import OPENINGS, pair


def task(item):
    index, mode = item
    return mode, pair(index, pool_mode=mode)


def report():
    outcomes, paths = {}, {}
    for mode in (1,2,3):
        paths[mode] = []
        scores = []
        with open(f"evidence/pool{mode}.pgn") as f:
            for index, opening in enumerate(OPENINGS):
                b = chess.Board()
                for san in opening.split():
                    b.push_san(san)
                for color in (chess.WHITE, chess.BLACK):
                    g = chess.pgn.read_game(f)
                    assert g and not g.errors and g.headers["Round"] == str(index+1)
                    assert g.headers["White" if color else "Black"] == f"Pool{mode}"
                    assert g.headers["Black" if color else "White"] == "sf19"
                    assert list(g.mainline_moves())[:len(b.move_stack)] == b.move_stack
                    paths[mode].append(tuple(g.mainline_moves()))
                    result = g.end().board().result(claim_draw=True)
                    assert result == g.headers["Result"]
                    score = {"1-0":1,"0-1":0,"1/2-1/2":0.5}[result]
                    scores.append(score if color else 1-score)
            assert chess.pgn.read_game(f) is None
        outcomes[mode] = np.array(scores)
        by_pair = outcomes[mode].reshape(-1,2).mean(axis=1)
        draw = np.random.default_rng(20261216).choice(by_pair,(20000,len(by_pair))).mean(axis=1)
        print(mode,[scores.count(s) for s in (1,.5,0)],mean(scores),np.quantile(draw,[.025,.975]))
    print("challenger-first vs cache-only",sum(a!=b for a,b in zip(paths[1],paths[3])),
          "different games", np.count_nonzero(outcomes[1] != outcomes[3]),"different outcomes")


if __name__ == "__main__":
    import sys
    if "--report" not in sys.argv:
        with ExitStack() as stack, ProcessPoolExecutor(4) as pool:
            files = {m:stack.enter_context(open(f"evidence/pool{m}.pgn","w")) for m in (1,2,3)}
            for m, games in pool.map(task, [(i,m) for i in range(len(OPENINGS)) for m in (1,2,3)]):
                for game in games:
                    print(game, end="\n\n", file=files[m], flush=True)
    report()
