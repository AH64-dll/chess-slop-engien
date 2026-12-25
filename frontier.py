"""Three/four-ply chess laboratory. Never exports bounds to Stockfish."""
from dataclasses import dataclass, field
import json
import time

import chess

import rules
from dominance import INF, Node, compare, certificate, verify


def material(b, color):
    weights = (100, 320, 330, 500, 900)
    return sum(w * (len(b.pieces(p, color)) - len(b.pieces(p, not color)))
               for p, w in enumerate(weights, 1))


class Limit(Exception):
    pass


@dataclass
class Frontier:
    root: bool
    graph: list = field(default_factory=list)
    index: dict = field(default_factory=dict)
    leaves: dict = field(default_factory=dict)
    edges: int = 0

    def add(self, node):
        self.edges += len(node.children)
        if len(self.graph) >= 4096 or self.edges > 32768:
            raise Limit
        self.graph.append(node)
        return len(self.graph)-1

    def visit(self, b, depth):
        state = rules.key(b, depth, self.root)
        if state in self.index:
            return self.index[state]
        value = rules.terminal(b, self.root)
        if value is not None:
            i = self.add(Node.fixed(value))
        else:
            children = []
            if rules.claim(b):
                children.append(self.add(Node.fixed(0)))
            if depth:
                for m in sorted(b.legal_moves, key=b.is_capture, reverse=True):
                    b.push(m)
                    try:
                        children.append(self.visit(b, depth-1))
                    finally:
                        b.pop()
            else:
                leaf = self.add(Node())
                self.leaves[leaf] = b.copy(stack=False)
                children.append(leaf)
            op = "max" if b.turn == self.root else "min"
            i = children[0] if len(children) == 1 else self.add(Node(op, tuple(children)))
        self.index[state] = i
        return i

    def actions(self, b, moves, depth):
        if self.graph or b.chess960 or type(b) is not chess.Board:
            raise ValueError("use a fresh frontier and standard chess")
        if not 1 <= depth <= 4 or len(set(moves)) != 2 or len(moves) != 2:
            raise ValueError("two distinct moves and depth 1..4 required")
        if not b.is_valid() or b.turn != self.root or rules.terminal(b, self.root) is not None:
            raise ValueError("invalid root")
        roots = []
        for m in moves:
            if m not in b.legal_moves:
                raise ValueError("illegal move")
            b.push(m)
            try:
                roots.append(self.visit(b, depth-1))
            finally:
                b.pop()
        return roots

    def solve(self, roots, k, batch=1):
        graph = self.graph.copy()
        probes = 0
        while True:
            r = compare(graph, *roots, limit=k)
            if r.winner is not None:
                return graph, r, probes
            # Resolve the suggested witness first, then amortize recomputation
            # on non-shared frontiers in larger offline experiments.
            order = [r.next_leaf]
            if batch > 1:
                order += [i for i in self.leaves if i != r.next_leaf and
                          graph[i].lo != graph[i].hi and i not in r.tracked][:batch-1]
            for i in order:
                graph[i] = Node.fixed(material(self.leaves[i], self.root))
                probes += 1

    def oracle(self, roots, prune):
        # Fail-soft alpha-beta with an exact-only transposition table.
        tt, probes = {}, set()
        def visit(i, alpha, beta):
            if i in tt:
                return tt[i]
            n = self.graph[i]
            if i in self.leaves:
                probes.add(i)
                tt[i] = material(self.leaves[i], self.root)
                return tt[i]
            if n.op == "leaf":
                return n.lo
            a, b = alpha, beta
            maximize = n.op == "max"
            v = -INF if maximize else INF
            for c in n.children:
                x = visit(c, a, b)
                if maximize:
                    v, a = max(v, x), max(a, x)
                else:
                    v, b = min(v, x), min(b, x)
                if prune and a >= b:
                    break
            if not prune or alpha < v < beta:
                tt[i] = v
            return v
        x = visit(roots[0], -INF-1, INF+1)
        y = visit(roots[1], x if prune else -INF-1, INF+1)
        return (x, y), len(probes)


def study(b, moves, depth, batch=128):
    start = time.perf_counter()
    f = Frontier(b.turn)
    roots = f.actions(b, moves, depth)
    build = time.perf_counter()-start
    values, full = f.oracle(roots, False)
    ab, cut = f.oracle(roots, True)
    assert max(values) == max(ab) and (values[1] > values[0]) == (ab[1] > ab[0])
    initial = compare(f.graph, *roots)
    result = dict(depth=depth, vertices=len(f.graph), joins=initial.joins,
                  build_ms=round(1000*build, 2), full=full, ab=cut, values=values)
    for k in (0, 6):
        start = time.perf_counter()
        graph, r, count = f.solve(roots, k, batch)
        result[f"probes{k}"] = count
        result[f"ms{k}"] = round(1000*(time.perf_counter()-start), 2)
        assert values[roots.index(r.winner)] == max(values)
        context = dict(start=b.root().fen(), history=[m.uci() for m in b.move_stack],
                       moves=[m.uci() for m in moves], depth=depth, evaluator="material-v1")
        doc = certificate(graph, *roots, r, context)
        assert verify(doc)
    result["symbolic"] = len(r.tracked)
    return result, doc


def replay(doc):
    """Validate the serialized DAG and every supplied leaf against a legal rebuild."""
    context = doc["context"]
    if context["evaluator"] != "material-v1":
        return False
    b = chess.Board(context["start"])
    for uci in context["history"]:
        move = chess.Move.from_uci(uci)
        if move not in b.legal_moves:
            return False
        b.push(move)
    f = Frontier(b.turn)
    ids = f.actions(b, [chess.Move.from_uci(m) for m in context["moves"]], context["depth"])
    if sorted(ids) != sorted(doc["actions"]) or len(f.graph) != len(doc["graph"]):
        return False
    for i, (expected, row) in enumerate(zip(f.graph, doc["graph"])):
        node = Node(**dict(row, children=tuple(row["children"])))
        if expected != node:
            if i not in f.leaves or node != Node.fixed(material(f.leaves[i], f.root)):
                return False
    return verify(doc)


if __name__ == "__main__":
    from experiment import position
    from pathlib import Path
    for line in Path("evidence/pilot.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["seed"] < 320:
            continue
        b = position(row["seed"])
        moves = list(map(chess.Move.from_uci, row["moves"][:2]))
        try:
            data, doc = study(b, moves, 3)
            print(json.dumps(dict(seed=row["seed"], **data)), flush=True)
        except Limit:
            print(json.dumps(dict(seed=row["seed"], limit=True)), flush=True)
