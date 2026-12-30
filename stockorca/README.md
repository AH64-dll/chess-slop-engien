# Stock Orca

A Stockfish 19 derivative for **very small search budgets**: a few thousand nodes, or a
few milliseconds, per move on one thread.

## Result

| Budget per move, one thread | `SaveEnergy` | Games | Elo against Stockfish 19 (95% CI) | CPU time against Stockfish 19 |
|---|---:|---:|---:|---:|
| **Full strength**, 2,500 nodes | 0 | 10,000 | **+170.6 (+165.0 to +176.3)** | 0.97× |
| **Full strength**, 4 ms | 10 | 10,000 | **+132.3 (+127.1 to +137.5)** | 0.89× |
| **Saving energy**, 2,500 nodes | 85 | 10,000 | **+50.8 (+45.8 to +56.0)** | **0.487×** |
| **Saving energy**, 4 ms | 78 | 10,000 | **+42.9 (+38.1 to +47.7)** | **0.499×** |
| Saving more, 2,500 nodes * | 90 | 10,000 | +37.0 (+32.0 to +42.1) | 0.467× |
| Saving more, 4 ms * | 81 | 10,000 | +25.0 (+20.2 to +29.8) | 0.469× |

\* Added after the other matches, because 0.499× leaves no margin below one half. Going on to
84 at 4 ms uses up the lead: +0.3 (-4.4 to +5.0) for 0.441× the CPU time.

**On a faster machine** energy-saving mode needs a lower setting at 4 ms, because a longer search saves
more and loses more at the same one: 81 scores -15.3 (-22.5 to -8.1) at 5 ms and -28.5 (-35.6 to -21.4)
at 6 ms. `energy.py` and `laptop.sh` therefore choose it by the number of nodes that Stockfish gets in
4 ms. The rule was fixed first and then tested on new openings, 10,000 games each
([confirm-half.sh](confirm-half.sh)): **+14.4 (+9.7 to +19.1)** at 5 ms with setting 74 for 0.479× the
CPU time, and **+7.4 (+2.9 to +12.0)** at 6 ms with setting 68 for 0.495×.

Both engines get the same limit. Stock Orca uses less CPU time because it costs less per node
and, with `SaveEnergy`, stops early when a move is settled.

The project's targets were +100 Elo for the same energy, or half the energy within 5 Elo.
At these budgets both are met **in CPU time**. The first version, which had only the learned
starting tables, scored +19.7 and +6.3 at full strength; the second, commit c0d0462, scored
+148.4 and +105.1.

The matches were fixed in [confirm.sh](confirm.sh) before the first one was played, on seeds
that no earlier test had used; every one of them is in [results.jsonl](results.jsonl).

**What this does not show:**

- **Energy.** There was no power meter, so "half the energy" is half the CPU time. To
  measure it, run [laptop.sh](laptop.sh) on a machine with a power sensor.
- **Normal thinking times.** The lead shrinks as the budget grows, and nothing above 100,000 nodes is confirmed:

  | Nodes per move | Games | Elo (95% CI), full strength | Previous version |
  |---:|---:|---:|---:|
  | 1,000 | 2,000 | +206.3 (+192.0 to +221.2) | +199.1 |
  | 2,500 | 10,000 | +170.6 (+165.0 to +176.3) | +148.4 |
  | 5,000 | 2,000 | +108.7 (+98.1 to +119.5) | +86.3 |
  | 10,000 | 2,000 | +71.0 (+61.1 to +81.0) | +58.8 |
  | 25,000 | 2,000 | +31.0 (+22.5 to +39.5) | +20.0 |
  | 100,000 | 1,400 | +16.6 (+7.2 to +26.2) | -8.3 |

  At 25 ms per move it is +27.2 (+18.5 to +35.8) in 2,000 games. From 5,000 nodes on, Stock Orca uses
  1 to 4% more CPU time than Stockfish for the same nodes, which is worth a few Elo. The repository's
  conclusion about Stockfish 19 at normal thinking times stands.
- **Several threads.** The lead is smaller there, probably because four threads search more nodes in
  the same time, and part of the saving per move works only with one. With four threads each, against Stockfish 19: +62.7 (+52.9 to +72.6) at 4 ms per move in 2,000
  games, and +10.1 (-0.3 to +20.6) at 25 ms in 1,200, which does not show a lead. The constants were
  tuned with one thread only. Up to commit e2290dc about one answer in
  a thousand with several threads was printed twice or lost. That is fixed. It could not happen with one
  thread and a small budget; in the longer matches it would have ended the match with an illegal move, and
  none ended so. The fix changes no move (same benchmark signature), so the matches were not played again.
- **Other computers.** All matches ran on one machine, a virtual Intel Xeon with AVX-512. Games with a
  budget of nodes are the same everywhere, but 4 ms is a larger budget on a faster processor: about
  4,200 Stockfish nodes there, and about 5,500 on this project's reference laptop, which is 31% faster in
  Stockfish's benchmark. Such larger budgets were played here too: +116.4 (+108.3 to +124.6) at 5 ms and
  +115.0 (+107.1 to +123.0) at 6 ms, 4,000 games each, so a lead above +100 at 4 ms is likely on the
  laptop too. It has not been played there; [laptop.sh](laptop.sh) does that and measures the energy.

**Checks.** What else could explain the result?

- *Ending games early:* played to the end, it is +182.4 (+169.2 to +196.1) at full strength and +53.2 (+41.5 to +65.0) saving energy.
- *Unbalanced openings:* with balanced ones it is +191.9 (+181.3 to +202.9) and +69.4 (+60.4 to +78.4), the latter with 0.503× the CPU time.
- *Is it only that Stockfish wastes the second half of its budget?* No. With a fixed budget of 1,300
  nodes, which costs the same CPU time as the third row, the previous version scored -50.1 (-59.7 to -40.7). Stopping
  at the right moment makes the difference. (Not repeated for this version.)
- *The compiler:* the build recipe used here makes the original Stockfish 19 only 1.1% faster.
- *Better conditions than last time?* Partly, at 4 ms. Both versions were played again, with the
  same Stockfish 19 (added after the other matches):

  | 4 ms, `SaveEnergy` 10 | Previous version | This version |
  |---|---:|---:|
  | Its own confirmation | +105.1 (+100.1 to +110.2) | +132.3 (+127.1 to +137.5) |
  | Again, on the previous version's openings | +111.3 (+106.2 to +116.5) | +129.2 (+124.0 to +134.4) |
  | Again, on this version's openings (4,000 games) | +119.1 (+110.9 to +127.4) | |

  On the same openings the gain is thus 13 to 18 Elo, not 27, and in a direct match against the previous
  version it is only +6.2 (+1.7 to +10.6). The previous version's results differ by more than chance easily
  explains, so allow a few Elo more than the intervals say for any match on the clock. Games with
  a budget of nodes do not depend on it.
- *The match program:* Stockfish against itself split all 1,000 pairs, as identical engines must.

## Where the strength comes from

1. **A search that knows when to stop** (`SaveEnergy`). With a fixed budget the last pass is
   usually cut off halfway: it takes 37% of the nodes and changes the move 4.5% of the time.
   After every pass a small rule looks at how settled the search is (how long the best move
   has stood, how much of the effort went into it, how the score moved) and decides whether
   another pass is worth it. No move ever gets more than the normal budget.
2. **189 constants tuned for this budget.** Stockfish's own are tuned for budgets tens to
   hundreds of times larger. Four self-play tuning runs (SPSA) of 124,000 game pairs changed them, with CPU
   time as part of the objective.
3. **A move-guessing head.** The features that the evaluation network has computed anyway
   go through one small extra layer that scores all quiet moves. It was trained on 3.9 million
   positions from self-play.
4. **Learned starting tables.** Stockfish starts each game with empty move-ordering tables.
   At 2,500 nodes they never fill, so they start from averages over self-play.
5. **Starting where the last search ended.** The hash table still knows the position, so the
   search begins a few plies deep instead of at depth 1.
6. **Less overhead per move.** No thread hand-off, one line of output, no replaying of the
   whole game before each move: 148 microseconds became about 30.
7. **Gears.** The search is compiled four times, with constants that go back to Stockfish's in
   steps as the tree grows past 5,400, 25,000 and 116,000 nodes. They cost nothing at small
   budgets and keep the lead alive at larger ones.

[EXPERIMENTS.md](EXPERIMENTS.md) lists everything that was tried, including what failed.

## Use

```sh
stockorca/build.sh          # about 5 minutes; needs git, make, xz, python3, a C++ compiler
stockorca/stockorca         # UCI engine with its learned tables
```

clang with `llvm-profdata` is used when installed, and `llvm-bolt` makes the engine 1 to 2% faster.
The matches used clang 18 with both, and Stockfish built by the same clang with its own profile.

Give it a fixed budget per move (`go nodes 2500`, `go movetime 4`). The option `SaveEnergy`
then sets how readily a settled search stops early:

| `SaveEnergy` | Effect |
|---:|---|
| 0 (default) | always spends the whole budget |
| 10 | at 4 ms per move, 13% less CPU time than 0; the loss was too small to measure (7 ± 17 Elo) |
| about 80 | half of Stockfish 19's CPU time and still ahead of it: 85 to 90 for 2,500 nodes, 78 to 81 at 4 ms, 74 at 5 ms, 68 at 6 ms |
| 100 | the setting it was tuned at. In the previous version: about 40% of the CPU time, level with Stockfish 19 at 2,500 nodes, behind it at 4 ms |

It does nothing under a normal clock (`wtime`), where Stockfish's own time management
applies. Run through the launcher: without the tables that it loads, the engine is weaker.

## Reproduce

`pip install chess numpy`, then unzip `UHO_Lichess_4852_v1.epd` from
[official-stockfish/books](https://github.com/official-stockfish/books) into `.work`
(or set `ORCA_BOOK`), and `noob_3moves.epd` for the balanced openings (or set `BALANCED_BOOK`).

```sh
stockorca/confirm.sh out.jsonl                     # all matches above, four to five hours on 4 cores
python3 -m pytest -q tests/test_stockorca.py       # the engine's own tests
python3 stockorca/energy.py                        # joules per move, on a machine with a power sensor
stockorca/laptop.sh                                # on a new machine: sets up everything, measures the energy,
                                                   # plays the 4 ms matches, says which targets are met; an hour
```

Each opening is played with both colours, and the pair is the statistical unit. Games are
adjudicated in `arena.py`: a win at |score| >= 700 cp for 6 plies, a draw at |score| <= 8 cp for
12 plies from move 40, or at 400 plies. CPU time is the engine process's own, summed over its moves.

| File | Purpose |
|---|---|
| `stockorca.patch`, `parametrize.py`, `tuned.json` | the changes to Stockfish, the hooks for its constants, their tuned values |
| `gears.json` | how the constants change as the tree grows (see `EXPERIMENTS.md`) |
| `prior.bin.xz`, `policy.bin.xz` | the learned starting tables and the move-guessing head |
| `mkprior.py`, `policy/policy.sh` | regenerate those two |
| `spsa.py`, `spsa_spec.json` | tune further, starting from the current values |
| `arena.py`, `pairbench.py`, `movequality.py`, `energy.py` | matches, CPU cost, judging single moves, power |
| `evidence/` | all development matches, and the unfinished tuning run of the first version |

Without its tables and with `-DORCA_STOCK`, the patched source still searches exactly like
Stockfish 19 (bench 2497913).

Stockfish and this patch are GPLv3.
