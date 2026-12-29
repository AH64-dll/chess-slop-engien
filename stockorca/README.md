# Stock Orca

A Stockfish 19 derivative for **very small search budgets**: a few thousand nodes, or a
few milliseconds, per move on one thread.

## Result

| Budget per move, one thread | `SaveEnergy` | Games | Elo against Stockfish 19 (95% CI) | CPU time against Stockfish 19 |
|---|---:|---:|---:|---:|
| **Full strength**, 2,500 nodes | 0 | 10,000 | **+148.4 (+142.9 to +154.1)** | 0.93× |
| **Full strength**, 4 ms | 10 | 10,000 | **+105.1 (+100.1 to +110.2)** | 0.90× |
| **Saving energy**, 2,500 nodes | 85 | 10,000 | **+43.6 (+38.6 to +48.5)** | **0.49×** |
| **Saving energy**, 4 ms | 78 | 10,000 | **+18.1 (+13.4 to +22.8)** | **0.48×** |

Both engines get the same limit. Stock Orca uses less CPU time because it costs less per node
and, with `SaveEnergy`, stops early when a move is settled.

The project's targets were +100 Elo for the same energy, or half the energy within 5 Elo.
At these budgets both are met **in CPU time**; at 4 ms the first one only just. The first version,
which had only the learned starting tables, scored +19.7 and +6.3 at full strength.

The matches were fixed in [confirm.sh](confirm.sh) before the first one was played, on seeds
that no earlier test had used; every one of them is in [results.jsonl](results.jsonl).

**What this does not show:**

- **Energy.** There was no power meter, so "half the energy" is half the CPU time. To
  measure it, run [energy.py](energy.py) on a machine with a power sensor.
- **Normal thinking times.** The lead shrinks as the budget grows:

  | Nodes per move | Games | Elo (95% CI), full strength |
  |---:|---:|---:|
  | 1,000 | 2,000 | +199.1 (+184.7 to +214.1) |
  | 2,500 | 10,000 | +148.4 (+142.9 to +154.1) |
  | 5,000 | 2,000 | +86.3 (+75.4 to +97.5) |
  | 10,000 | 2,000 | +58.8 (+49.4 to +68.2) |
  | 25,000 | 1,496 | +20.0 (+10.3 to +29.7) |
  | 100,000 | 800 | -8.3 (-20.3 to +3.7) |

  The repository's conclusion about Stockfish 19 at normal thinking times stands.
- **Several threads.** Only one thread was tuned and tested.
- **Other computers.** All matches ran on one machine, a virtual Intel Xeon with AVX-512. Games with a
  budget of nodes are the same everywhere, but 4 ms is a larger budget on a faster processor: about
  4,200 Stockfish nodes there, and about 5,500 on this project's reference laptop, which is 31% faster in
  Stockfish's benchmark. By the table above, the lead at 4 ms would be nearer +80 on the laptop.

**Checks.** What else could explain the result?

- *Ending games early:* played to the end, it is +148.2 (+135.6 to +161.2) at full strength and +46.1 (+34.9 to +57.5) saving energy.
- *Unbalanced openings:* with balanced ones it is +165.5 (+155.4 to +175.9) and +62.3 (+53.4 to +71.3).
- *Is it only that Stockfish wastes the second half of its budget?* No. With a fixed budget of 1,300
  nodes, which costs the same CPU time as the third row, Stock Orca scores -50.1 (-59.7 to -40.7). Stopping
  at the right moment makes the difference. (This match was added after the others.)
- *The compiler:* the build recipe used here makes the original Stockfish 19 only 1.1% faster.
- *The match program:* Stockfish against itself split all 1,000 pairs, as identical engines must.

## Where the strength comes from

1. **A search that knows when to stop** (`SaveEnergy`). With a fixed budget the last pass is
   usually cut off halfway: it takes 37% of the nodes and changes the move 4.5% of the time.
   After every pass a small rule looks at how settled the search is (how long the best move
   has stood, how much of the effort went into it, how the score moved) and decides whether
   another pass is worth it. No move ever gets more than the normal budget.
2. **188 constants tuned for this budget.** Stockfish's own are tuned for budgets tens to
   hundreds of times larger. Two self-play tuning runs (SPSA) of 74,000 game pairs changed them, with CPU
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
| about 80 | half of Stockfish 19's CPU time and still ahead of it (the matches above: 85 for nodes, 78 for time) |
| 100 | the setting it was tuned at: about 40% of the CPU time, level with Stockfish 19 at 2,500 nodes, behind it at 4 ms |

It does nothing under a normal clock (`wtime`), where Stockfish's own time management
applies. Run through the launcher: without the tables that it loads, the engine is weaker.

## Reproduce

`pip install chess numpy`, then unzip `UHO_Lichess_4852_v1.epd` from
[official-stockfish/books](https://github.com/official-stockfish/books) into `.work`
(or set `ORCA_BOOK`), and `noob_3moves.epd` for the balanced openings (or set `BALANCED_BOOK`).

```sh
stockorca/confirm.sh out.jsonl                     # all matches above, under three hours on 4 cores
python3 -m pytest -q tests/test_stockorca.py       # the engine's own tests
python3 stockorca/energy.py                        # joules per move, on a machine with a power sensor
```

Each opening is played with both colours, and the pair is the statistical unit. Games are
adjudicated in `arena.py`: a win at |score| >= 700 cp for 6 plies, a draw at |score| <= 8 cp for
12 plies from move 40, or at 400 plies. CPU time is the engine process's own, summed over its moves.

| File | Purpose |
|---|---|
| `stockorca.patch`, `parametrize.py`, `tuned.json` | the changes to Stockfish, the hooks for its constants, their tuned values |
| `gears.json` | the constants for larger trees, and the size at which the search changes to them (in progress, see `EXPERIMENTS.md`) |
| `prior.bin.xz`, `policy.bin.xz` | the learned starting tables and the move-guessing head |
| `mkprior.py`, `policy/policy.sh` | regenerate those two |
| `spsa.py`, `spsa_spec.json` | tune further, starting from the current values |
| `arena.py`, `pairbench.py`, `movequality.py`, `energy.py` | matches, CPU cost, judging single moves, power |
| `evidence/` | all development matches, and the unfinished tuning run of the first version |

Without its tables and with `-DORCA_STOCK`, the patched source still searches exactly like
Stockfish 19 (bench 2497913).

Stockfish and this patch are GPLv3.
