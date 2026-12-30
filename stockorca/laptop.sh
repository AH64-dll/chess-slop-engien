#!/bin/sh
# Everything that only the project's own laptop can answer, in one go: builds the engines,
# measures joules per move and plays the 4 ms matches there. About an hour. Plug it in and
# leave it alone meanwhile. Started again, it goes on after the last finished step.
#   stockorca/laptop.sh [OUT.jsonl]
# Seeds, settings (or the rule for them) and numbers of games were fixed before anything ran on the laptop. No other
# match used seeds 9136 and 9137. Node budgets are not played again: those games are the same
# on every machine (results.jsonl). QUICK=1 only checks that everything works.
set -eu
cd "$(dirname "$0")/.."; W=$PWD/.work; mkdir -p "$W"; quick=${QUICK:-}; pairs=${quick:+20}; pairs=${pairs:-5000}
out=${1:-$W/laptop${quick:+-quick}.jsonl}; case $out in /*) ;; *) out=$PWD/$out ;; esac
if [ -z "${AWAKE:-}" ] && systemd-inhibit --no-ask-password --what=sleep:idle true 2>/dev/null; then
    export AWAKE=1; exec systemd-inhibit --what=sleep:idle --why="chess matches" "$PWD/stockorca/laptop.sh" "$out"
fi
for t in git make patch xz curl python3 c++; do command -v $t >/dev/null || { echo "Please install $t first."; exit 1; }; done
for f in /sys/class/power_supply/*/online; do
    [ -f "$f" ] && on="${on:-}$(cat "$f")"
done
case ${on:-1} in *1*) ;; *) echo "Running on battery. Please plug the laptop in and start again."; exit 1 ;; esac

py=$W/venv-laptop/bin/python; book=$W/UHO_Lichess_4852_v1.epd
sum=$(sha256sum "$book" 2>/dev/null | cut -c1-64 || true)
if [ "$sum" != 7a7f6470615a69c6cf23d565417701d38732876f480af90d67b42abade35644a ]; then
    echo "== Opening book"; curl -fsSL -o "$book.zip" https://raw.githubusercontent.com/official-stockfish/books/master/UHO_Lichess_4852_v1.epd.zip
    python3 -m zipfile -e "$book.zip" "$W"; rm "$book.zip"
    [ "$(sha256sum "$book" | cut -c1-64)" = 7a7f6470615a69c6cf23d565417701d38732876f480af90d67b42abade35644a ] || { echo "The book is not the one of the other matches."; exit 1; }
fi
if ! "$py" -c 'import chess' 2>/dev/null; then
    echo "== Python packages"
    if command -v uv >/dev/null; then uv venv -q --clear "$W/venv-laptop"; uv pip install -q --python "$py" chess==2.0.0
    else python3 -m venv "$W/venv-laptop"; "$py" -m pip install -q chess==2.0.0; fi
fi
rev=$(git log -1 --format=%h -- stockorca/stockorca.patch stockorca/tuned.json stockorca/gears.json stockorca/parametrize.py stockorca/prior.bin.xz stockorca/policy.bin.xz stockorca/build.sh)
if [ "$(cat "$W/orca.rev" 2>/dev/null)" != "$rev" ]; then
    echo "== Building, 5 to 10 minutes (log: $W/build.log)"
    stockorca/build.sh >"$W/build.log" 2>&1 || { tail -20 "$W/build.log"; exit 1; }
    tail -4 "$W/build.log"; echo "$rev" >"$W/orca.rev"
fi

have() { grep -q "\"$1\": \"$2\"" "$out" 2>/dev/null; }
cd stockorca
# One CPU per physical core, without the first, which the system uses most; at most four
cpus=$(cat /sys/devices/system/cpu/cpu*/topology/thread_siblings_list | sed 's/[-,].*//' | sort -nu | sed 1d | head -4 | paste -sd,)
[ -n "$cpus" ] || cpus=0; n=$(echo "$cpus" | tr , '\n' | wc -l)
have test machine || "$py" - "$cpus" "$rev" >>"$out" <<'P'
import glob, json, platform, re, sys
r = lambda p: next((open(f).read().strip() for f in glob.glob(p)), None)
print(json.dumps(dict(test="machine", cpu=re.search(r"model name\s*: (.*)", open("/proc/cpuinfo").read())[1], kernel=platform.release(),
    governor=r("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"), profile=r("/sys/firmware/acpi/platform_profile"), match_cpus=sys.argv[1], commit=sys.argv[2])))
P
# How much the engine may save at 4 ms depends on how fast the machine is; no result plays a part
if [ -f "$out" ] && ! have test speed && grep -q 'half-4ms"' "$out"; then  # from before this rule: only that part is done again
    cp "$out" "$out.old"; grep -v 'half-4ms"' "$out.old" >"$out" || true
fi
have test speed || "$py" energy.py --speed "$cpus" >>"$out"
save=$(sed -n 's/.*"test": "speed".*"SaveEnergy": \([0-9]*\).*/\1/p' "$out"); echo "Energy-saving mode at 4 ms uses SaveEnergy $save"
echo "== Energy, about 15 minutes"
for t in strength-2500n strength-4ms half-2500n half-4ms; do
    [ $t = half-4ms ] && s="--save-energy $save" || s=
    have test $t || "$py" energy.py $t $s --out "$out" ${quick:+--games 4 --pairs 2}
done
m() { # tag, seed, SaveEnergy
    have tag "$1" || "$py" arena.py "$W/orca" "$W/orca-base" --aenv ORCA_PRIOR="$W/prior.bin" ORCA_POLICY="$W/policy.bin" --aopt SaveEnergy="$3" \
        --tag "$1" --seed "$2${quick:+0}" --pairs $pairs --workers "$n" --cpus "$cpus" --limit "go movetime 4" >>"$out"
}
echo "== Two matches of 10,000 games at 4 ms per move, about 20 minutes each"
m laptop-strength-4ms 9136 10
m laptop-half-4ms     9137 "$save"
"$py" - "$out" results.jsonl <<'P'
import json, sys
d = {x.get("test") or x["tag"]: x for x in map(json.loads, open(sys.argv[1]))}
r = {x["tag"]: x for x in map(json.loads, open(sys.argv[2]))}
print("\n== Result on", d["machine"]["cpu"])
for name, test, m, elo, most in (
        ("+100 Elo, 2,500 nodes", "strength-2500n", r["r2-strength-2500n"], 100, 1), ("+100 Elo, 4 ms", "strength-4ms", d["laptop-strength-4ms"], 100, 1),
        ("Half energy, 2,500 nodes", "half-2500n", r["x-half-2500n-90"], -5, .5), ("Half energy, 4 ms", "half-4ms", d["laptop-half-4ms"], -5, .5)):
    e = d[test].get("energy"); ok = [m["lo"] >= elo, bool(e) and e[2] <= most]
    print(f"{name:25s} Elo {m['elo']:+.1f} ({m['lo']:+.1f} to {m['hi']:+.1f}), energy", "%.3f (%.3f to %.3f)" % tuple(e) if e else "not measured: no sensor",
          "-> TARGET MET" if all(ok) else "-> not shown:" + (" Elo" if not ok[0] else "") + (" energy" if not ok[1] else ""))
P
echo "All numbers: $out"
