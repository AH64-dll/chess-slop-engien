"""Measure the gap between a cold-leaf model and a live selective engine."""
import json
import sys

import chess
import chess.engine

from experiment import BASE, open_engine


def check(e, row):
    if "skipped" in row:
        return {"seed": row["seed"], "skipped": row["skipped"]}
    b = chess.Board()
    for u in row["history"]:
        b.push_uci(u)
    moves = [b.parse_uci(m) for m in row["moves"]]
    def search(limit, allowed):
        last = None
        with e.analysis(b, limit, game=object(), root_moves=allowed) as stream:
            for info in stream:
                if ("pv" in info and "score" in info
                        and not info.get("lowerbound") and not info.get("upperbound")):
                    last = dict(index=moves.index(info["pv"][0]), depth=info["depth"],
                                cp=info["score"].relative.score(mate_score=29999))
            last["nodes"] = stream.info["nodes"]
        return last
    depth = search(chess.engine.Limit(depth=9), moves)
    equal = search(chess.engine.Limit(nodes=row["race"]["nodes"]), moves)
    ref = [search(chess.engine.Limit(nodes=500000), [m]) for m in moves]
    return dict(seed=row["seed"], depth=depth, equal=equal, ref=ref)


if __name__ == "__main__":
    with open_engine(BASE) as engine:
        for row in map(json.loads, sys.stdin):
            print(json.dumps(check(engine, row)), flush=True)
