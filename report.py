"""Recheck raw pilot records and summarize by paired opening."""
from collections import Counter
import json
from pathlib import Path
from statistics import median

import chess.pgn
import numpy as np

from frontier import replay


def match(path):
    games = []
    with path.open() as f:
        while (game := chess.pgn.read_game(f)) is not None:
            assert not game.errors
            end = game.end().board()
            assert end.result(claim_draw=True) == game.headers["Result"]
            assert end.outcome(claim_draw=True).termination.name == game.headers["Termination"]
            games.append(game)
    scores = []
    assert len(games) == (16 if path.stem == "timed" else 32)
    for a, b in zip(games[::2], games[1::2]):
        assert a.headers["Round"] == b.headers["Round"]
        assert a.headers["White"] == b.headers["Black"] == "Relational"
        assert a.headers["Black"] == b.headers["White"] == "sf19"
        for game in (a, b):
            result = game.headers["Result"]
            point = {"1-0": 1, "1/2-1/2": 0.5, "0-1": 0}[result]
            scores.append(point if game is a else 1-point)
    pairs = np.array(scores).reshape(-1, 2).mean(axis=1)
    boots = np.random.default_rng(2026).choice(pairs, (20000, len(pairs))).mean(axis=1)
    print(path.name, "WDL", [scores.count(i) for i in (1, 0.5, 0)],
          "score", pairs.mean(), "pairs", Counter(pairs.tolist()),
          "descriptive pair bootstrap", np.quantile(boots, [.025, .975]))


def records(name):
    return list(map(json.loads, Path(f"evidence/{name}.jsonl").read_text().splitlines()))


if __name__ == "__main__":
    front, lazy, screen = map(records, ("frontier", "deferred", "screen"))
    assert [a["seed"] for a in front] == [a["seed"] for a in lazy]
    assert replay(json.loads(Path("evidence/proof.json").read_text()))
    print("frontiers", len(front), "with joins", sum(bool(a["joins"]) for a in front))
    for key in ("full", "ab", "probes0", "probes6", "symbolic"):
        print(key, sum(a[key] for a in front))
    for policy in ("ordinary", "scalar", "paired"):
        print(policy, {k: round(sum(a[policy][k] for a in lazy), 2)
                       for k in ("probes", "visits", "ms")})
    print({k: sum(a[k] for a in lazy) for k in ("touched", "avoided", "symbolic")})
    traces = [r["1"]["trace"] for r in screen if r["1"]["trace"]]
    assert all(r["base"] == r["0"] and r["3"] == r["4"] for r in screen)
    print("screen", len(screen), "rank counts", Counter(t["rank"] for t in traces))
    print("prefix nodes median/max/over 2500", median(t["total"] for t in traces),
          max(t["total"] for t in traces), sum(t["total"] > 2500 for t in traces))
    print("changed moves vs shared", {k: sum(a[k]["move"] != a["1"]["move"] for a in screen)
                                      for k in ("base", "2", "4")})
    for stem in ("pilot", "timed"):
        match(Path(f"evidence/{stem}.pgn"))
    for other in ("base", "2", "4"):
        gains, excluded = [], 0
        for row in records("audit"):
            ours, theirs = (row["moves"][m] for m in ("1", other))
            if ours == theirs:
                continue
            x, y = (row["scores"][m]["cp"] for m in (ours, theirs))
            if None in (x, y):
                excluded += 1
            else:
                gains.append(x-y)
        print("deeper proxy vs", other, "better/tie/worse", Counter(np.sign(gains).tolist()),
              "excluded", excluded, "median cp", median(gains) if gains else None)
