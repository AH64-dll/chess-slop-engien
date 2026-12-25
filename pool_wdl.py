"""Re-evaluate changed moves using the engine's reported WDL scale."""
from concurrent.futures import ProcessPoolExecutor
import json
import sys

import chess
import chess.engine

from experiment import open_engine, BASE


def audit(row):
    b = chess.Board()
    for m in row["history"]:
        b.push_uci(m)
    labels = {}
    with open_engine(BASE) as sf:
        sf.configure({"UCI_ShowWDL":True})
        for m in row["ref"]:
            labels[m] = {}
            for budget in ([500000,5000000] if row["seed"] == 6190 else [500000]):
                with sf.analysis(b,chess.engine.Limit(nodes=budget),game=object(),
                                 root_moves=[b.parse_uci(m)]) as stream:
                    for info in stream:
                        if ("pv" in info and "wdl" in info and "score" in info
                                and not info.get("upperbound") and not info.get("lowerbound")):
                            wdl = info["wdl"].relative
                            rec = dict(wdl=[wdl.wins,wdl.draws,wdl.losses],
                                       cp=info["score"].relative.score(mate_score=29999),
                                       depth=info["depth"])
                    rec["nodes"] = stream.info["nodes"]
                    labels[m][str(budget)] = rec
                    if budget==500000:
                        assert rec["cp"] == row["ref"][m]["cp"]
    return {"seed":row["seed"],"labels":labels}


def report(rows, labels):
    assert set(labels) == {r["seed"] for r in rows if "ref" in r}
    for row in rows:
        for m, original in row.get("ref", {}).items():
            repeat = labels[row["seed"]][m]["500000"]
            assert all(repeat[key] == original[key] for key in ("cp","nodes","depth"))
    for m in ("1","2","3"):
        swings = []
        for r in rows:
            if r[m]["move"] == r["sf"]["move"]:
                continue
            def points(mode):
                w,d,l = labels[r["seed"]][r[mode]["move"]]["500000"]["wdl"]
                assert w+d+l == 1000
                return (w+0.5*d)/1000
            swings.append(points(m)-points("sf"))
        print(m, "total expected score difference",round(sum(swings),4),
              "changes >= 0.05",sum(x>=0.05 for x in swings),sum(x<=-0.05 for x in swings))
    print(labels[6190])


if __name__ == "__main__":
    with open("evidence/pool.jsonl") as f:
        rows = list(map(json.loads,f))
    if "--report" in sys.argv:
        report(rows, {r["seed"]:r["labels"] for r in map(json.loads,sys.stdin)})
    else:
        with ProcessPoolExecutor(2) as pool:
            for record in pool.map(audit,[r for r in rows if "ref" in r]):
                print(json.dumps(record),flush=True)
