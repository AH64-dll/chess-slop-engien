import itertools
import json
import random

import pytest

from dominance import Node, compare, certificate, verify


def test_example_and_replay():
    g = [Node(lo=-100, hi=100), Node.fixed(70), Node.fixed(40),
         Node("min", (0, 1)), Node("min", (0, 2))]
    assert compare(g, 3, 4, 0).winner is None
    r = compare(g, 3, 4)
    assert r.winner == 3 and r.tracked == (0,)
    doc = json.loads(json.dumps(certificate(g, 3, 4, r, "example")))
    assert verify(doc)
    doc["result"]["corners"][0][1] += 1
    assert not verify(doc)
    g.append(Node())
    g.append(Node("min", (3, 5)))
    assert compare(g, 6, 4).winner is None


def test_seven_and_ties():
    for k in range(1, 8):
        g = [Node()]*k + [Node("max", tuple(range(k)))]*2
        result = compare(g, k, k+1)
        assert result.winner == (k if k <= 6 else None)
        if k <= 6:
            assert verify(certificate(g, k, k+1, result, {}))


@pytest.mark.parametrize("bad", [Node("negate", (0,)), Node("min", (1,)),
                                 Node("max"), Node(lo=2, hi=1), Node.fixed(32768)])
def test_invalid(bad):
    with pytest.raises(ValueError):
        compare([Node(), bad], 0, 1)


def test_random_oracle():
    rng = random.Random(738)
    for _ in range(3000):
        n = rng.randint(1, 4)
        g = [Node(lo=-1, hi=1)]*n + [Node.fixed(i) for i in (-1, 0, 1)]
        for _ in range(rng.randint(2, 10)):
            g.append(Node(rng.choice(("min", "max")),
                          tuple(rng.choices(range(len(g)), k=rng.randint(2, 4)))))
        a, b = len(g)-2, len(g)-1
        result = compare(g, a, b)
        possible = {a, b}
        for vals in itertools.product((-1, 0, 1), repeat=n):
            scores = [*vals, -1, 0, 1]
            for op in g[n+3:]:
                f = max if op.op == "max" else min
                scores.append(f(map(scores.__getitem__, op.children)))
            if scores[a] != scores[b]:
                possible.discard(a if scores[a] < scores[b] else b)
        if possible:
            assert result.winner in possible
            assert verify(certificate(g, a, b, result, {}))
        else:
            assert result.winner is None and result.next_leaf is not None
