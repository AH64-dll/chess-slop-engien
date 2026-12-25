"""Lazy comparator. Defer the first shared evaluation touched by alpha-beta.

Pay for at most two endpoint searches and a fallback. Across passes retain
only actual static leaf evaluations. No speculative bounds survive a pass.
"""
import json
from pathlib import Path
from time import perf_counter

import chess

from dominance import INF, Node, active, bounds, compare, certificate, verify
from experiment import position
from frontier import Frontier, material, Limit


def lazy(f, roots, policy):
    shared = set()
    if policy != "ordinary":
        lo, hi = bounds(f.graph, {})
        shared = active(f.graph, roots[0], lo, hi).keys() & active(f.graph, roots[1], lo, hi).keys()
    defer = None
    paid = {}
    visits = 0

    def search(ends):
        # Different scalar pessimism on each side precludes cross-arm TT
        # reuse. Exact evaluations can always be reused.
        tt = {}

        def visit(i, alpha, beta, end):
            nonlocal defer, visits
            visits += 1
            if i in tt:
                return tt[i]
            n = f.graph[i]
            if i in f.leaves:
                if end is not None and defer is None and i in shared:
                    defer = i
                if end is not None and i == defer:
                    return end
                if i not in paid:
                    paid[i] = material(f.leaves[i], f.root)
                return paid[i]
            if n.op == "leaf":
                return n.lo
            a, b = alpha, beta
            v = -INF if n.op == "max" else INF
            for c in n.children:
                score = visit(c, a, b, end)
                if n.op == "max":
                    v = max(v, score)
                    a = max(a, v)
                else:
                    v = min(v, score)
                    b = min(b, v)
                if a >= b:
                    break
            if alpha < v < beta:
                tt[i] = v
            return v

        x = visit(roots[0], -INF-1, INF+1, ends[0])
        if ends[0] != ends[1]:
            tt.clear()
        y = visit(roots[1], x, INF+1, ends[1])
        return int(y > x)

    if policy == "ordinary":
        winner = search((None, None))
    elif policy == "scalar":
        winner = search((-INF, INF))
        if defer is not None and winner:
            winner = search((None, None))
    elif policy == "paired":
        winner = search((-INF, -INF))
        if defer is not None and winner != search((INF, INF)):
            winner = search((None, None))
    else:
        raise ValueError(policy)
    return winner, paid, visits, defer


def evaluate(b, moves, depth):
    f = Frontier(b.turn)
    roots = f.actions(b, moves, depth)
    values, _ = f.oracle(roots, False)
    data = {}
    for policy in ("ordinary", "scalar", "paired"):
        start = perf_counter()
        w, paid, visits, deferred = lazy(f, roots, policy)
        data[policy] = dict(probes=len(paid), visits=visits,
                            ms=round(1000*(perf_counter()-start), 3))
        assert values[w] == max(values)
    data["touched"] = deferred is not None
    data["avoided"] = deferred is not None and deferred not in paid
    # Reconstruct the exact evidence actually purchased by the lazy search.
    graph = f.graph.copy()
    for i, value in paid.items():
        graph[i] = Node.fixed(value)
    result = compare(graph, roots[w], roots[1-w], limit=1, preferred=deferred)
    assert result.winner == roots[w]
    doc = certificate(graph, roots[w], roots[1-w], result,
                      dict(start=b.root().fen(), history=[m.uci() for m in b.move_stack],
                           moves=[m.uci() for m in moves], depth=depth,
                           evaluator="material-v1"))
    assert verify(doc)
    data["symbolic"] = bool(result.tracked)
    return data, doc


if __name__ == "__main__":
    saved = False
    for line in Path("evidence/pilot.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["seed"] < 320:
            continue
        b = position(row["seed"])
        moves = list(map(chess.Move.from_uci, row["moves"][:2]))
        try:
            data, doc = evaluate(b, moves, 3)
            print(json.dumps(dict(seed=row["seed"], **data)), flush=True)
            if data["symbolic"] and not saved:
                Path("evidence/proof.json").write_text(json.dumps(doc)+"\n")
                saved = True
        except Limit:
            print(json.dumps(dict(seed=row["seed"], limit=True)), flush=True)
