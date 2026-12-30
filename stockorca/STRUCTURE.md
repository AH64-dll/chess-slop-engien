# How Stock Orca is built

Stock Orca is **Stockfish 19 with changes for very short thinking times**. The rules of chess, the
search method and the evaluation network are Stockfish's. This page explains what was added, where
it is in the code, and how a move is made. For results see [BENCHMARKS.md](BENCHMARKS.md).

## The idea in three sentences

Stockfish is tuned for searches of millions of positions. With only a few milliseconds it sees a few
thousand, and then many of its habits do not pay: its tables hold no experience yet, its settings do not fit,
and it spends time on work that cannot be finished. Stock Orca fixes those things and leaves the rest alone.

## From files to an engine

```mermaid
flowchart TD
    SF["Stockfish 19 source<br>and its evaluation network"] --> P
    PATCH["stockorca.patch<br>new features"] --> P["Patched source"]
    P --> C["parametrize.py puts<br>the constants in"]
    T["tuned.json<br>189 constants for short searches"] --> C
    G["gears.json<br>constants for longer searches"] --> C
    C --> B["build.sh compiles it"]
    B --> E["orca<br>the engine"]
    PR["prior.bin<br>starting tables"] --> R["stockorca launcher<br>starts the engine with its tables"]
    PO["policy.bin<br>move-guessing head"] --> R
    E --> R
```

`build.sh` makes three programs in `.work/`:

| Program | What it is |
|---|---|
| `orca` | Stock Orca, ready to play |
| `orca-base` | the original Stockfish 19, built with the same compiler, as the opponent in all matches |
| `orca-tune` | Stock Orca with every constant adjustable, for tuning |

## What happens when it makes a move

```mermaid
flowchart TD
    A["Command: go movetime 4"] --> B["Read only the new moves<br>of the game (6)"]
    B --> C["Start near the depth that the<br>last search reached (5)"]
    C --> D["One pass: search every move<br>one step deeper"]
    D --> E{"Tree grown past<br>the next limit?"}
    E -- yes --> F["Shift up a gear (7)"] --> G
    E -- no --> G{"Move settled, or<br>budget used up? (1)"}
    G -- no --> D
    G -- yes --> H["Answer: bestmove"]
```

The numbers refer to the parts below. The drawing is simplified: the gear can also change, and the
search can also stop, in the middle of a pass.

## The seven parts

| # | Part | What it does | Where (in the patched source) |
|---:|---|---|---|
| 1 | **Knows when to stop** | Ends a search early once the move is settled | `search.cpp`, `SaveEnergy` |
| 2 | **Tuned constants** | 189 numbers that steer the search, fitted to short searches | `tuned.json` |
| 3 | **Move-guessing head** | A small extra network that guesses good quiet moves | `policy.h`, `movepick.cpp` |
| 4 | **Learned starting tables** | Move-ordering tables start with experience instead of fixed values | `search.cpp`, `history.h` |
| 5 | **Warm start** | Continues near where the last search ended | `search.cpp` |
| 6 | **Less overhead** | Less fixed work around every move | `uci.cpp`, `thread.cpp` |
| 7 | **Gears** | Goes back to Stockfish's own settings as the search grows | `gears.json`, `search.cpp` |

### 1. Knows when to stop

A chess engine searches in passes, each one step deeper than the last. With a fixed budget the last
pass is usually cut off: it takes 37% of the work and changes the move only 4.5% of the time.

After every pass a small rule asks how settled the search is:

- How long has the best move stayed the same?
- How much of the work went into that move?
- How much did the score change, and how lopsided is it?
- How deep is the search, and how much did the last pass cost?

If the move is settled, the engine answers at once. The option `SaveEnergy` sets how readily it does so,
from 0 (never, the default) to 100. No move ever gets more than its normal budget. It works with a fixed budget
per move and does nothing under a normal game clock, where Stockfish's own time management applies. This is
the largest single gain when CPU time counts.

### 2. Tuned constants

Stockfish's search is steered by many numbers, such as how much less deeply to search a move that looks
weak. They were chosen for long searches. Here 189 numbers, about 140 of Stockfish's and
50 of the new features, were tuned for short ones. Four runs played 124,000 pairs of games of the engine against itself with
slightly different numbers and moved each number towards the winning side.

### 3. Move-guessing head

An engine is fastest when it tries the best move first. For every position it searches, Stockfish's
evaluation network has already computed 1,024 features. One small extra layer turns them into 64 numbers
and from these into a score for every quiet move (one that captures nothing). It was trained on 3.9 million positions from the
engine's own games. Moves that score far behind the best are searched less deeply, or skipped.

### 4. Learned starting tables

Stockfish remembers in tables which moves worked well. They start each game with the same fixed values, and a
search of 2,500 positions is too short to fill them. Stock Orca starts them with averages from its own games.

### 5. Warm start

The hash table still holds the result of the previous search for this position. Stock Orca begins just
below that depth instead of at depth 1.

### 6. Less overhead

Around each move Stockfish wakes a search thread, prints several lines and replays the whole game. For a
search of 4 ms that matters. Stock Orca searches at once on the same thread when there is one thread and
the budget is small (at most 30 ms or 30,000 positions), prints one line, and plays only the new moves.
The fixed cost fell from about 148 to about 30 microseconds per move.

### 7. Gears

What helps in a tiny search hurts in a large one. So the search is compiled four times with different
constants, and the engine moves to the next copy as the number of positions grows:

| Gear | Positions searched so far | Constants | Move-guessing head |
|---:|---:|---|---|
| 1 | up to 5,400 | tuned for short searches | on |
| 2 | from 5,400 | one third of the way back to Stockfish's | off |
| 3 | from 25,000 | two thirds of the way back | off |
| 4 | from 116,000 | Stockfish's own | off |

It counts positions, so it need not know the time limit.

## What was not changed

- The evaluation network is Stockfish 19's own file, unchanged. Smaller versions were tried and lost 129 Elo or more.
- The rules, the move generator, the hash table and the basic search method.
- Built with the features switched off (`-DORCA_STOCK`) and started without its tables, the patched
  engine searches exactly the same positions as Stockfish 19. A test checks that.

The patch adds about 950 lines in 19 of Stockfish's files.

## Files in this folder

| File | Purpose |
|---|---|
| **The engine** | |
| `stockorca.patch` | all changes to Stockfish's source |
| `tuned.json`, `gears.json` | the constants for short searches, and how they change in longer ones |
| `parametrize.py` | writes those constants into the source |
| `prior.bin.xz`, `policy.bin.xz` | the learned starting tables and the move-guessing head |
| `build.sh`, `pgo.py`, `pgo_games.txt` | build the engine, using short games to optimise it |
| `stockorca` | starts the engine with its tables |
| **Testing** | |
| `arena.py` | plays matches |
| `confirm.sh`, `confirm-half.sh` | the final matches, exactly as they were played |
| `laptop.sh`, `energy.py`, `energy_games.txt` | measure real energy, and check the targets on a new machine |
| `pairbench.py`, `movequality.py` | compare CPU time, and judge single moves |
| `results.jsonl` | the raw result of every final match |
| **Training** | |
| `spsa.py`, `spsa_spec.json` | tune the constants |
| `mkprior.py`, `policy/` | make the starting tables and the move-guessing head |
| `evidence/` | tuning runs, development matches and experiment scripts, see [its README](evidence/README.md) |

To read the whole patched source instead of the patch:

```sh
stockorca/build.sh tree some-folder
```

## Words used here

- **Position** or **node**: one board position that the search looks at.
- **Pass** or **iteration**: one round of the search, one step deeper than the one before.
- **Quiet move**: a move that captures nothing and does not promote.
- **Hash table**: the memory of positions already searched.
- **Budget**: what an engine may spend on one move, in positions or in milliseconds.
