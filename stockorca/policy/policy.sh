#!/bin/sh
# Regenerates policy.bin: builds the collector, plays games, labels positions from inside
# the searches with deeper ones, trains. Needs jax and optax. About two hours on 4 cores
# with the defaults; the shipped weights came from this recipe (4,700 games, 3.9 million positions).
set -eu
cd "$(dirname "$0")/.."; here=$PWD; W=$(cd ../.work && pwd); py=${PYTHON:-python3}; J=$(nproc)
pairs=${PAIRS:-2350}; nodes=${NODES:-2000}; d=$W/policy; export ORCA_PRIOR=$W/prior.bin
rm -rf "$d"; mkdir -p "$d"
sh build.sh tree "$d/src"; (cd "$d/src" && patch -p1 < "$here/policy/collect.patch")
make -C "$d/src/src" -j"$J" build ARCH="${ARCH:-native}" COMP="${COMP:-clang}"; cp "$d/src/src/stockfish" "$d/polgen"
play() { # name, pairs, seed
    $py arena.py "$d/polgen" "$d/polgen" --aenv ORCA_PRIOR="$ORCA_PRIOR" ORCA_SAMPLE="$d/s.$1" \
        --benv ORCA_PRIOR="$ORCA_PRIOR" ORCA_SAMPLE="$d/s.$1" --pairs "$2" --seed "$3" --limit "go nodes 2500"
    cat "$d/s.$1".* | grep -aE '^[^|]+\|[0-9]+\|([0-9]+:-?[0-9]+ )+$' > "$d/$1.txt"
    rm "$d/s.$1".*; split -n "l/$J" -d "$d/$1.txt" "$d/$1.part"
    for p in "$d/$1".part*; do "$d/polgen" "policydata $p $p.rec $nodes" > /dev/null & done; wait
}
play val 80 5002; play train "$pairs" 5001
$py policy/policy.py train "$d/train.part*.rec" "$d/val.part*.rec" "$W/policy-new.bin"
