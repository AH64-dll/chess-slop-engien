"""Profiling workload for build.sh: replays a few recorded games at a small budget, waiting
for each answer. Stockfish's own workload, `bench`, spends its time in much longer searches.
usage: pgo.py ENGINE"""
import os, subprocess, sys

p = subprocess.Popen([sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)


def ask(cmd, answer):
    p.stdin.write(cmd + "\n")
    while True:
        l = p.stdout.readline()
        if not l: sys.exit("engine died")
        if l.startswith(answer): return


ask("uci", "uciok"); p.stdin.write("setoption name Hash value 16\n")
for g in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pgo_games.txt")):
    fen, first, moves = g.strip().split(";"); moves = moves.split()
    ask("ucinewgame\nisready", "readyok")
    for i in range(int(first), len(moves) + 1, 2):
        ask("position fen " + fen + (" moves " + " ".join(moves[:i]) if i else "") + "\ngo nodes 2500", "bestmove")
p.stdin.write("quit\n"); p.stdin.flush(); p.wait()
