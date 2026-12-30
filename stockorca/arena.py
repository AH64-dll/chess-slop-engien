"""Tiny-budget match driver: persistent UCI processes, reversed-colour pairs.

One worker owns two engines that alternate, so N workers use N cores, or N times
--cores for engines with several threads. Each opening is played with both colours; the pair is the statistical unit.
"""
import argparse, json, math, multiprocessing as mp, os, random, resource, subprocess, sys, time
import chess

BOOK = os.environ.get("ORCA_BOOK", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".work", "UHO_Lichess_4852_v1.epd"))


class Engine:
    def __init__(self, path, env=None, options=None):
        e = dict(os.environ)
        e.pop("ORCA_PRIOR", None)
        e.pop("ORCA_COLLECT", None)
        e.pop("ORCA_POLICY", None)
        e.update(env or {})
        if "ORCA_COLLECT" in e: e["ORCA_COLLECT"] += f".{os.getpid()}.{id(self)}"
        self.p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, bufsize=1, env=e)
        self.spent = 0
        self.send("uci"); self.wait("uciok")
        self.set({"Hash": 16, "Threads": 1, **(options or {})})

    def send(self, s):
        self.p.stdin.write(s + "\n"); self.p.stdin.flush()

    def wait(self, tok):
        while True:
            l = self.p.stdout.readline()
            if not l:
                raise RuntimeError("engine died")
            if l.startswith(tok):
                return l

    def set(self, opts):
        for k, v in opts.items():
            self.p.stdin.write(f"setoption name {k} value {v}\n")
        self.p.stdin.flush()

    def new(self):
        self.send("ucinewgame"); self.send("isready"); self.wait("readyok")

    def go(self, pos, limit):
        self.send(pos); self.send(limit)
        score = None
        while True:
            l = self.p.stdout.readline()
            if not l:
                raise RuntimeError("engine died")
            if l.startswith("bestmove"):
                return l.split()[1], score
            i = l.find(" score ")
            if i > 0:
                t = l[i + 7:].split(None, 2)
                score = int(t[1]) if t[0] == "cp" else (30000 if int(t[1]) > 0 else -30000)

    def cpu_ns(self):
        """Exact CPU time of all threads."""
        d = f"/proc/{self.p.pid}/task"
        return sum(int(open(f"{d}/{t}/schedstat").read().split()[0]) for t in os.listdir(d))

    def quit(self):
        try:
            self.send("quit"); self.p.wait(10)
        except Exception:
            self.p.kill()


def play(white, black, fen, limit, win_cp=700, win_plies=6, draw_plies=12, save=None):
    """Returns white's score. Both engines must agree for any adjudication, but an
    engine that overrates itself still gains from it: confirm with win_cp=99999.
    Adds the CPU time spent on moves (not on ucinewgame) to each engine's `spent`."""
    white.new(); black.new()
    c = white.cpu_ns(), black.cpu_ns()
    played = []
    s = moves(white, black, fen, limit, win_cp, win_plies, draw_plies, played)
    if save: save.write(f"{fen};{s};{' '.join(played)}\n"); save.flush()
    white.spent += white.cpu_ns() - c[0]; black.spent += black.cpu_ns() - c[1]
    return s


def moves(white, black, fen, limit, win_cp, win_plies, draw_plies, played):
    b = chess.Board(fen)
    lims = limit if isinstance(limit, tuple) else (limit, limit)
    win = draw = 0
    first = b.turn
    while True:
        eng = white if b.turn else black
        pos = "position fen " + fen + (" moves " + " ".join(played) if played else "")
        mv, sc = eng.go(pos, lims[0 if b.turn else 1])
        if mv == "(none)":
            return (0.0 if b.turn else 1.0) if b.is_check() else 0.5
        m = chess.Move.from_uci(mv)
        if not b.is_legal(m):
            raise RuntimeError(f"illegal {mv} in {b.fen()}")
        b.push(m); played.append(mv)
        if b.halfmove_clock >= 100:
            if b.is_checkmate():
                return 0.0 if b.turn else 1.0
            return 0.5
        if b.halfmove_clock >= 4 and b.is_repetition(3):
            return 0.5
        if b.is_insufficient_material():
            return 0.5
        s = 0 if sc is None else (sc if not b.turn else -sc)  # white view
        win = (win + 1 if win > 0 else 1) if s >= win_cp else (win - 1 if win < 0 else -1) if s <= -win_cp else 0
        draw = draw + 1 if abs(s) <= 8 and b.fullmove_number >= 40 else 0
        if win >= win_plies: return 1.0
        if win <= -win_plies: return 0.0
        if draw >= draw_plies: return 0.5
        if len(played) > 400: return 0.5


def openings(seed):
    """Endless stream of random book lines, by random file offsets."""
    rng = random.Random(seed)
    size = os.path.getsize(BOOK)
    with open(BOOK, "rb") as f:
        while True:
            f.seek(rng.randrange(size - 200)); f.readline()
            l = f.readline().decode().strip()
            if l:
                fen = " ".join(l.split()[:6])
                if len(fen.split()) == 4: fen += " 0 1"
                yield fen


def worker(k, a, seed, n, q):
    cpus = [int(c) for c in a.cpus.split(",")] if a.cpus else range(os.cpu_count())
    os.sched_setaffinity(0, {cpus[(k * a.cores + i) % len(cpus)] for i in range(a.cores)})
    ea = lambda s: dict(x.split("=", 1) for x in s) if s else {}
    A = Engine(a.a, ea(a.aenv), ea(a.aopt)); B = Engine(a.b, ea(a.benv), ea(a.bopt))
    c0 = A.cpu_ns(), B.cpu_ns()
    gen = openings(seed)
    la, lb = a.limit, a.blimit or a.limit
    adj = a.win_cp, a.win_plies, a.draw_plies, open(a.save, "a") if a.save else None
    for _ in range(n):
        fen = next(gen)
        x = play(A, B, fen, (la, lb), *adj); y = 1 - play(B, A, fen, (lb, la), *adj)
        q.put((x, y))
    q.put(("cpu", A.cpu_ns() - c0[0], B.cpu_ns() - c0[1], A.spent, B.spent))
    A.quit(); B.quit()


def stats(pairs):
    n = len(pairs); s = [(x + y) / 2 for x, y in pairs]
    m = sum(s) / n; v = sum((t - m) ** 2 for t in s) / max(1, n - 1)
    se = math.sqrt(v / n) or 1e-9
    elo = lambda p: -400 * math.log10(1 / min(max(p, 1e-6), 1 - 1e-6) - 1)
    pent = [0] * 5
    for t in s: pent[int(round(t * 4))] += 1
    sd = math.sqrt(v) or 1e-9
    return dict(games=2 * n, score=round(m, 5), elo=round(elo(m), 2),
                lo=round(elo(m - 1.96 * se), 2), hi=round(elo(m + 1.96 * se), 2),
                nelo=round((m - .5) / (sd * math.sqrt(2)) * 800 / math.log(10), 2),
                z=round((m - .5) / se, 2), penta=pent)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("a"); p.add_argument("b")
    p.add_argument("--aenv", nargs="*"); p.add_argument("--benv", nargs="*")
    p.add_argument("--aopt", nargs="*"); p.add_argument("--bopt", nargs="*")
    p.add_argument("--limit", default="go nodes 5000"); p.add_argument("--blimit")
    p.add_argument("--pairs", type=int, default=1000)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--cores", type=int, default=1, help="cores per worker; as many as an engine has threads")
    p.add_argument("--cpus", help="CPUs to use, such as 1,2,3 (default: all, from 0)")
    p.add_argument("--tag", default="")
    p.add_argument("--save", help="append every game to this file as FEN;white's score;moves")
    p.add_argument("--win-cp", type=int, default=700, help="99999: play until mate")
    p.add_argument("--win-plies", type=int, default=6)
    p.add_argument("--draw-plies", type=int, default=12, help="99999: no agreed draws")
    a = p.parse_args()
    q = mp.Queue(); ps = []
    for k in range(a.workers):
        pr = mp.Process(target=worker, args=(k, a, a.seed * 1000 + k, a.pairs // a.workers, q))
        pr.start(); ps.append(pr)
    res, cpu, done, t = [], [0] * 4, 0, time.time()
    while done < a.workers:
        try:
            r = q.get(timeout=120)
        except Exception:
            if any(x.exitcode not in (None, 0) for x in ps):
                sys.exit("worker failed")
            continue
        if r[0] == "cpu":
            done += 1; cpu = [x + y for x, y in zip(cpu, r[1:])]
        else:
            res.append(r)
    [x.join() for x in ps]
    print(json.dumps(dict(tag=a.tag, limit=a.limit, seed=a.seed, **stats(res), cpu_ratio=round(cpu[0] / cpu[1], 4),
                          move_cpu_ratio=round(cpu[2] / cpu[3], 4),
                          secs=round(time.time() - t))), flush=True)


if __name__ == "__main__":
    main()
