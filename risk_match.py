"""Online half-budget comparison with unmodified Stockfish on new openings."""
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

from carry_replication import BASE, digest, sample_openings, report, task

BOOK=Path("evidence/risk_book.json")
GAMES=Path("evidence/risk_match.jsonl")
ARMS=("risk","flat")


if __name__=="__main__":
    if "--freeze" in sys.argv:
        book=dict(openings=sample_openings(21000,16),fixed=23000,credit=23000,cap=50000,
                  baseline=50000,tick_hz=os.sysconf("SC_CLK_TCK"),
                  hashes={p:digest(p) for p in (BASE,".work/risk","risk_model.h")})
        with BOOK.open("x") as f:
            json.dump(book,f,separators=(",",":"))
    book=json.loads(BOOK.read_text())
    if "--play" in sys.argv:
        assert all(digest(p)==h for p,h in book["hashes"].items())
        jobs=[(i,p,BOOK) for i in range(len(book["openings"])) for p in ARMS]
        with GAMES.open("x") as f, ProcessPoolExecutor(5) as pool:
            for pair in pool.map(task,jobs):
                for game in pair:
                    print(json.dumps(game,separators=(",",":")),file=f,flush=True)
    with GAMES.open() as f:
        report(book,list(map(json.loads,f)),ARMS)
