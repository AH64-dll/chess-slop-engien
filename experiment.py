"""Reproducible synthetic pilot. Never use these positions for confirmation."""
import argparse
import json
import random
from pathlib import Path

import chess
import chess.engine

BASE = ".work/stockfish"
CANDIDATE = ".work/relational"


def position(seed):
    rng = random.Random(seed)
    b = chess.Board()
    for _ in range(rng.randrange(6, 85)):
        moves = list(b.legal_moves)
        if b.is_game_over():
            break
        weights = [1 + 5*b.is_capture(m) + 2*b.gives_check(m) +
                   2*(m.to_square in chess.SquareSet(chess.BB_CENTER)) for m in moves]
        b.push(rng.choices(moves, weights)[0])
    return b


def open_engine(path):
    e = chess.engine.SimpleEngine.popen_uci(path)
    e.configure({"Hash": 8, "Threads": 1})
    return e


def cp(info):
    return info["score"].relative.score()


def label(e, b):
    if b.is_game_over() or b.legal_moves.count() < 4:
        return
    top = e.analyse(b, chess.engine.Limit(depth=4), multipv=4, game=object())
    if len(top) != 4 or any(cp(t) is None or "pv" not in t for t in top):
        return
    moves = [t["pv"][0] for t in top]
    deep = [e.analyse(b, chess.engine.Limit(nodes=4096), root_moves=[m], game=object())
            for m in moves]
    if any(cp(t) is None or "upperbound" in t or "lowerbound" in t for t in deep):
        return
    return dict(fen=b.fen(), moves=[m.uci() for m in moves],
                short=list(map(cp, top)), long=list(map(cp, deep)),
                nodes=[t["nodes"] for t in deep])


def collect(path):
    with open_engine(BASE) as e, open(path, "x") as f:
        seen = set()
        for seed in range(640):
            b = position(seed)
            if b.fen() in seen:
                continue
            seen.add(b.fen())
            row = label(e, b)
            if row:
                print(json.dumps(dict(seed=seed, **row)), file=f, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    collect(parser.parse_args().output)
