"""Reconstruct stock-player trajectories from the earlier match, preserving hash."""
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import astuple
from pathlib import Path
import sys

import chess
import chess.pgn

from carry import Line, search, prediction, prefix, qualifies
from experiment import BASE, open_engine
from match import OPENINGS


def collect(data):
    index, moves, sf = data
    b = chess.Board()
    game = object()
    records = []
    start = len(OPENINGS[index//2].split())
    with open_engine(BASE) as e:
        for ply,m in enumerate(moves):
            if ply>=start and b.turn==sf:
                move, lines, nodes, _ = search(e,b,game,50000)
                if move!=m:
                    raise ValueError((index,ply,move,m))
                records.append([ply,m.uci(),nodes,[astuple(l) for l in lines]])
            b.push(m)
    return dict(index=index, history=[m.uci() for m in moves], records=records)


def games():
    with open("evidence/pool1.pgn") as f:
        for i in range(32):
            g = chess.pgn.read_game(f)
            yield i,list(g.mainline_moves()),g.headers["White"]=="sf19"


def examples(rows):
    for row in rows:
        hint = None
        for ply,m,n,raw in row["records"]:
            lines = [Line(*l) for l in raw]
            prev = row["history"][ply-1] if ply else None
            yield row["index"], ply, m, n, lines, prev, hint
            hint = prediction(lines,m)


def report(rows):
    data = list(examples(rows))
    hits = [r for r in data if r[-1] and r[-1][0][1]==r[-2]]
    print("plies",len(data),"predicted reply hits",len(hits),"same third ply",
          sum(r[-1][0][2]==r[2] for r in hits))
    for minimum in (2500,5000,10000,15000):
        for agreement in (1,2,3):
            saved, wrong, count = 0,0,0
            for _,_,m,n,lines,prev,hint in data:
                part = lines[:prefix(lines,minimum)]
                if qualifies(part,hint,prev,minimum,agreement=agreement):
                    saved += n-part[-1].nodes
                    count += 1
                    wrong += m!=part[-1].pv[0]
            print(minimum,agreement,count,wrong,round(saved/sum(x[3] for x in data),3))


if __name__ == "__main__":
    path = Path("evidence/carry.jsonl.gz")
    if "--collect" in sys.argv:
        with ProcessPoolExecutor(4) as pool, gzip.open(path,"wt") as f:
            for row in pool.map(collect,games()):
                print(json.dumps(row,separators=(",",":")),file=f,flush=True)
    with gzip.open(path,"rt") as f:
        report(list(map(json.loads,f)))
