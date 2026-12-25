"""Pilot with fixed cold Stockfish continuations and independent cache accounting."""
from concurrent.futures import ProcessPoolExecutor
import json
import random
from time import perf_counter

import chess
import chess.engine

from experiment import BASE, open_engine
from frontier import Frontier, Limit
from race import decide, certify


def sample(e, seed):
    rng = random.Random(seed)
    b = chess.Board()
    for ply in range(12 + seed % 41):
        if b.is_game_over(claim_draw=True):
            return None
        lines = e.analyse(b, chess.engine.Limit(depth=5), game=object(),
                          multipv=3 if ply < 10 else 1)
        b.push(rng.choice(lines)["pv"][0])
    if b.legal_moves.count() < 2 or b.is_game_over(claim_draw=True):
        return None
    lines = e.analyse(b, chess.engine.Limit(depth=7), multipv=2, game=object())
    return b, [r["pv"][0] for r in lines]


def trial(args):
    seed, depth = args
    record = dict(seed=seed, depth=depth)
    with open_engine(BASE) as e:
        sample_pair = sample(e, seed)
        if sample_pair is None:
            return dict(**record, skipped="terminal/forced")
        board, moves = sample_pair
        record.update(history=[m.uci() for m in board.move_stack],
                      moves=[m.uci() for m in moves])
        f = Frontier(board.turn)
        start = perf_counter()
        try:
            roots = f.actions(board, moves, 3)
        except Limit:
            return dict(**record, skipped="graph limit")
        record["build_ms"] = round(1000*(perf_counter()-start), 3)
        # Union cache only saves experimental runtime. Each policy is charged
        # the full measured work for every cold leaf it would have bought.
        labels = {}
        def leaf(i):
            if i not in labels:
                t = perf_counter()
                info = e.analyse(f.leaves[i], chess.engine.Limit(depth=depth), game=object())
                dt = (perf_counter()-t)*1000
                if info["depth"] < depth or info.get("upperbound") or info.get("lowerbound"):
                    raise ValueError("incomplete label")
                v = info["score"].pov(f.root).score(mate_score=29999)
                labels[i] = [v, info["nodes"], round(dt, 4)]
            return labels[i][0]

        modes = ["ab", "dual", "race"]
        random.Random(seed+109).shuffle(modes)
        for mode in modes:
            d = decide(f, roots, leaf, mode)
            certify(f, roots, d, dict(seed=seed, evaluator="frozen-cp"))
            record[mode] = dict(winner=d.winner, probes=len(d.paid),
                                nodes=sum(labels[i][1] for i in d.paid),
                                leaf_ms=round(sum(labels[i][2] for i in d.paid), 3),
                                visits=d.visits)
        record["labels"] = labels
    return record


if __name__ == "__main__":
    with ProcessPoolExecutor(3) as pool:
        for result in pool.map(trial, [(s, 6) for s in range(3000, 3096)]):
            print(json.dumps(result, separators=(",", ":")), flush=True)
