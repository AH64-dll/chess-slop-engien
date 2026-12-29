"""Compare two engine settings by the quality of their moves instead of by games.

Both sides search every position of recorded games at the same budget. Where they
choose different moves, a judge (stock Stockfish at a much larger budget) scores both
and the difference in expected score is added up. The luck of the rest of the game
drops out and the judge's verdicts are kept on disk, so a test costs a fraction of a
match. It is a proxy: use it to pick candidates, then confirm with arena.py.

  movequality.py record OUT ENGINE --games 2000 --limit "go nodes 2500"
  movequality.py compare GAMES A B --judge STOCK --limit "go cputime 2500"
"""
import argparse, json, math, multiprocessing as mp, os, pickle, random, sys, time
from arena import Engine, openings
import chess

SCALE = 130.0  # centipawns; expected score = logistic(cp / SCALE), fitted by `record`
# Where strength shows: later and more lopsided positions hold noise, hardly any signal
MAX_PLY, MIN_CP, MAX_CP = 90, 20, 400
# Square roots tame the few huge differences and make the test sharper. ROOT turns their
# mean back into expected score; it was measured on a known difference (2,000 v 2,500 nodes).
ROOT = 0.3635


def wp(cp, scale=SCALE):
    return 1 / (1 + math.exp(-max(-3000, min(3000, cp)) / scale))


def env(x): return dict(t.split("=", 1) for t in x or [])


def record_worker(k, a, n, q):
    os.sched_setaffinity(0, {k % os.cpu_count()})
    e = [Engine(a.engine, env(a.env), env(a.opt)) for _ in range(2)]
    gen = openings(a.seed * 1000 + k)
    for _ in range(n):
        fen = next(gen); b = chess.Board(fen); [x.new() for x in e]; mv = []; sc = []; res = None; win = 0
        while res is None:
            m, s = e[b.turn].go("position fen " + fen + (" moves " + " ".join(mv) if mv else ""), a.limit)
            if m == "(none)": res = (0.0 if b.turn else 1.0) if b.is_check() else 0.5; break
            s = s or 0; w = s if b.turn else -s; b.push(chess.Move.from_uci(m)); mv.append(m); sc.append(w)
            win = (max(win, 0) + 1) if w > 700 else (min(win, 0) - 1) if w < -700 else 0
            if abs(win) >= 6: res = 1.0 if win > 0 else 0.0
            elif b.halfmove_clock >= 100 or b.is_insufficient_material() or len(mv) > 300 or (b.halfmove_clock >= 4 and b.is_repetition(3)): res = 0.5
        q.put(dict(fen=fen, moves=mv, cp=sc, res=res))
    q.put(None); [x.quit() for x in e]


def record(a):
    q = mp.Queue(); ps = [mp.Process(target=record_worker, args=(k, a, a.games // a.workers, q)) for k in range(a.workers)]
    [p.start() for p in ps]; done = 0; G = []
    while done < a.workers:
        g = q.get(timeout=300)
        if g is None: done += 1
        else: G.append(g)
    with open(a.out, "w") as f: [f.write(json.dumps(g) + "\n") for g in G]
    import numpy as np  # fit the scale that turns the engine's own scores into results
    x = np.array([c for g in G for c in g["cp"]], float); y = np.array([g["res"] for g in G for _ in g["cp"]])
    best = min((float(np.mean((1 / (1 + np.exp(-np.clip(x, -3000, 3000) / s)) - y) ** 2)), s) for s in range(40, 400, 5))
    n = np.mean([len(g["moves"]) for g in G]); d = np.mean([g["res"] == .5 for g in G])
    print(f"{len(G)} games, {n:.1f} plies, draws {d:.3f}, best scale {best[1]} cp (squared error {best[0]:.4f})")


class Side:
    """One tested setting; or the judge."""
    def __init__(self, exe, e, o): self.e = Engine(exe, env(e), env(o))


class Bench:
    """Replays recorded games with two engines and scores their disagreements."""
    def __init__(self, games, part, parts, judge, nodes, cache):
        self.G = [json.loads(l) for i, l in enumerate(open(games)) if i % parts == part]
        self.judge = Engine(judge, {}, {}); self.nodes = nodes; self.asked = 0
        self.file = f"{cache}.{part}" if cache else None
        self.C = pickle.load(open(self.file, "rb")) if self.file and os.path.exists(self.file) else {}

    def label(self, g, t, m):
        k = (g, t, m)
        if k not in self.C:
            G = self.G[g]; self.asked += 1
            r, s = self.judge.go("position fen " + G["fen"] + " moves " + " ".join(G["moves"][:t] + [m]), f"go nodes {self.nodes}")
            self.C[k] = round(1 - wp(s or 0), 5) if r != "(none)" or s is not None else .5
        return self.C[k]

    def play(self, g, turn, A, B, la, lb):
        """-> (gain of A over B in expected score, positions, disagreements)"""
        G = self.G[g]; A.new(); B.new(); d = q = n = k = 0
        for t in range(turn, min(len(G["moves"]), MAX_PLY), 2):
            if not MIN_CP <= abs(G["cp"][max(0, t - 1)]) < MAX_CP: continue
            pos = "position fen " + G["fen"] + (" moves " + " ".join(G["moves"][:t]) if t else "")
            if (g + t) & 2: x = A.go(pos, la)[0]; y = B.go(pos, lb)[0]
            else: y = B.go(pos, lb)[0]; x = A.go(pos, la)[0]
            n += 1
            if x != y: k += 1; e = self.label(g, t, x) - self.label(g, t, y); d += e; q += math.copysign(math.sqrt(abs(e)), e)
        return d, n, k, q

    def save(self):
        if self.file: pickle.dump(self.C, open(self.file + ".tmp", "wb")); os.replace(self.file + ".tmp", self.file)


def compare_worker(k, a, q):
    os.sched_setaffinity(0, {k % os.cpu_count()})
    A = Engine(a.a, env(a.aenv), env(a.aopt)); B = Engine(a.b, env(a.benv), env(a.bopt))
    b = Bench(a.games, k, a.workers, a.judge, a.judge_nodes, a.cache); c0 = A.cpu_ns(), B.cpu_ns()
    for g in range(min(len(b.G), a.n // a.workers) if a.n else len(b.G)):
        r = [b.play(g, s, A, B, a.limit, a.blimit or a.limit) for s in (0, 1)]
        q.put([sum(x) for x in zip(*r)])
    b.save(); q.put(("end", b.asked, A.cpu_ns() - c0[0], B.cpu_ns() - c0[1])); [x.quit() for x in (A, B, b.judge)]


def summary(R):
    """R: per game (gain, positions, disagreements) -> per-game score gain and Elo with 95% range"""
    n = len(R); P = sum(r[1] for r in R); per = P / n / 2; plain = sum(r[0] for r in R) / P
    m = ROOT * sum(r[3] for r in R) / P; se = ROOT * math.sqrt(sum((r[3] - m / ROOT * r[1]) ** 2 for r in R)) / P; elo = lambda p: -400 * math.log10(1 / min(max(p, 1e-6), 1 - 1e-6) - 1)
    return dict(games=n, positions=P, differ=round(sum(r[2] for r in R) / P, 4), plain=round(elo(.5 + plain * per), 1), elo=round(elo(.5 + m * per), 2),
                lo=round(elo(.5 + (m - 1.96 * se) * per), 2), hi=round(elo(.5 + (m + 1.96 * se) * per), 2), z=round(m / se, 2) if se else 0)


def compare(a):
    q = mp.Queue(); t = time.time(); ps = [mp.Process(target=compare_worker, args=(k, a, q)) for k in range(a.workers)]
    [p.start() for p in ps]; done = asked = 0; R = []; cpu = [0, 0]
    while done < a.workers:
        r = q.get(timeout=600)
        if r[0] == "end": done += 1; asked += r[1]; cpu[0] += r[2]; cpu[1] += r[3]
        else: R.append(r)
    [p.join() for p in ps]
    print(json.dumps(dict(tag=a.tag, limit=a.limit, **summary(R), cpu_ratio=round(cpu[0] / cpu[1], 4), judged=asked, secs=round(time.time() - t))), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(); s = p.add_subparsers(dest="cmd", required=True)
    r = s.add_parser("record"); r.add_argument("out"); r.add_argument("engine"); r.add_argument("--games", type=int, default=2000); r.add_argument("--seed", type=int, default=1)
    c = s.add_parser("compare"); c.add_argument("games"); c.add_argument("a"); c.add_argument("b"); c.add_argument("--judge", required=True); c.add_argument("--judge-nodes", type=int, default=40000)
    c.add_argument("--cache"); c.add_argument("--n", type=int, default=0); c.add_argument("--blimit"); c.add_argument("--tag", default="")
    for x in ("--aenv", "--benv", "--aopt", "--bopt"): c.add_argument(x, nargs="*")
    for x in ("--env", "--opt"): r.add_argument(x, nargs="*")
    for x in (r, c): x.add_argument("--limit", default="go nodes 2500"); x.add_argument("--workers", type=int, default=4)
    a = p.parse_args(); (record if a.cmd == "record" else compare)(a)
