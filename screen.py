"""Compare four search policies and check native vs Python scenario decisions."""
import json
from contextlib import ExitStack
from pathlib import Path

import chess
import chess.engine

from adviser import choose
from experiment import open_engine, BASE, CANDIDATE, position
from fit import train


def search(engine, board, mode, model):
    trace = None
    options = {} if mode == "base" else {"Relational": mode, "RelationalTrace": True}
    with engine.analysis(board, chess.engine.Limit(nodes=50000), game=object(),
                         options=options) as stream:
        for info in stream:
            line = info.get("string", "")
            if line.startswith("relational rank"):
                parts = line.split()
                rank, nodes, total = map(int, parts[2:7:2])
                cp = list(map(int, parts[8:]))
                name = ("off", "shared", "independent", "common", "runner")[mode]
                assert rank == 1 + choose(model, cp, name)
                trace = dict(rank=rank, probe=nodes, total=total, cp=cp)
        move = stream.wait().move
        assert move in board.legal_moves
        return dict(move=move.uci(), nodes=stream.info["nodes"],
                    depth=stream.info["depth"], trace=trace)


def run():
    model = train([json.loads(x) for x in Path("evidence/pilot.jsonl").read_text().splitlines()])
    with ExitStack() as stack:
        base, candidate = [stack.enter_context(open_engine(p)) for p in (BASE, CANDIDATE)]
        for seed in range(1000, 1128):
            b = position(seed)
            if b.is_game_over():
                continue
            row = {"seed": seed, "fen": b.fen()}
            for m in ("base", 0, 1, 2, 3, 4):
                row[str(m)] = search(base if m == "base" else candidate, b, m, model)
            assert row["base"] == row["0"]
            assert row["3"] == row["4"]
            yield row


if __name__ == "__main__":
    with open("evidence/screen.jsonl", "w") as f:
        for row in run():
            print(json.dumps(row), file=f, flush=True)
