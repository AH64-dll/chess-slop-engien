# Benchmarks against Stockfish 19

How strong is Stock Orca, how was that measured, and what does it not show? For how the engine works,
see [STRUCTURE.md](STRUCTURE.md).

## The short answer

- **At very short thinking times it is clearly stronger than Stockfish 19**: +132 Elo at 4 ms per move and
  +171 Elo at 2,500 positions per move, on one thread.
- **With half the CPU time it is still ahead there.**
- **The lead shrinks as the thinking time grows.** Around 0.1 seconds per move it is small or gone,
  depending on the test.
- **Normal games were not tested**, nor were newer versions of Stockfish or other engines.
- **Real energy has not been measured yet**, only CPU time.

## How to read the tables

- **Elo** is the usual measure of strength. 0 means equal. +100 means about 64 points from 100 games, +171 about
  73 points (a win is one point, a draw half).
- **95% range** is the uncertainty from the limited number of games. If it includes 0, no difference is shown.
- **CPU time** is Stock Orca's divided by Stockfish's, for its moves. 0.500× means half.
- **Raw data** is the name of the match in [results.jsonl](results.jsonl).
- `SaveEnergy` is Stock Orca's setting for stopping early: 0 is off, higher saves more.

## Full strength

| Budget per move | `SaveEnergy` | Elo against Stockfish 19 (95% range) | Points per 100 games | CPU time | Games | Raw data |
|---|---:|---:|---:|---:|---:|---|
| **2,500 positions** | 0 | **+171** (+165 to +176) | 73 | 0.97× | 10,000 | `r2-strength-2500n` |
| **4 ms** | 10 | **+132** (+127 to +138) | 68 | 0.89× | 10,000 | `r2-strength-4ms` |
| 5 ms | 10 | **+116** (+108 to +125) | 66 | 0.88× | 4,000 | `r2-strength-5ms` |
| 6 ms | 10 | **+115** (+107 to +123) | 66 | 0.87× | 4,000 | `r2-strength-6ms` |

The project's first target was +100 Elo for no more energy. In CPU time it is met here.

## Saving energy

| Budget per move | `SaveEnergy` | Elo against Stockfish 19 (95% range) | Points per 100 games | CPU time | Games | Raw data |
|---|---:|---:|---:|---:|---:|---|
| **2,500 positions** | 85 | **+51** (+46 to +56) | 57 | 0.487× | 10,000 | `r2-half-2500n` |
| 2,500 positions | 90 | **+37** (+32 to +42) | 55 | 0.467× | 10,000 | `x-half-2500n-90` |
| **4 ms** | 78 | **+43** (+38 to +48) | 56 | 0.499× | 10,000 | `r2-half-4ms` |
| 4 ms | 81 | **+25** (+20 to +30) | 54 | 0.469× | 10,000 | `x-half-4ms-81` |
| 4 ms | 84 | **+0.3** (−4 to +5) | 50 | 0.441× | 10,000 | `x-half-4ms-84` |
| 5 ms | 74 | **+14** (+10 to +19) | 52 | 0.479× | 10,000 | `half-5ms` |
| 6 ms | 68 | **+7** (+3 to +12) | 51 | 0.495× | 10,000 | `half-6ms` |

The second target was half the energy while losing at most 5 Elo. In CPU time it is met in all of these. The setting
matters: 81 is right at 4 ms, but at 6 ms it stops too early and loses 28 Elo.

5 and 6 ms here stand for 4 ms on a faster computer. The longer the search, the more a given setting saves
and the more it loses, so a faster computer needs a lower setting. `laptop.sh` picks it from the measured speed.

## Longer searches

All at full strength (`SaveEnergy` 0).

| Budget per move | Elo against Stockfish 19 (95% range) | Points per 100 games | CPU time | Games | Raw data |
|---|---:|---:|---:|---:|---|
| 1,000 positions | **+206** (+192 to +221) | 77 | 0.87× | 2,000 | `r2-nodes-1000` |
| 5,000 positions | **+109** (+98 to +120) | 65 | 1.02× | 2,000 | `r2-nodes-5000` |
| 10,000 positions | **+71** (+61 to +81) | 60 | 1.04× | 2,000 | `r2-nodes-10000` |
| 25,000 positions | **+31** (+23 to +40) | 54 | 1.01× | 2,000 | `r2-nodes-25000` |
| 25 ms | **+27** (+19 to +36) | 54 | 1.01× | 2,000 | `r2-25ms` |
| 100,000 positions | **+17** (+7 to +26) | 52 | 1.04× | 1,400 | `r2-nodes-100000` |

Two smaller matches during development, not part of the final tests, went further:

| Per move | Elo against Stockfish 19 (95% range) | Games |
|---|---:|---:|
| 100 ms | +3 (−9 to +16) | 696 |
| 400 ms | +8 (−8 to +23) | 456 |

Neither shows a difference. Nothing longer has been played. From 5,000 positions on, Stock Orca uses 1 to 4% more
CPU time than Stockfish for the same number of positions, which is worth a few Elo.

## Four threads

| Per move | `SaveEnergy` | Elo against Stockfish 19 (95% range) | Points per 100 games | CPU time | Games | Raw data |
|---|---:|---:|---:|---:|---:|---|
| 4 ms | 10 | **+63** (+53 to +73) | 59 | 0.97× | 2,000 | `threads4-4ms` |
| 25 ms | 0 | **+10** (−0.3 to +21) | 51 | 1.01× | 1,200 | `threads4-25ms` |

The lead is smaller than with one thread, and at 25 ms none is shown. The engine was tuned with one thread only.

## Could something else explain the result?

| Question | Test | Result |
|---|---|---|
| Is the match program fair? | Stockfish 19 against itself | exactly even over 2,000 games |
| Do games ended early favour one side? | Played to the end: 2,500 positions | **+182** (+169 to +196) at full strength, **+53** (+42 to +65) saving energy |
| Do the openings matter? | Other, balanced openings: 2,500 positions | **+192** (+181 to +203) at full strength, **+69** (+60 to +78) saving energy, for 0.503× the CPU time |
| Would any engine look good with half the time? | The previous version with a plain fixed budget of the same CPU time | **−50** (−60 to −41): no, stopping at the right moment makes the difference |
| Was Stockfish built badly? | It uses the same compiler and optimisation | our build of it is 1.1% faster than the usual one |
| Do matches in milliseconds repeat? | The 4 ms match again on other openings | **+129** (+124 to +134) |

Matches in milliseconds vary by a few Elo more than their range says, because the speed of the machine varies.
Matches with a number of positions do not depend on it.

## Progress between versions

| Version | 2,500 positions | 4 ms |
|---|---:|---:|
| 1: learned starting tables only | +20 (+11 to +28) | +6 (−3 to +16) |
| 2: tuning, move-guessing head, early stopping (commit c0d0462) | +148 (+143 to +154) | +105 (+100 to +110) |
| 3: more tuning, gears (current) | +171 (+165 to +176) | +132 (+127 to +138) |

The step from 2 to 3 at 4 ms is smaller than it looks. On the same openings version 2 scored
+111 (+106 to +116) against +129 (+124 to +134), and in a direct match version 3 leads by only
+6 (+2 to +11).

## How the matches were played

- **Opponent:** Stockfish 19 (release `sf_19`), unchanged, with its own evaluation network.
- **Same conditions for both:** one thread, 16 MB of hash memory, the same budget per move, the same compiler.
- **Openings:** from Stockfish's own test book `UHO_Lichess_4852_v1`. Each opening is played twice with colours swapped, and
  the pair counts as one result.
- **End of a game:** a win when the score reaches 7 pawns and stays there for 6 half-moves, a draw when it stays within 0.08
  pawns of equal for 12 half-moves after move 40, or at 400 half-moves.
- **Fixed in advance:** the main matches, their settings and their openings were written down in [confirm.sh](confirm.sh) and
  [confirm-half.sh](confirm-half.sh) before their first game, and every one of their results is shown here or in the raw data. The matches named `x-…`, `threads4-…` and
  `control-fixed-budget` were added later.
- **Computer:** one virtual Intel Xeon with 4 cores and AVX-512, where Stockfish 19 searches about 4,200 to 4,700
  positions in 4 ms. The project's laptop is 20 to 30% faster, so 4 ms there is like 5 to 5.5 ms here.

## What is not shown

- **Energy.** There was no power sensor. [laptop.sh](laptop.sh) measures it on the project's laptop.
- **Normal thinking times**, seconds per move or a game clock.
- **Other opponents**: newer Stockfish versions and other engines such as Reckless.
- **Other computers.** Everything was played on one machine.

A fair summary is: *a Stockfish 19 derivative that beats Stockfish 19 by over 100 Elo at 4 ms per move on one thread.*

## Repeat it

Needs Python with `pip install chess numpy`, and `UHO_Lichess_4852_v1.epd` from
[official-stockfish/books](https://github.com/official-stockfish/books) unzipped into `.work`. The balanced openings are `noob_3moves.epd`.

```sh
stockorca/build.sh                             # builds both engines, about 5 minutes
stockorca/confirm.sh out.jsonl                 # the main matches, four to five hours on 4 cores
python3 -m pytest -q tests/test_stockorca.py   # the engine's own tests
```

On a laptop with a power sensor one command does everything, including real energy, in about an hour:

```sh
stockorca/laptop.sh
```

A match of your own, here 200 games at 4 ms:

```sh
python3 stockorca/arena.py .work/orca .work/orca-base --pairs 100 --limit "go movetime 4" \
    --aenv ORCA_PRIOR=.work/prior.bin ORCA_POLICY=.work/policy.bin --aopt SaveEnergy=10
```

What was tried on the way, including everything that failed, is in [EXPERIMENTS.md](EXPERIMENTS.md).
