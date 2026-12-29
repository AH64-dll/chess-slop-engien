#!/bin/sh
# The confirmation matches of the engine with gears. Seeds from 9101 on were used by no
# development match. Conditions, seeds and numbers of games were fixed before the first of
# them was played, and every result is kept. Needs build.sh, and the books in .work.
#   confirm.sh [OUT.jsonl]      four to five hours on 4 quiet cores; goes on where it stopped
# Commit c0d0462, without gears, had the same matches on seeds 9001 to 9015.
set -eu
cd "$(dirname "$0")"; W=$(cd ../.work && pwd); py=${PYTHON:-python3}; out=${1:-$W/confirm2.jsonl}
T="ORCA_PRIOR=$W/prior.bin ORCA_POLICY=$W/policy.bin"
balanced=${BALANCED_BOOK:-$W/books/x_noob_3moves/noob_3moves.epd}
m() { # tag, seed, pairs, limit, SaveEnergy, more arena options
    t=$1 s=$2 n=$3 l=$4 e=$5; shift 5
    grep -q "\"tag\": \"$t\"" "$out" 2>/dev/null && return  # already played
    $py arena.py "$W/orca" "$W/orca-base" --aenv $T --aopt SaveEnergy="$e" --tag "$t" --seed "$s" --pairs "$n" --limit "go $l" "$@" | tee -a "$out"
}
# The two targets, under the two conditions this project has used from the start
m r2-strength-2500n 9101 5000 "nodes 2500" 0
m r2-strength-4ms   9102 5000 "movetime 4" 10
m r2-half-2500n     9103 5000 "nodes 2500" 85
m r2-half-4ms       9104 5000 "movetime 4" 78
# 4 ms on the project's laptop is about 5.5 ms on the machine that plays these matches
m r2-strength-5ms   9105 2000 "movetime 5" 10
m r2-strength-6ms   9106 2000 "movetime 6" 10
# Do they depend on ending games early, or on unbalanced openings?
m r2-strength-2500n-to-mate 9107 1000 "nodes 2500" 0 --win-cp 99999 --draw-plies 99999
m r2-half-2500n-to-mate     9108 1000 "nodes 2500" 85 --win-cp 99999 --draw-plies 99999
ORCA_BOOK=$balanced m r2-strength-2500n-balanced 9109 1500 "nodes 2500" 0
ORCA_BOOK=$balanced m r2-half-2500n-balanced     9110 1500 "nodes 2500" 85
# Control: Stockfish against itself
grep -q '"tag": "r2-control"' "$out" || $py arena.py "$W/orca-base" "$W/orca-base" --tag r2-control --seed 9111 --pairs 1000 --limit "go nodes 2500" | tee -a "$out"
# How far does it carry? The gears are there for the last four
m r2-nodes-1000   9112 1000 "nodes 1000" 0
m r2-nodes-5000   9113 1000 "nodes 5000" 0
m r2-nodes-10000  9114 1000 "nodes 10000" 0
m r2-nodes-25000  9115 1000 "nodes 25000" 0
m r2-25ms         9116 1000 "movetime 25" 0
m r2-nodes-100000 9117 700 "nodes 100000" 0
