"""Reconstruct all six search traces and validate against purchased bounds."""
import gzip
import json
from pathlib import Path

import numpy as np

from ordered_study import reconstruct, apply_order
from race import decide, certify


def read(name):
    with gzip.open(Path("evidence") / (name+".jsonl.gz"), "rt") as f:
        return list(map(json.loads, f))


def replay(row, strong):
    _, _, f, roots = reconstruct(row)
    labels = {int(k): v for k,v in row["labels"].items()}
    for report in (row, strong):
        if "orders" in report:
            apply_order(f, {int(k): v for k,v in report["orders"].items()})
            labels.update({int(k): v for k,v in report["new"].items()})
        for policy in ("ab", "dual", "race"):
            decision = decide(f, roots, lambda i: labels[i][0], policy)
            assert decision.winner == report[policy]["winner"]
            assert len(decision.paid) == report[policy]["probes"]
            actual = sum(labels[i][1] for i in decision.paid) + report.get("order_nodes", 0)
            assert actual == report[policy]["nodes"]
            certify(f, roots, decision, {"seed": row["seed"]})


def totals(rows):
    a, d, r = np.array([[x[k]["nodes"] for k in ("ab","dual","race")] for x in rows]).T
    print("total nodes", a.sum(), d.sum(), r.sum())
    ids = np.random.default_rng(485).integers(len(rows),size=(10000,len(rows)))
    for k, base in (("ab", a), ("dual", d)):
        gain = 1 - r[ids].sum(axis=1)/base[ids].sum(axis=1)
        print(k, "saving", round(1-r.sum()/base.sum(),4), "percentile interval",
              np.quantile(gain,[.025,.975]), "lower cost on", (r<base).sum())


def main():
    plain, strong, quality = map(read, ("race","ordered","quality"))
    expected = list(range(3000,3096))
    for rows in (plain, strong, quality):
        assert [r["seed"] for r in rows] == expected
    valid = []
    for a,b,q in zip(plain,strong,quality):
        assert a.get("skipped") == b.get("skipped") == q.get("skipped")
        if "skipped" not in a:
            replay(a,b)
            valid.append((a,b,q))
    print("compared",len(valid),"skipped",len(plain)-len(valid))
    plain, strong, quality = zip(*valid)
    totals(plain)
    totals(strong)
    print("SF9 nodes", sum(x["depth"]["nodes"] for x in quality))
    print("matched SF nodes", sum(x["equal"]["nodes"] for x in quality))
    for policy in ("race","depth","equal"):
        regrets = []
        for row,_,q in valid:
            choice = row["race"]["winner"] if policy == "race" else q[policy]["index"]
            scores = [t["cp"] for t in q["ref"]]
            if max(map(abs, scores)) < 29000:
                regrets.append(max(scores) - scores[choice])
        print(policy, "n",len(regrets),"lower rated",np.count_nonzero(regrets),
              "loss >=30 cp",sum(v>=30 for v in regrets),"mean cp",np.mean(regrets))


if __name__ == "__main__":
    main()
