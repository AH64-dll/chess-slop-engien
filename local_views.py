"""Replay only low-depth views. Verify the old depth-four labels exactly."""
from collections import defaultdict
from local_eval import BASE, BOOK, DATA, open_engine, digest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import chess
import chess.engine
import json

VIEWS=Path("evidence/local_views.jsonl")


def collect(item):
    a,r=item
    assert a["seed"]==r["seed"]
    root=chess.Board()
    for m in a["moves"]:
        root.push_uci(m)
    rows=[]
    parents=defaultdict(list)
    for path,base,*_ in r["rows"]:
        parents[tuple(path[:2])].append((path[2],base))
    cost=0
    with open_engine(BASE) as e:
        for pair,children in parents.items():
            b=root.copy()
            for m in pair:
                b.push_uci(m)
            infos=e.analyse(b,chess.engine.Limit(depth=4),multipv=4,game=object())
            cost+=infos[-1]["nodes"]
            for (m,base),i in zip(children,infos,strict=True):
                assert m==i["pv"][0].uci()
                parent=i["score"].white().score()
                b.push_uci(m)
                vals={}
                with e.analysis(b,chess.engine.Limit(depth=4),game=object()) as stream:
                    for info in stream:
                        if "score" in info and not info.get("upperbound") and not info.get("lowerbound"):
                            vals[info["depth"]]=info["score"].white().score()
                    assert [vals[4],stream.info["nodes"]]==base
                rows.append([list(pair)+[m],parent,*[vals.get(d) for d in range(1,5)]])
                b.pop()
    return dict(seed=a["seed"],rows=rows,cost=cost)


if __name__=="__main__":
    book=json.loads(BOOK.read_text())
    assert digest(BASE)==book["engine"]
    with DATA.open() as src,VIEWS.open("x") as out,ProcessPoolExecutor(5) as pool:
        for row in pool.map(collect,zip(book["anchors"],map(json.loads,src),strict=True)):
            print(json.dumps(row,separators=(",",":")),file=out,flush=True)
