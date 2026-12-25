"""Counterfactual per-turn labels. Never read later search information in features."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
import sys

import chess
import chess.engine

from carry_trace import examples, prefix, qualifies
from experiment import BASE, open_engine


def value(e,b,move):
    result = None
    with e.analysis(b,chess.engine.Limit(nodes=250000),game=object(),
                    root_moves=[b.parse_uci(move)]) as stream:
        for info in stream:
            if ("pv" in info and "wdl" in info and "score" in info
                    and not info.get("upperbound") and not info.get("lowerbound")):
                wdl = info["wdl"].relative
                result = [wdl.wins,wdl.draws,wdl.losses,
                          info["score"].relative.score(mate_score=30000),info["depth"]]
        assert result is not None
        return result


def label(row):
    b = chess.Board()
    data = {}
    with open_engine(BASE) as e:
        e.configure({"UCI_ShowWDL":True})
        for i,ply,actual,n,lines,prev,hint in examples([row]):
            for m in row["history"][len(b.move_stack):ply]:
                b.push_uci(m)
            part = lines[:prefix(lines,2500)]
            early = part[-1].pv[0]
            if early != actual:
                data[ply]={m:value(e,b,m) for m in sorted({early,actual})}
    return {"index":row["index"],"values":data}


def read():
    with gzip.open("evidence/carry.jsonl.gz","rt") as f:
        rows=list(map(json.loads,f))
    with open("evidence/carry_audit.jsonl") as f:
        labels=list(map(json.loads,f))
    assert [r["index"] for r in rows] == [r["index"] for r in labels] == list(range(32))
    return rows,labels


def points(label):
    w,d,l,cp,depth = label
    assert w+d+l==1000
    return (w+0.5*d)/1000


def gain(values,early,actual):
    return 0 if early==actual else points(values[actual])-points(values[early])


def report(rows,labels):
    groups = {"all":[], "consensus":[], "other":[]}
    for i,ply,actual,n,lines,prev,hint in examples(rows):
        part = lines[:prefix(lines,2500)]
        v = gain(labels[i]["values"].get(str(ply)),part[-1].pv[0],actual)
        group = "consensus" if qualifies(part,hint,prev,2500) else "other"
        groups[group].append(v)
        groups["all"].append(v)
    for group,vs in groups.items():
        print(group,len(vs),"misses >=5pp",sum(v>=.05 for v in vs),
              "better >=5pp",sum(v<=-.05 for v in vs),"sum",round(sum(vs),4))


if __name__=="__main__":
    if "--collect" in sys.argv:
        with gzip.open("evidence/carry.jsonl.gz","rt") as f, ProcessPoolExecutor(4) as pool:
            with open("evidence/carry_audit.jsonl","w") as out:
                for data in pool.map(label,map(json.loads,f)):
                    print(json.dumps(data,separators=(",",":")),file=out,flush=True)
    report(*read())
