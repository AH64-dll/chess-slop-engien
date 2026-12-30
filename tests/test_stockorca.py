"""Stock Orca: the match statistics, the parameter hooks and the engine itself.
Engine tests need stockorca/build.sh to have run; the rest needs nothing."""
import json, os, re, subprocess, sys, threading, time
from pathlib import Path

import chess
import pytest

HERE = Path(__file__).resolve().parents[1] / "stockorca"
W = HERE.parent / ".work"
sys.path.insert(0, str(HERE))
import arena  # noqa: E402

BASE, ORCA, TUNE = W / "orca-base", W / "orca", W / "orca-tune"
source = pytest.mark.skipif(not (W / "sf/src/search.cpp").exists(), reason="run stockorca/build.sh first")
native = pytest.mark.skipif(not all(p.exists() for p in (BASE, ORCA, TUNE)), reason="run stockorca/build.sh first")
SIGNATURE = 2497913  # what Stockfish 19 reports for its bench
TABLES = {"ORCA_PRIOR": str(W / "prior.bin"), "ORCA_POLICY": str(W / "policy.bin")}
FENS = [chess.STARTING_FEN, "r1bqk2r/1p1nbppp/4p3/pBppP2n/3P4/4BN2/PPPN1PPP/R2QK2R b KQkq - 2 10",
        "8/5k2/3p4/1p1Pp2p/pP2Pp1P/P4P1K/8/8 b - - 99 50", "8/2k5/8/8/8/8/1R6/K7 w - - 0 1"]


def bench(engine, env=()):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("ORCA_")}
    out = subprocess.run([str(engine), "bench"], capture_output=True, text=True, env={**clean, **dict(env)})
    return int(re.search(r"Nodes searched\s*:\s*(\d+)", out.stderr)[1])


def test_pairs_are_the_unit():
    s = arena.stats([(1, .5), (.5, 0), (1, 1), (0, .5)])
    assert s["games"] == 8 and s["score"] == .5625 and s["penta"] == [0, 2, 0, 1, 1]
    even = arena.stats([(.5, .5)] * 10)
    assert even["elo"] == 0 and even["z"] == 0


def test_tuning_spec_continues_from_the_tuned_constants():
    tuned = json.loads((HERE / "tuned.json").read_text())
    for n, (start, step, lo, hi) in json.loads((HERE / "spsa_spec.json").read_text()).items():
        assert start == tuned[n] and lo <= start <= hi and step > 0, n


@source
def test_patch_and_constants(tmp_path):
    subprocess.run(["sh", str(HERE / "build.sh"), "tree", str(tmp_path / "t")], check=True, capture_output=True)
    run = lambda *a: subprocess.run([sys.executable, str(HERE / "parametrize.py"), *map(str, a)], check=True, capture_output=True)
    src = tmp_path / "t/src"
    run(src, HERE / "tuned.json", HERE / "gears.json")
    params = json.loads((src / "orca_defaults.json").read_text()); tuned = json.loads((HERE / "tuned.json").read_text())
    assert set(tuned) <= set(params), set(tuned) - set(params)
    text = (src / "orca_params.h").read_text()
    search = (src / "search.cpp").read_text()
    for n, v in tuned.items():
        assert f"constexpr int {n} = {v};" in text or f" {n} = {v}" in search, n
    assert set(json.loads((HERE / "spsa_spec.json").read_text())) <= set(params)
    # The last gear holds Stockfish's constants, apart from what gears.json says
    gears = json.loads((HERE / "gears.json").read_text()); sets = text.split("template<> struct K<")[1:]
    assert len(sets) == 1 + len(gears) and "{%s, 0}" % ", ".join(str(g["from"]) for g in gears) in text
    for g, s in zip(gears, sets[1:]):
        changed = {n: int(v) for n, v in re.findall(r"constexpr int (\w+) = (-?\d+);  // was", s)}
        assert g["values"].items() <= changed.items() | {("kPly4", 0)} and (g["stock"] < 100 or changed == g["values"])


@native
def test_stock_stays_stock():
    assert bench(BASE) == SIGNATURE


@source
@pytest.mark.skipif("ORCA_SLOW" not in os.environ, reason="compiles an engine; set ORCA_SLOW=1")
def test_every_change_can_be_switched_off(tmp_path):
    """Built with -DORCA_STOCK and Stockfish's constants, the patched source searches exactly like it,
    even though it changes gear twice in every search of some size."""
    subprocess.run(["sh", str(HERE / "build.sh"), "tree", str(tmp_path / "t")], check=True, capture_output=True)
    src = tmp_path / "t/src"
    (tmp_path / "none").write_text("{}")
    (tmp_path / "gears").write_text('[{"from": 1000, "stock": 0, "values": {}}, {"from": 5000, "stock": 50, "values": {}}]')
    subprocess.run([sys.executable, str(HERE / "parametrize.py"), str(src), str(tmp_path / "none"), str(tmp_path / "gears")], check=True, capture_output=True)
    subprocess.run(["make", "-C", str(src), "-j4", "build", "ARCH=native"], check=True, capture_output=True,
                   env={**os.environ, "CXXFLAGS": "-DORCA_STOCK"})
    assert bench(src / "stockfish") == SIGNATURE


@native
def test_tunable_engine_starts_from_the_same_constants():
    """orca-tune with the values of tuned.json must search exactly like orca."""
    tuned = json.loads((HERE / "tuned.json").read_text())
    a, b = arena.Engine(str(ORCA), TABLES), arena.Engine(str(TUNE), TABLES, tuned)
    for fen in FENS:
        for e in (a, b): e.new()
        assert a.go("position fen " + fen, "go nodes 5000") == b.go("position fen " + fen, "go nodes 5000")
    a.quit(); b.quit()


@native
@pytest.mark.parametrize("limit", ["nodes 1", "nodes 300", "nodes 2500", "cputime 500", "movetime 2", "depth 3", "wtime 500 btime 500", "nodes 40000"])
@pytest.mark.parametrize("save", [0, 50, 100])
def test_plays_legal_moves_at_any_budget(limit, save):
    e = arena.Engine(str(ORCA), TABLES, {"SaveEnergy": save}); played = []
    b = chess.Board()
    e.new()
    while len(played) < 30 and not b.is_game_over():  # also exercises the incremental "position"
        m = e.go("position startpos" + (" moves " + " ".join(played) if played else ""), "go " + limit)[0]
        assert b.is_legal(chess.Move.from_uci(m)); b.push_uci(m); played.append(m)
    for fen in FENS:
        assert chess.Board(fen).is_legal(chess.Move.from_uci(e.go("position fen " + fen, "go " + limit)[0]))
    e.quit()


@native
def test_node_budget_is_a_cap_and_saving_stays_below_it():
    def spent(save):
        p = subprocess.run([str(ORCA)], text=True, capture_output=True, env={**os.environ, **TABLES}, input="\n".join(
            ["uci", f"setoption name SaveEnergy value {save}", "ucinewgame"] + [l for f in FENS[:3] for l in ("position fen " + f, "go nodes 2500")] + ["quit"]) + "\n")
        n, last = [], 0
        for l in p.stdout.splitlines():
            if m := re.search(r" nodes (\d+)", l): last = int(m[1])
            if l.startswith("bestmove"): n.append(last)
        return n
    full, some, less = spent(0), spent(50), spent(100)
    assert len(full) == len(some) == len(less) == 3 and max(full + some + less) <= 2550  # a few nodes on the way out
    assert sum(less) < sum(some) <= sum(full)


@native
@pytest.mark.parametrize("threads", [1, 4])
def test_budgets_hold_with_helper_threads(threads):
    p = subprocess.Popen([str(ORCA)], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, **TABLES})
    def go(limit):
        p.stdin.write(f"position fen {FENS[1]}\ngo {limit}\n"); p.stdin.flush(); t, nodes = time.time(), 0
        for l in p.stdout:
            if m := re.search(r" nodes (\d+)", l): nodes = int(m[1])
            if l.startswith("bestmove"): return nodes, time.time() - t
    p.stdin.write(f"setoption name Threads value {threads}\nucinewgame\n"); go("nodes 1000")
    # The best of a few: any helper that the system happens to pause adds nodes, as in Stockfish
    assert min(go("nodes 2500")[0] for _ in range(7)) <= 2500 + 50 * threads
    assert go("cputime 20000")[1] < 1 and go("movetime 20")[1] < 1
    p.stdin.write("quit\n"); p.stdin.flush(); p.wait(10)


@native
def test_answers_appear_once_while_commands_arrive():
    """Reading a command must not flush the output that a search thread is writing."""
    p = subprocess.Popen([str(W / "orca")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    guard = threading.Timer(60, p.kill); guard.start()  # lost output would block readline
    send = lambda t: (p.stdin.write(t + "\n"), p.stdin.flush())
    send("setoption name Threads value 2\nposition startpos")
    for i in range(6000):
        send("go depth 1"); ready = best = 0
        for _ in range(40): send("isready")
        while ready < 40 or not best:
            line = p.stdout.readline(); assert line, f"output was lost in search {i}"
            ready += line.startswith("readyok"); best += line.startswith("bestmove")
        assert (ready, best) == (40, 1), i
    send("quit"); guard.cancel(); assert "bestmove" not in p.stdout.read()


@native
def test_same_moves_whether_or_not_the_game_is_resent():
    """Extending the last position must give the same state as setting it up from the start."""
    moves = "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7".split()
    for k in range(2, len(moves) + 1, 2):
        e = arena.Engine(str(ORCA), TABLES)
        for i in range(0, k, 2): e.send("position startpos" + (" moves " + " ".join(moves[:i]) if i else ""))
        e.new(); e.send("position startpos moves " + " ".join(moves[:k - 1])); a = e.go("position startpos moves " + " ".join(moves[:k]), "go nodes 2500")
        e.new(); b = e.go("position startpos moves " + " ".join(moves[:k]), "go nodes 2500"); e.quit()
        assert a == b


def test_benchmark_page_matches_the_raw_results():
    """Every row that names a match shows that match's numbers."""
    raw = {d["tag"]: d for d in map(json.loads, open(HERE / "results.jsonl"))}
    whole = lambda x: abs(x - round(x)) < 1e-9
    rows = 0
    for line in open(HERE / "BENCHMARKS.md"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        m = re.fullmatch(r"`([\w-]+)`", cells[-1])
        if not m: continue
        d = raw[m[1]]; elo, points, cpu, games = cells[-5:-1]; rows += 1
        shown = [float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?", elo.replace("\u2212", "-"))]
        for x, key in zip(shown, ("elo", "lo", "hi"), strict=True):
            assert abs(x - d[key]) <= (.5001 if whole(x) else .0501), (m[1], key)
        assert abs(int(points) - 100 * d["score"]) <= .5001 and int(games.replace(",", "")) == d["games"], m[1]
        assert abs(float(cpu[:-1]) - d["move_cpu_ratio"]) <= .00501, m[1]
    assert rows >= 19
