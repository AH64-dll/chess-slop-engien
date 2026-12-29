#!/bin/sh
# Builds, under ../.work:
#   orca-base   unmodified Stockfish 19, with its own profile build
#   orca        patched, with the constants of tuned.json (small trees) and gears.json
#               (large ones) compiled in
#   orca-tune   patched, with every constant a UCI option, for spsa.py
# All three use the same compiler: clang if it is installed, because it makes stock
# Stockfish faster too. The patched engines are profiled on short games (pgo.py), and
# orca goes through BOLT if llvm-bolt works here.
#   build.sh tree DIR    only writes the patched source to DIR
set -eu
cd "$(dirname "$0")/.."
here=$PWD/stockorca; W=$PWD/.work; J=${JOBS:-$(nproc)}; py=${PYTHON:-python3}
pin=edb0d9db6731067ec50ce619ff372b463bc4dd5d; net=nn-1a298aa575a0.nnue
[ -n "${COMP:-}" ] || { if command -v clang++ >/dev/null && command -v llvm-profdata >/dev/null; then COMP=clang; else COMP=gcc; fi; }
mkdir -p "$W"
[ -d "$W/sf" ] || git clone --branch sf_19 --depth 1 https://github.com/official-stockfish/Stockfish.git "$W/sf"
test "$(git -C "$W/sf" rev-parse HEAD)" = "$pin"
[ -f "$W/sf/src/$net" ] || make -C "$W/sf/src" net
for f in prior policy; do xz -dc "$here/$f.bin.xz" > "$W/$f.bin"; done

tree() { # directory, patched?
    mkdir -p "$1"; git -C "$W/sf" archive HEAD | tar x -C "$1"; cp "$W/sf/src/$net" "$1/src/"
    [ "$2" = 0 ] || (cd "$1" && patch -s -p1 < "$here/stockorca.patch")
}
if [ "${1:-}" = tree ]; then tree "$2" 1; exit; fi

one() { # name, patched?, tunable?
    t=$(mktemp -d "$W/build.XXXXXXXX"); tree "$t" "$2"
    set -- "$@" ARCH="${ARCH:-native}" COMP="$COMP"
    if [ "$2" = 0 ]; then
        make -C "$t/src" -j"$J" profile-build "$4" "$5"
    else
        # Flags must go through CXXFLAGS and LDFLAGS: profile-build overwrites EXTRACXXFLAGS
        "$py" "$here/parametrize.py" "$t/src" "$here/tuned.json" "$here/gears.json"; f=; [ "$3" = 0 ] || f=-DORCA_TUNE
        ORCA_PRIOR=$W/prior.bin ORCA_POLICY=$W/policy.bin CXXFLAGS=$f LDFLAGS=-Wl,--emit-relocs \
            make -C "$t/src" -j"$J" profile-build "$4" "$5" PGOBENCH="$py $here/pgo.py ./stockfish"
        [ "$3" = 1 ] || bolt "$t/src/stockfish"
    fi
    mv "$t/src/stockfish" "$W/$1"; rm -rf "$t"
}
bolt() { # lays out the code by how often it runs; worth 1-2% CPU. Skipped if it fails.
    b=$(command -v llvm-bolt || ls /usr/bin/llvm-bolt-[0-9]* 2>/dev/null | tail -1) || return 0; [ -n "$b" ] || return 0
    v=$(basename "$(dirname "$(dirname "$(readlink -f "$b")")")")  # Debian needs llvm-NN/lib spelled out
    for lib in "" "--runtime-instrumentation-lib=$v/lib/libbolt_rt_instr.a"; do
        "$b" "$1" -instrument $lib -instrumentation-file="$1.fdata" -o "$1.i" >/dev/null 2>&1 || continue
        ORCA_PRIOR=$W/prior.bin ORCA_POLICY=$W/policy.bin "$py" "$here/pgo.py" "$1.i" || return 0
        "$b" "$1" -data="$1.fdata" -o "$1.b" -reorder-blocks=ext-tsp -reorder-functions=hfsort+ -split-functions \
            -split-all-cold >/dev/null 2>&1 && mv "$1.b" "$1" && echo "BOLT applied" && return 0
    done
    echo "BOLT did not work, going on without it"
}
one orca-base 0 0; one orca 1 0; one orca-tune 1 1

# Checks: the untuned engine without tables searches like Stockfish, apart from the changes that
# -DORCA_STOCK turns off (see test_stockorca.py)
for e in orca-base orca orca-tune; do printf '%s ' $e; "$W/$e" bench 2>&1 | grep "Nodes searched"; done
