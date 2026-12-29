#!/bin/sh
# The confirmation matches behind the README. Seeds from 9001 on were used by no
# development match. Conditions, seeds and numbers of games were fixed before the first of
# them was played, and every result is kept. Needs build.sh, and the books in .work.
#   confirm.sh [OUT.jsonl]      under three hours on 4 quiet cores
set -eu
cd "$(dirname "$0")"; W=$(cd ../.work && pwd); py=${PYTHON:-python3}; out=${1:-$W/confirm.jsonl}
T="ORCA_PRIOR=$W/prior.bin ORCA_POLICY=$W/policy.bin"
balanced=${BALANCED_BOOK:-$W/books/x_noob_3moves/noob_3moves.epd}
m() { # tag, seed, pairs, limit, SaveEnergy, more arena options
    t=$1 s=$2 n=$3 l=$4 e=$5; shift 5
    grep -q "\"tag\": \"$t\"" "$out" 2>/dev/null && return  # already played
    $py arena.py "$W/orca" "$W/orca-base" --aenv $T --aopt SaveEnergy="$e" --tag "$t" --seed "$s" --pairs "$n" --limit "go $l" "$@" | tee -a "$out"
}
# The two targets, under the two conditions this project has used from the start
m strength-2500n 9001 5000 "nodes 2500" 0
m strength-4ms   9002 5000 "movetime 4" 10
m half-2500n     9003 5000 "nodes 2500" 85
m half-4ms       9004 5000 "movetime 4" 78
# Do they depend on ending games early, or on unbalanced openings?
m strength-2500n-to-mate 9005 1000 "nodes 2500" 0 --win-cp 99999 --draw-plies 99999
m half-2500n-to-mate     9006 1000 "nodes 2500" 85 --win-cp 99999 --draw-plies 99999
ORCA_BOOK=$balanced m strength-2500n-balanced 9007 1500 "nodes 2500" 0
ORCA_BOOK=$balanced m half-2500n-balanced     9008 1500 "nodes 2500" 85
# Control: Stockfish against itself
grep -q '"tag": "control"' "$out" || $py arena.py "$W/orca-base" "$W/orca-base" --tag control --seed 9009 --pairs 1000 --limit "go nodes 2500" | tee -a "$out"
# How far does it carry?
m nodes-1000   9011 1000 "nodes 1000" 0
m nodes-5000   9012 1000 "nodes 5000" 0
m nodes-10000  9013 1000 "nodes 10000" 0
m nodes-25000  9014 750 "nodes 25000" 0
m nodes-100000 9015 400 "nodes 100000" 0
