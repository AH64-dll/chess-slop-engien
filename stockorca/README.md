# Stock Orca

Stock Orca is a chess engine for **very short thinking times**: a few milliseconds per move. It is
Stockfish 19 with changes that make it stronger, and cheaper to run, when there is hardly any time.

| Page | What you find there |
|---|---|
| **[STRUCTURE.md](STRUCTURE.md)** | how the engine is built, part by part, with drawings |
| **[BENCHMARKS.md](BENCHMARKS.md)** | all results against Stockfish 19, and how they were measured |
| [EXPERIMENTS.md](EXPERIMENTS.md) | everything that was tried, including what failed |

## Results in short

Against Stockfish 19, both on one thread, 10,000 games per row:

| Mode | Budget per move | Elo (95% range) | CPU time |
|---|---|---:|---:|
| Full strength | 2,500 positions | **+171** (+165 to +176) | 0.97× |
| Full strength | 4 ms | **+132** (+127 to +138) | 0.89× |
| Saving energy | 2,500 positions | **+51** (+46 to +56) | 0.487× |
| Saving energy | 4 ms | **+43** (+38 to +48) | 0.499× |

The project's targets were +100 Elo for the same energy, or half the energy within 5 Elo. At these
budgets both are met **in CPU time**.

**What this does not show**

- **Real energy** has not been measured. [laptop.sh](laptop.sh) does that on a machine with a power sensor.
- **Longer thinking times:** the lead shrinks to +31 Elo at 25,000 positions and +17 at 100,000, about
  0.1 seconds. Normal games were not tested.
- **Several threads:** with four, the lead at 4 ms is +63 Elo, and at 25 ms none is shown.
- **Other opponents and computers:** only Stockfish 19, on one machine.

## How it works in short

1. It **stops thinking when the move is settled** instead of always using its whole budget.
2. **189 of its settings were tuned** for short searches, in 124,000 pairs of games against itself.
3. A **small extra network guesses good moves**, so that they are tried first.
4. It **starts with experience** from earlier games in its tables.
5. It **continues where the last search ended**, with **less fixed work** around each move.
6. As a search grows it **shifts gears**, back to Stockfish's own settings.

[STRUCTURE.md](STRUCTURE.md) explains each of these.

## Use it

```sh
stockorca/build.sh          # about 5 minutes; needs git, make, patch, xz, python3 and a C++ compiler
stockorca/stockorca         # starts the engine; it speaks UCI, like Stockfish
```

Start it with this launcher, which loads the engine's learned tables. Without them it is weaker. The matches used clang
18 with `llvm-profdata` and `llvm-bolt`. Without them the build uses gcc and works too, but may be a little slower.

Give it a fixed budget per move, such as `go movetime 4` or `go nodes 2500`. The option `SaveEnergy` sets how
readily it stops early:

| `SaveEnergy` | Effect |
|---:|---|
| 0 (default) | always uses the whole budget |
| 10 | about 13% less CPU time than 0 at 4 ms, with no measurable loss (7 ± 17 Elo) |
| 85 to 90 | half of Stockfish 19's CPU time at 2,500 positions, and still ahead |
| 78 to 81 | the same at 4 ms (74 at 5 ms, 68 at 6 ms) |
| 100 | saves the most |

It does nothing under a normal game clock, where Stockfish's own time management applies.

To check the results on your own machine, including real energy if it has a power sensor, run
`stockorca/laptop.sh`. It sets up everything it needs and takes about an hour.

## Licence

Stockfish and these changes are under the GPLv3. Stock Orca is built on the work of the
[Stockfish developers](https://github.com/official-stockfish/Stockfish), who are not involved in it.
