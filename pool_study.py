"""Fresh native decision screen. Compare cold games with warmed intra-search state."""
import json
from concurrent.futures import ProcessPoolExecutor
from statistics import median
import sys

import chess
import chess.engine

from experiment import BASE, open_engine
from race_study import sample

POOL = ".work/pool"


def run(e, b, mode, nodes=50000):
    trace = None
    options = {} if mode is None else {"ReplyPool":mode, "PoolTrace":True}
    with e.analysis(b, chess.engine.Limit(nodes=nodes), game=object(), options=options) as stream:
        for info in stream:
            line = info.get("string","")
            if line.startswith("pool probes "):
                assert trace is None
                words = line.split()
                trace = dict(probes=int(words[2]), nodes=int(words[4]),
                             flip=int(words[6]), rival=words[8])
                assert b.parse_uci(trace["rival"]) in b.legal_moves
        move = stream.wait().move
        assert move in b.legal_moves
        return dict(move=move.uci(), nodes=stream.info["nodes"], depth=stream.info["depth"],
                    trace=trace)


def reference(e, b, move):
    result = None
    with e.analysis(b, chess.engine.Limit(nodes=500000), game=object(),
                    root_moves=[b.parse_uci(move)]) as stream:
        for info in stream:
            if ("pv" in info and "score" in info and not info.get("lowerbound")
                    and not info.get("upperbound")):
                result = dict(cp=info["score"].relative.score(mate_score=29999),
                              depth=info["depth"])
        result["nodes"] = stream.info["nodes"]
    return result


def batch(start):
    rows = []
    with open_engine(BASE) as sf, open_engine(POOL) as candidate:
        for seed in range(start,start+8):
            pair = sample(sf,seed)
            if pair is None:
                rows.append(dict(seed=seed,skip=True))
                continue
            b,_ = pair
            row = dict(seed=seed, history=[m.uci() for m in b.move_stack])
            row["sf"] = run(sf,b,None)
            for m in range(4):
                row[str(m)] = run(candidate,b,m)
            assert row["sf"] == row["0"]
            assert row["1"]["trace"] == row["3"]["trace"]
            if not (row["1"]["trace"] or {}).get("flip"):
                assert row["1"] == row["3"]
            moves = {row[k]["move"] for k in ("sf","1","2","3")}
            if len(moves)>1:
                row["ref"] = {m: reference(sf,b,m) for m in sorted(moves)}
            rows.append(row)
    return rows


def report(rows):
    assert [r["seed"] for r in rows] == list(range(6000,6192))
    rows = [r for r in rows if not r.get("skip")]
    for row in rows:
        assert row["sf"] == row["0"]
        assert row["1"]["trace"] == row["3"]["trace"]
        if not (row["1"]["trace"] or {}).get("flip"):
            assert row["1"] == row["3"]
        b = chess.Board()
        for m in row["history"]:
            b.push_uci(m)
        moves = {row[k]["move"] for k in ("sf","1","2","3")}
        assert all(b.parse_uci(m) in b.legal_moves for m in moves)
        if len(moves)>1:
            assert moves == set(row["ref"])
    print("positions",len(rows))
    for policy in ("1","2","3"):
        traces = [r[policy]["trace"] for r in rows if r[policy]["trace"]]
        print(policy,"active",len(traces),"two scouts",sum(t["probes"]==2 for t in traces),
              "reversals",sum(t["flip"] for t in traces),"median nodes",median(t["nodes"] for t in traces),
              "over 5%",sum(t["nodes"]>2500 for t in traces))
    for x,y in (("1","sf"),("2","sf"),("3","sf"),("1","3"),("1","2")):
        diff = []
        for r in rows:
            a,b = r[x]["move"], r[y]["move"]
            if a != b:
                diff.append(r["ref"][a]["cp"]-r["ref"][b]["cp"])
        print(x,y,"changed",len(diff),"better/tie/worse",sum(d>0 for d in diff),
              diff.count(0),sum(d<0 for d in diff),"sum cp",sum(diff))


if __name__ == "__main__":
    if "--report" in sys.argv:
        report(list(map(json.loads, sys.stdin)))
    else:
        with ProcessPoolExecutor(4) as pool:
            for batch_rows in pool.map(batch, range(6000,6192,8)):
                for row in batch_rows:
                    print(json.dumps(row,separators=(",",":")),flush=True)
