"""Exact comparisons on finite min/max DAGs. IDs are topological indices."""
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import product

INF = 30000


@dataclass(frozen=True)
class Node:
    op: str = "leaf"
    children: tuple = ()
    lo: int = -INF
    hi: int = INF

    @classmethod
    def fixed(cls, value):
        return cls(lo=value, hi=value)


def validate(graph, a, b):
    if not (0 <= a < len(graph) and 0 <= b < len(graph)):
        raise ValueError("missing action")
    if len(graph) > 4096 or sum(len(n.children) for n in graph) > 32768:
        raise ValueError("graph limit")
    for i, n in enumerate(graph):
        if n.op == "leaf":
            if (n.children or type(n.lo) is not int or type(n.hi) is not int
                    or not -INF <= n.lo <= n.hi <= INF):
                raise ValueError("invalid leaf")
        elif (n.op not in ("max", "min") or not n.children
              or any(type(c) is not int or not 0 <= c < i for c in n.children)):
            raise ValueError("expected topologically ordered min/max")


def bounds(graph, fixed):
    low, high = [], []
    for i, n in enumerate(graph):
        if n.op == "leaf":
            low.append(fixed.get(i, n.lo))
            high.append(fixed.get(i, n.hi))
        else:
            f = max if n.op == "max" else min
            low.append(f(low[c] for c in n.children))
            high.append(f(high[c] for c in n.children))
    return low, high


def active(graph, root, low, high):
    paths = Counter({root: 1})
    leaves = Counter()
    for i in range(root, -1, -1):
        if i not in paths or low[i] == high[i]:
            continue
        n = graph[i]
        if n.op == "leaf":
            leaves[i] = paths[i]
        for c in n.children:
            if low[c] < high[i] and high[c] > low[i]:
                paths[c] += paths[i]
    return leaves


def trace(graph, root, scores):
    todo, seen, leaves = [root], set(), set()
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        seen.add(i)
        n = graph[i]
        if n.op == "leaf" and n.lo != n.hi:
            leaves.add(i)
        todo.extend(c for c in n.children if scores[c] == scores[i])
    return leaves


@dataclass(frozen=True)
class Result:
    winner: int | None
    tracked: tuple
    corners: tuple
    next_leaf: int | None
    joins: int


def compare(graph, a, b, limit=6, costs=None, preferred=None):
    """Return one weak winner, or a frontier to resolve. Never eliminate both."""
    validate(graph, a, b)
    if limit not in range(7):
        raise ValueError("expected 0..6 variables")
    costs = costs or {}
    lo, hi = bounds(graph, {})
    left, right = active(graph, a, lo, hi), active(graph, b, lo, hi)
    shared = sorted(left.keys() & right.keys(),
                    key=lambda i: (i != preferred, -left[i]*right[i], costs.get(i, 1), i))
    k = min(limit, len(shared))
    for size in sorted({0, k, *(s for s in (1, 2, 4) if s < k)}):
        ids = tuple(shared[:size])
        corners, votes = [], Counter()
        for values in product(*[(graph[i].lo, graph[i].hi) for i in ids]):
            l, h = bounds(graph, dict(zip(ids, values))) if size else (lo, hi)
            corners.append((l[a], h[b], l[b], h[a]))
            if size == k:
                witnesses = set()
                if l[a] < h[b]:
                    witnesses |= trace(graph, a, l) | trace(graph, b, h)
                if l[b] < h[a]:
                    witnesses |= trace(graph, b, l) | trace(graph, a, h)
                votes.update(witnesses)
        winner = (a if all(x >= y for x, y, _, _ in corners) else
                  b if all(x >= y for _, _, x, y in corners) else None)
        if winner is not None:
            return Result(winner, ids, tuple(corners), None, len(shared))
    # A corner can be decided by constants even when a different corner
    # reverses the decision. Resolve a tracked dependency in that case.
    if not votes:
        votes.update(ids)
    next_id = min(votes, key=lambda i: (-votes[i]/costs.get(i, 1), i), default=None)
    return Result(None, ids, tuple(corners), next_id, len(shared))


def certificate(graph, a, b, result, context):
    if result.winner is None:
        raise ValueError("inconclusive")
    return dict(context=context, actions=[a, b], graph=[asdict(n) for n in graph],
                result=asdict(result))


def verify(doc):
    """Independent replay of the algebra only. Chess provenance is external."""
    graph = [Node(**n) for n in doc["graph"]]
    a, b = doc["actions"]
    validate(graph, a, b)
    r = doc["result"]
    ids = r["tracked"]
    if (len(ids) > 6 or len(set(ids)) != len(ids) or r["winner"] not in (a, b)
            or any(not 0 <= i < len(graph) or graph[i].op != "leaf" for i in ids)
            or len(r["corners"]) != 1 << len(ids)):
        return False
    for mask, row in enumerate(r["corners"]):
        fixed = {i: (graph[i].hi if mask >> j & 1 else graph[i].lo)
                 for j, i in enumerate(reversed(ids))}
        def evaluate(upper):
            scores = []
            for i, n in enumerate(graph):
                if n.op == "leaf":
                    v = fixed.get(i, n.hi if upper else n.lo)
                else:
                    v = sorted(scores[c] for c in n.children)[-1 if n.op == "max" else 0]
                scores.append(v)
            return scores
        low, high = evaluate(False), evaluate(True)
        if list(row) != [low[a], high[b], low[b], high[a]]:
            return False
        if (low[a] < high[b] if r["winner"] == a else low[b] < high[a]):
            return False
    return True
