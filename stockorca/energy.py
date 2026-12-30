"""Does Stock Orca meet its energy targets on this machine? Measures joules per move.

Both engines replay the same 64 match games (energy_games.txt), both sides, move by move and
as fast as they can, in alternating blocks: A B B A ... Power is read by power_bench.py in the
repository's root, for the whole AMD APU plus an NVIDIA GPU if there is one, so idle power
counts too. Needs build.sh. Takes about 15 minutes; keep the machine quiet and plugged in.

The strength in the README carries over to other machines for the node budgets only: those
games are the same everywhere. 4 ms is a larger budget on a faster processor, and the lead
shrinks as the budget grows. "nodes per move" tells how large it is here; it was about 4,200
where the matches were played.

Without a power sensor it reports CPU time, which is NOT energy, and gives no verdict.
"""
import argparse, itertools, json, math, multiprocessing as mp, os, shutil, statistics as st, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); W = os.path.join(HERE, "..", ".work"); sys.path[:0] = [HERE, os.path.dirname(HERE)]
from arena import Engine
from power_bench import PowerMonitor

TESTS = {  # limit, SaveEnergy, the most energy allowed: as in the README's table
    "strength-2500n": ("go nodes 2500", 0, 1.0), "strength-4ms": ("go movetime 4", 10, 1.0),
    "half-2500n": ("go nodes 2500", 90, .5), "half-4ms": ("go movetime 4", None, .5)}  # None: depends on the speed, see half_setting


def games(n):
    for l in itertools.islice(open(os.path.join(HERE, "energy_games.txt")), n):
        fen, _, moves = l.strip().split(";"); moves = moves.split()
        for side in (0, 1):  # an engine plays every other move, and keeps its hash table
            yield ["position fen " + fen + (" moves " + " ".join(moves[:i]) if i else "") for i in range(side, len(moves), 2)]


def block(e, limit, todo, monitor):
    """Joules, CPU time and wall time of one replay of all games, per move."""
    n, cpu, t = 0, e.cpu_ns(), time.monotonic()
    with monitor() as m:
        for g in todo:
            e.new()
            for p in g: e.go(p, limit); n += 1
    wall = time.monotonic() - t
    return m.result()["total_joules"] / n, (e.cpu_ns() - cpu) / 1e9 / n, wall / n


def speed(path, cpus, todo):
    """Nodes per 4 ms when one engine runs on each of these CPUs, as in a match."""
    def one(cpu): os.sched_setaffinity(0, {cpu}); q.put(nodes(path, "go movetime 4", todo))
    q = mp.Queue(); p = [mp.Process(target=one, args=(c,)) for c in cpus]
    for x in p: x.start()
    n = st.mean(q.get() for _ in p)
    for x in p: x.join()
    return round(n)


def half_setting(n):
    """The SaveEnergy that needs a little less than half of Stockfish's CPU time at 4 ms per move, where
    Stockfish gets n nodes in them. The larger the budget, the more a given setting saves, and the more
    it loses: 81 is +25 Elo at 4 ms where the matches are played, and -28 at 6 ms. See EXPERIMENTS.md."""
    return max(60, min(90, round(80 - (n - 4500) / 190)))


def ratio(l):
    """Geometric mean of ratios with a 95% interval; neighbouring blocks form a pair."""
    l = [math.log(v) for v in l]; m, k = st.mean(l), len(l)
    t = {2: 12.71, 3: 4.30, 4: 3.18, 5: 2.78, 6: 2.57, 7: 2.45, 8: 2.36, 9: 2.31, 10: 2.26}.get(k, 2.2)
    h = t * st.stdev(l) / math.sqrt(k)
    return [round(math.exp(x), 4) for x in (m, m - h, m + h)]


def nodes(path, limit, todo):
    """Average number of nodes that an engine gets for this limit."""
    e = Engine(path); n = []
    for g in todo:
        e.new()
        for p in g:
            e.send(p); e.send(limit); last = 0
            while not (l := e.p.stdout.readline()).startswith("bestmove"):
                if " nodes " in l: last = int(l.split(" nodes ")[1].split()[0])
            n.append(last)
    e.quit(); return round(st.mean(n))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tests", nargs="*", help="default: all of " + ", ".join(TESTS))
    p.add_argument("--orca", default=W + "/orca"); p.add_argument("--base", default=W + "/orca-base")
    p.add_argument("--pairs", type=int, default=5, help="pairs of blocks per test, at least 2"); p.add_argument("--games", type=int, default=64)
    p.add_argument("--save-energy", type=int, help="use this setting instead of the one of the matches"); p.add_argument("--core", type=int, default=0)
    p.add_argument("--sensor", help="a file that holds microwatts, instead of the one that power_bench.py finds"); p.add_argument("--out", help="append the results to this file")
    p.add_argument("--speed", help="only measure Stockfish's nodes per 4 ms with one engine on each of these CPUs, such as 1,2,3")
    a = p.parse_args(); todo = list(games(a.games)); gpu = {} if shutil.which("nvidia-smi") else dict(gpu_reader=None)
    if a.speed: n = speed(a.base, [int(c) for c in a.speed.split(",")], todo); print(json.dumps(dict(test="speed", nodes=n, SaveEnergy=half_setting(n)))); sys.exit()
    monitor = lambda: PowerMonitor(apu_path=a.sensor, **gpu); sensor = monitor().apu_path
    tables = dict(ORCA_PRIOR=W + "/prior.bin", ORCA_POLICY=W + "/policy.bin"); cores = os.sched_getaffinity(0)
    if not sensor: print("No power sensor here: this is CPU time, not energy.")
    for name in a.tests or TESTS:
        limit, save, most = TESTS[name]; save = save if a.save_energy is None else a.save_energy
        os.sched_setaffinity(0, {a.core})  # the engines inherit this; the sensor's thread should run elsewhere
        per = nodes(a.base, limit, todo[:12]); save = half_setting(per) if save is None else save
        A, B = Engine(a.orca, tables, dict(SaveEnergy=save)), Engine(a.base); r = {A: [], B: []}
        os.sched_setaffinity(0, cores)
        for e in (A, B): block(e, limit, todo[:12], monitor)  # warm up
        for e in itertools.islice(itertools.cycle((A, B, B, A)), 2 * max(2, a.pairs)): r[e].append(block(e, limit, todo, monitor))
        col = lambda i: ratio([x[i] / y[i] for x, y in zip(r[A], r[B])])
        d = dict(test=name, SaveEnergy=save, limit=limit, stockfish_nodes_per_move=per, sensor=sensor, cpu=col(1), wall=col(2))
        line = f"{name:15s} Stockfish {per} nodes per move, CPU time {d['cpu'][0]:.3f} ({d['cpu'][1]:.3f} to {d['cpu'][2]:.3f})"
        if sensor:
            x = d["energy"] = col(0); d["joules_per_move"] = [round(st.mean(y[0] for y in r[e]), 5) for e in (A, B)]
            d["verdict"] = "met" if x[2] <= most else "not met" if x[1] > most else "unclear"
            line += f", ENERGY {x[0]:.3f} ({x[1]:.3f} to {x[2]:.3f}), at most {most} allowed: {d['verdict']}"
        print(line, flush=True); A.quit(); B.quit()
        if a.out: open(a.out, "a").write(json.dumps(d) + "\n")
