"""Stronger control using the identical Stockfish PV ordering for all arms."""
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from time import perf_counter

import chess
import chess.engine

import rules
from experiment import BASE, open_engine
from frontier import Frontier
from race import decide, certify


def reconstruct(record):
    b = chess.Board()
    for m in record["history"]:
        b.push_uci(m)
    moves = [b.parse_uci(m) for m in record["moves"]]
    f = Frontier(b.turn)
    roots = f.actions(b, moves, 3)
    return b, moves, f, roots


def order(f, b, moves, e):
    # Save only permutations. Collapsed one-child nodes need no ordering.
    orders, nodes = {}, 0
    for move in moves:
        b.push(move)
        replies = list(b.legal_moves)
        for reply in [None, *replies]:
            if reply is not None:
                b.push(reply)
            depth = 2 if reply is None else 1
            i = f.index[rules.key(b, depth, f.root)]
            n = f.graph[i]
            if b.legal_moves.count() >= 2 and n.children and i not in orders:
                info = e.analyse(b, chess.engine.Limit(depth=4), game=object())
                nodes += info["nodes"]
                b.push(info["pv"][0])
                c = f.index[rules.key(b, depth-1, f.root)]
                b.pop()
                assert c in n.children
                orders[i] = c
            if reply is not None:
                b.pop()
        b.pop()
    return orders, nodes


def apply_order(f, orders):
    for i, c in orders.items():
        n = f.graph[i]
        cs = list(n.children)
        cs.remove(c)
        f.graph[i] = replace(n, children=(c,*cs))


def strong(row):
    if "skipped" in row:
        return row
    b, moves, f, roots = reconstruct(row)
    labels = {int(k):v for k,v in row["labels"].items()}
    result = dict(seed=row["seed"])
    with open_engine(BASE) as e:
        t = perf_counter()
        orders, overhead = order(f, b, moves, e)
        result.update(order_ms=round(1000*(perf_counter()-t), 3), order_nodes=overhead, orders=orders)
        apply_order(f, orders)
        new = {}
        def leaf(i):
            if i not in labels:
                start = perf_counter()
                info = e.analyse(f.leaves[i], chess.engine.Limit(depth=row["depth"]), game=object())
                assert info["depth"] >= row["depth"] and not info.get("lowerbound") and not info.get("upperbound")
                v = info["score"].pov(f.root).score(mate_score=29999)
                new[i] = labels[i] = [v, info["nodes"], round(1000*(perf_counter()-start),4)]
            return labels[i][0]
        for mode in ("ab", "dual", "race"):
            d = decide(f, roots, leaf, mode)
            certify(f, roots, d, {"seed": row["seed"]})
            result[mode] = dict(winner=d.winner, probes=len(d.paid),
                                nodes=overhead+sum(labels[i][1] for i in d.paid))
        result["new"] = new
    return result


if __name__ == "__main__":
    import sys
    with ProcessPoolExecutor(3) as pool:
        for result in pool.map(strong, map(json.loads, sys.stdin)):
            print(json.dumps(result, separators=(",", ":")), flush=True)
