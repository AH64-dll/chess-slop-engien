"""Spend 4x nodes on each distinct policy choice. A proxy, never game truth."""
import json
from pathlib import Path

import chess
import chess.engine

from experiment import BASE, open_engine, position


def audit():
    with open_engine(BASE) as e:
        for line in Path("evidence/screen.jsonl").read_text().splitlines():
            row = json.loads(line)
            b = position(row["seed"])
            assert b.fen() == row["fen"]
            moves = {k: row[k]["move"] for k in ("base", "1", "2", "4")}
            if len(set(moves.values())) < 2:
                continue
            scores = {}
            for uci in sorted(set(moves.values())):
                move = b.parse_uci(uci)
                # Fixed depth of the last fully completed exact iteration
                # within each budget. Ignore truncated aspiration bounds.
                with e.analysis(b, chess.engine.Limit(nodes=200000),
                                game=object(), root_moves=[move]) as stream:
                    for r in stream:
                        if ("score" in r and not r.get("upperbound") and not r.get("lowerbound")
                                and "pv" in r and r["pv"][0] == move):
                            scores[uci] = dict(cp=r["score"].relative.score(), depth=r["depth"],
                                               nodes=r["nodes"])
            yield dict(seed=row["seed"], moves=moves, scores=scores)


if __name__ == "__main__":
    for sample in audit():
        print(json.dumps(sample), flush=True)
