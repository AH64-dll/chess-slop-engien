"""Paired CPU cost of two engines at tiny budgets. Both replay the same recorded
games move by move on one core, alternating as in a match, so caches are as cold
as they are in play. Also reports whether every answer was identical."""
import argparse, glob, json, multiprocessing as mp, os, statistics as st
import chess
from arena import Engine, openings


def cpu_ns(e):
    return sum(int(open(f).read().split()[0]) for f in glob.glob(f"/proc/{e.p.pid}/task/*/schedstat"))


def job(t):
    k, a, seed = t
    os.sched_setaffinity(0, {k})
    env = lambda s: dict(x.split("=", 1) for x in s or [])
    ref = Engine(a.ref or a.a); A = Engine(a.a, env(a.aenv), env(a.aopt)); B = Engine(a.b, env(a.benv), env(a.bopt))
    gen = openings(seed); out = []
    for _ in range(a.games):
        fen = next(gen); b = chess.Board(fen); mv = []
        for e in (ref, A, B): e.new()
        while len(mv) < 100 and not b.is_game_over():
            pos = "position fen " + fen + (" moves " + " ".join(mv) if mv else "")
            t0 = cpu_ns(A); ra = A.go(pos, a.limit); t1 = cpu_ns(A)
            u0 = cpu_ns(B); rb = B.go(pos, a.blimit or a.limit); u1 = cpu_ns(B)
            out.append((t1 - t0, u1 - u0, ra == rb))
            m = ref.go(pos, "go nodes 1000")[0]
            b.push_uci(m); mv.append(m)
    for e in (ref, A, B): e.quit()
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("a"); p.add_argument("b"); p.add_argument("--ref")
    p.add_argument("--aenv", nargs="*"); p.add_argument("--benv", nargs="*")
    p.add_argument("--aopt", nargs="*"); p.add_argument("--bopt", nargs="*")
    p.add_argument("--limit", default="go nodes 2500"); p.add_argument("--blimit")
    p.add_argument("--games", type=int, default=12); p.add_argument("--seed", type=int, default=7)
    a = p.parse_args(); W = os.cpu_count()
    with mp.Pool(W) as P: r = P.map(job, [(k, a, a.seed * 100 + k) for k in range(W)])
    tot = [(sum(x[0] for x in q), sum(x[1] for x in q)) for q in r]
    f = [x for q in r for x in q]; ratio = sum(t[0] for t in tot) / sum(t[1] for t in tot)
    print(json.dumps(dict(moves=len(f), a_us=round(st.mean(x[0] for x in f) / 1e3, 1), b_us=round(st.mean(x[1] for x in f) / 1e3, 1),
          cpu_ratio=round(ratio, 4), per_core=[round(x / y, 4) for x, y in tot], identical=round(st.mean(x[2] for x in f), 4))))
