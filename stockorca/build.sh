#!/bin/sh
# Builds, under ../.work: orca-base (stock Stockfish 19, PGO), orca (patched, PGO)
# and orca-tune (search constants exposed as UCI options). Same compiler and flags.
set -eu
cd "$(dirname "$0")/.."
here=$PWD/stockorca; W=$PWD/.work; J=${JOBS:-4}
pin=edb0d9db6731067ec50ce619ff372b463bc4dd5d
mkdir -p "$W"
[ -d "$W/sf" ] || git clone --branch sf_19 --depth 1 https://github.com/official-stockfish/Stockfish.git "$W/sf"
test "$(git -C "$W/sf" rev-parse HEAD)" = "$pin"
[ -f "$W/sf/src/nn-1a298aa575a0.nnue" ] || make -C "$W/sf/src" net
xz -dc "$here/prior.bin.xz" > "$W/prior.bin"
one() { # name, patched?, tunable?
    t=$(mktemp -d "$W/build.XXXXXXXX")
    git -C "$W/sf" archive HEAD | tar x -C "$t"
    cp "$W/sf/src/nn-1a298aa575a0.nnue" "$t/src/"
    [ "$2" = 0 ] || (cd "$t" && patch -p1 < "$here/stockorca.patch")
    f=
    # Must go through CXXFLAGS: profile-build overwrites EXTRACXXFLAGS.
    [ "$3" = 0 ] || { python3 "$here/parametrize.py" "$t/src"; f=-DORCA_TUNE; }
    CXXFLAGS=$f make -C "$t/src" -j"$J" profile-build ARCH="${ARCH:-native}" COMP="${COMP:-gcc}"
    mv "$t/src/stockfish" "$W/$1"; rm -rf "$t"
}
one orca-base 0 0; one orca 1 0; one orca-tune 1 1
for e in orca-base orca orca-tune; do "$W/$e" bench 2>&1 | grep "Nodes searched"; done  # all 2497913
