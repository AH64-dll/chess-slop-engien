"""Joules per move of two engines, read from this machine's power sensor.

Both replay the same recorded games (pgo_games.txt), move by move, as fast as they can, in
alternating blocks of about --secs seconds (A B B A ...). The power comes from power_bench.py
in the repository's root: the whole AMD APU plus an NVIDIA GPU if there is one. Without a
sensor only CPU time is reported, which is NOT energy. Keep the machine quiet meanwhile.

These games go on after a match would have ended them, and SaveEnergy saves more in decided
positions, so expect lower ratios than in the matches. The number to look at is
energy_per_cpu_second: if it is close to 1, the CPU ratios of the matches are energy ratios too.

usage, for the half-energy mode:  energy.py ../.work/orca ../.work/orca-base --aopt SaveEnergy=85
"""
import argparse, itertools, json, math, os, shutil, statistics as st, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.dirname(HERE)]
from arena import Engine
from power_bench import PowerMonitor


def positions():
    for g in open(os.path.join(HERE, "pgo_games.txt")):
        fen, first, moves = g.strip().split(";"); moves = moves.split()
        yield ["position fen " + fen + (" moves " + " ".join(moves[:i]) if i else "") for i in range(int(first), len(moves) + 1, 2)]


def block(e, limit, games, secs):
    """Joules, CPU seconds and wall seconds per move while e plays for at least secs."""
    n, cpu, m = 0, e.cpu_ns(), a.monitor(); t = time.monotonic()
    with m:
        while not n or time.monotonic() - t < secs:
            for g in games:  # always whole rounds, so that both see the same mix
                e.new()
                for p in g: e.go(p, limit); n += 1
        wall = time.monotonic() - t
    return m.result()["total_joules"] / n, (e.cpu_ns() - cpu) / 1e9 / n, wall / n


def ratio(x):
    """Geometric mean of the ratios of neighbouring blocks, with a 95% interval."""
    l = [math.log(v) for v in x]; m = st.mean(l); k = len(l)
    t = {1: 12.7, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26}.get(k - 1, 2.2)
    h = t * st.stdev(l) / math.sqrt(k) if k > 1 else math.inf
    return dict(ratio=round(math.exp(m), 4), lo=round(math.exp(m - h), 4), hi=round(math.exp(m + h), 4))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("a"); p.add_argument("b"); p.add_argument("--aopt", nargs="*", default=[]); p.add_argument("--bopt", nargs="*", default=[])
    p.add_argument("--aenv", nargs="*", default=["ORCA_PRIOR=" + HERE + "/../.work/prior.bin", "ORCA_POLICY=" + HERE + "/../.work/policy.bin"])
    p.add_argument("--benv", nargs="*", default=[]); p.add_argument("--limit", default="go nodes 2500"); p.add_argument("--blimit")
    p.add_argument("--blocks", type=int, default=10, help="pairs of blocks"); p.add_argument("--secs", type=float, default=15)
    p.add_argument("--sensor", help="a file that holds microwatts, instead of the one power_bench.py finds"); p.add_argument("--core", type=int, default=0)
    a = p.parse_args(); os.sched_setaffinity(0, {a.core}); kv = lambda s: dict(x.split("=", 1) for x in s)
    gpu = {} if shutil.which("nvidia-smi") else dict(gpu_reader=None)
    a.monitor = lambda: PowerMonitor(apu_path=a.sensor, **gpu)
    os.sched_setaffinity(0, {a.core}); games = list(positions())
    A, B = Engine(a.a, kv(a.aenv), kv(a.aopt)), Engine(a.b, kv(a.benv), kv(a.bopt)); sensor = a.monitor().apu_path; r = {A: [], B: []}
    for e in (A, B): block(e, a.limit, games[:2], 0)  # warm up
    os.sched_setaffinity(0, range(os.cpu_count()))  # the sensor thread should not share the engines' core
    for e in itertools.islice(itertools.cycle((A, B, B, A)), 2 * a.blocks):
        r[e].append(block(e, (a.blimit or a.limit) if e is B else a.limit, games, a.secs))
    col = lambda i: ratio([x[i] / y[i] for x, y in zip(r[A], r[B])])
    out = dict(sensor=sensor, blocks=a.blocks, cpu=col(1), wall=col(2))
    if sensor:
        out["energy"] = col(0); out["energy_per_cpu_second"] = ratio([x[0] / x[1] / (y[0] / y[1]) for x, y in zip(r[A], r[B])])
        out["joules_per_move"] = [round(st.mean(x[0] for x in r[e]), 5) for e in (A, B)]
    else: out["note"] = "no power sensor: this is CPU time, not energy"
    print(json.dumps(out))
    A.quit(); B.quit()
