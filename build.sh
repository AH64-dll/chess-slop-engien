#!/bin/sh
# Rebuild from a clean pinned tree. Keep all local build products under .work.
set -eu
mkdir -p .work
pin=edb0d9db6731067ec50ce619ff372b463bc4dd5d
if [ ! -d .work/sf ]; then
    git clone --branch sf_19 --depth 1 https://github.com/official-stockfish/Stockfish.git .work/sf
fi
test "$(git -C .work/sf rev-parse HEAD)" = "$pin"
git -C .work/sf diff --exit-code HEAD
make -C .work/sf/src -j"${JOBS:-4}" build ARCH="${ARCH:-native}"
if ! cmp -s .work/sf/src/stockfish .work/stockfish; then
    cp .work/sf/src/stockfish .work/stockfish.new
    mv .work/stockfish.new .work/stockfish
fi
tmp=$(mktemp -d "$PWD/.work/build.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
git -C .work/sf archive HEAD > "$tmp/source.tar"
tar xf "$tmp/source.tar" -C "$tmp"
cp .work/sf/src/nn-1a298aa575a0.nnue "$tmp/src/"
case "${1:-relational}" in
    relational) cp offsets.h "$tmp/src/" ;;
    risk) cp risk_model.h "$tmp/src/" ;;
    pool|pool-frozen|carry|memo) ;;
    *) echo "usage: ./build.sh [relational, pool, pool-frozen, carry, risk or memo]" >&2; exit 2 ;;
esac
variant=${1:-relational}
if [ "$variant" = risk ]; then
    (cd "$tmp" && patch -p1 < "$OLDPWD/carry.patch")
fi
(cd "$tmp" && patch -p1 < "$OLDPWD/${variant%-frozen}.patch")
if [ "$variant" = pool ]; then
    (cd "$tmp" && patch -p1 < "$OLDPWD/pool-report.patch")
fi
make -C "$tmp/src" -j"${JOBS:-4}" build ARCH="${ARCH:-native}"
mv "$tmp/src/stockfish" ".work/$variant"
