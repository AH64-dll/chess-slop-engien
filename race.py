"""Exact two-action comparison by pooling the opponent's replies.

For A = min(rows_A), B = min(rows_B), a minimizer of their union
identifies a weak loser. The other action is safe even on equality.
Rows contain maximizing continuations. Each row's running maximum is
a lower bound, so the smallest completed row can stop the search once
it is no greater than all the remaining lower bounds.
"""
from dataclasses import dataclass
from heapq import heappop, heappush

from dominance import INF, Node, compare, certificate, verify


@dataclass
class Decision:
    winner: int  # index into roots
    paid: dict
    visits: int


def rows(graph, roots):
    """Collect max rows, preserving single-child collapses and claim actions."""
    out = []
    for side, root in enumerate(roots):
        n = graph[root]
        for i in n.children if n.op == "min" else (root,):
            child = graph[i]
            # A depth-zero optional draw claim can itself be a min gate.
            # Leave the gate intact and use the recursive evaluator below.
            out.append((side, child.children if child.op == "max" else (i,)))
    return out


def decide(f, roots, evaluate, mode, order=None):
    """Pay once per distinct evaluator call. Independent caches per policy."""
    paid = {}
    visits = 0
    graph = f.graph
    def visit(i, alpha=-INF-1, beta=INF+1):
        nonlocal visits
        visits += 1
        n = graph[i]
        if i in f.leaves:
            if i not in paid:
                v = evaluate(i)
                if type(v) is not int or not -INF <= v <= INF:
                    raise ValueError("invalid evaluator output")
                paid[i] = v
            return paid[i]
        if n.op == "leaf":
            return n.lo
        maximize = n.op == "max"
        v = -INF if maximize else INF
        for c in n.children:
            x = visit(c, alpha, beta)
            if maximize:
                v = max(v, x)
                alpha = max(alpha, v)
            else:
                v = min(v, x)
                beta = min(beta, v)
            if alpha >= beta:
                break
        return v

    if mode == "ab":
        a = visit(roots[0])
        b = visit(roots[1], a)
        return Decision(int(b > a), paid, visits)

    # Start with replies to the predicted weaker root action.
    pool = rows(graph, roots[::-1])
    if order is not None:
        pool = [(side, tuple(sorted(cs, key=order))) for side, cs in pool]
    if mode == "dual":
        best, loser = INF+1, None
        for side, cs in pool:
            value = -INF
            for c in cs:
                value = max(value, visit(c, value, best))
                if value >= best:
                    break
            if value < best:
                best, loser = value, side
        return Decision(loser, paid, visits)  # reversed pool maps loser to original winner
    if mode != "race":
        raise ValueError(mode)
    # Complete rows first on equal bounds. Tie-break others in move order.
    queue = [(-INF, 1, j, 0) for j in range(len(pool))]
    while queue:
        bound, pending, j, offset = heappop(queue)
        side, cs = pool[j]
        if not pending or bound == INF:
            return Decision(side, paid, visits)
        bound = max(bound, visit(cs[offset]))
        offset += 1
        heappush(queue, (bound, int(offset < len(cs)), j, offset))
    raise ValueError("no legal actions")


def certify(f, roots, decision, context):
    # Independently prove the selected action using only the purchased values.
    graph = f.graph.copy()
    for i, value in decision.paid.items():
        graph[i] = Node.fixed(value)
    a, b = roots[decision.winner], roots[1-decision.winner]
    r = compare(graph, a, b, limit=0)
    if r.winner != a:
        raise AssertionError("insufficient evidence for winner")
    doc = certificate(graph, a, b, r, context)
    if not verify(doc):
        raise AssertionError("failed independent replay")
    return doc
