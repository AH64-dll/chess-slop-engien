import random
from types import SimpleNamespace

from dominance import Node
from race import decide, certify


def test_random_pooled_replies():
    rng = random.Random(483)
    for _ in range(2000):
        n = rng.randrange(1, 16)
        scores = [rng.choice([-30000,-5,0,1,7,30000]) for _ in range(n)]
        g = [Node()]*n
        roots, exact = [], []
        for side in range(2):
            branches = []
            for j in range(rng.randrange(1,8)):
                indices = tuple(rng.choices(range(n), k=rng.randrange(1,9)))
                g.append(Node("max", indices))
                branches.append(len(g)-1)
            exact.append(min(max(scores[i] for i in g[b].children) for b in branches))
            roots.append(len(g))
            g.append(Node("min", tuple(branches)))
        f = SimpleNamespace(graph=g, leaves=set(range(n)))
        for mode in ["ab","race","dual"]:
            d = decide(f, roots, scores.__getitem__, mode)
            assert exact[d.winner] == max(exact)
            certify(f, roots, d, {})


def test_stops_without_solving_either_winning_row():
    # A = min(max(20, ?), max(30, ?)), B = max(10, 5).
    # Finding B's exact value is enough. Both expensive probes must be skipped.
    f = SimpleNamespace(graph=[Node()]*6 + [Node("max",(0,1)), Node("max",(2,3)),
                                             Node("min",(6,7)), Node("max",(4,5))],
                        leaves=set(range(6)))
    d = decide(f, [8,9], {0:20,2:30,4:10,5:5}.__getitem__, "race")
    assert d.winner == 0 and len(d.paid) == 4
    certify(f, [8,9], d, {})


def test_shared_probe_cached_and_optional_claim():
    f = SimpleNamespace(graph=[Node(), Node.fixed(0), Node("min",(0,1)),
                               Node("max",(0,2)), Node("max",(2,0))], leaves={0})
    for mode in ("ab","dual","race"):
        calls = []
        def leaf(i):
            calls.append(i)
            return 42
        d = decide(f, [3,4], leaf, mode)
        assert calls == [0]
        certify(f, [3,4], d, {})
