"""Measure whether deeper analysis of one branch helps rank another."""
import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import sys

import chess
import chess.engine
from experiment import BASE, open_engine
from replicate import digest

DATA=Path("evidence/local_depth.jsonl")
BOOK=Path("evidence/local_depth_book.json")


def freeze():
    anchors=[]
    for name in ("transfer","risk"):
        for row in json.loads(Path(f"evidence/{name}_book.json").read_text())["openings"]:
            b=chess.Board()
            for san in row["opening"].split():
                b.push_san(san)
            anchors.append(dict(seed=row["seed"],moves=[m.uci() for m in b.move_stack]))
    assert len({a["seed"] for a in anchors})==64
    with BOOK.open("x") as f:
        json.dump(dict(engine=digest(BASE),anchors=anchors,width=4,depth=4,levels=[4,5,10]),f)


def collect(anchor):
    book=json.loads(BOOK.read_text())
    b=chess.Board()
    for m in anchor["moves"]:
        b.push_uci(m)
    rows=[]
    with open_engine(BASE) as e:
        def visit(path):
            if b.is_game_over(claim_draw=True):
                return
            if len(path)<3:
                lines=e.analyse(b,chess.engine.Limit(depth=book["depth"]),
                                multipv=book["width"],game=object())
                for line in lines:
                    m=line["pv"][0]
                    b.push(m)
                    visit(path+[m.uci()])
                    b.pop()
                return
            # Independent cold searches prevent leakage between branches.
            values={}
            with e.analysis(b,chess.engine.Limit(depth=max(book["levels"])),game=object()) as stream:
                for info in stream:
                    d=info.get("depth")
                    if d in book["levels"] and not info.get("upperbound") and not info.get("lowerbound"):
                        values[d]=[info["score"].white().score(),info["nodes"]]
            rows.append([path,*[values.get(d) for d in book["levels"]]])
        visit([])
    return dict(seed=anchor["seed"],rows=rows)


if __name__=="__main__":
    if "--freeze" in sys.argv:
        freeze()
    if "--collect" in sys.argv:
        book=json.loads(BOOK.read_text())
        assert digest(BASE)==book["engine"]
        with DATA.open("x") as f, ProcessPoolExecutor(5) as pool:
            for row in pool.map(collect,book["anchors"]):
                print(json.dumps(row,separators=(",",":")),file=f,flush=True)
