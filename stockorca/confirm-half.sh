#!/bin/sh
# Energy-saving mode at 4 ms on faster machines: 5 and 6 ms here stand for them. The settings follow
# half_setting() in energy.py, and were fixed with the seeds before the first of these games.
set -eu
cd "$(dirname "$0")"; W=$(cd ../.work && pwd); py=${PYTHON:-python3}; out=${1:-$W/confirm-half.jsonl}
for x in "5 9144 74" "6 9145 68"; do
    set -- $x; grep -q "\"seed\": $2," "$out" 2>/dev/null && continue
    $py arena.py "$W/orca" "$W/orca-base" --aenv ORCA_PRIOR="$W/prior.bin" ORCA_POLICY="$W/policy.bin" --aopt SaveEnergy="$3" \
        --tag "half-$1ms" --seed "$2" --pairs 5000 --limit "go movetime $1" | tee -a "$out"
done
