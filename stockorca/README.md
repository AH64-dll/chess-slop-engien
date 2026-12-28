# Stock Orca

A Stockfish 19 derivative aimed at **very small search budgets** (a few thousand
nodes per move, one thread). Work in progress.

## Status

| Match against Stockfish 19 | Games | Elo (95% CI) | Verdict |
|---|---:|---:|---|
| 2,500 nodes/move, confirmation on a new seed | 4,000 | **+19.7 (+11.2 to +28.1)** | ahead at equal nodes, using 2.6% more CPU |
| 4 ms/move, equal time | 3,200 | +6.3 (-3.0 to +15.6) | **inconclusive** |
| 5,000 nodes/move, first prior (superseded) | 2,000 | -0.5 (-11.3 to +10.2) | rejected |

Not shown: any advantage at equal clock time, at longer time controls, with
several threads, or in energy (no power meter here). The +100 Elo and half-energy
targets are **not** met. Every match is in [results.jsonl](results.jsonl) as a
summary; individual games were not saved.

## Idea

Stockfish starts each game with its move-ordering histories set to constants and
learns them while searching. At millions of nodes that is free. At 2,500 nodes the
tables are nearly empty. Stock Orca starts them from averages over Stockfish
self-play (2,000 games at 5,000 nodes, colour-symmetrised).

The average must be **conditional on the entry having been used**, with shrinkage
(`sum / (count + 8)`). A plain mean shrinks rare entries to almost nothing; that was
the rejected first version. The network and search code are unchanged, and with no
prior loaded the engine plays exactly like stock (bench 2497913, mirrored games).

## Use

```sh
stockorca/build.sh          # needs git, make, gcc, xz, python3
stockorca/stockorca         # UCI engine with the prior
```

The prior is read from the file named by `ORCA_PRIOR`; the launcher sets it.
Running `.work/orca` directly without it gives stock Stockfish play.

## Reproduce

`pip install chess numpy`, then unzip `UHO_Lichess_4852_v1.epd` from
[official-stockfish/books](https://github.com/official-stockfish/books) into `.work`
(or set `ORCA_BOOK`).

```sh
cd stockorca; W=$(cd ../.work && pwd)
python3 arena.py $W/orca $W/orca-base --aenv ORCA_PRIOR=$W/prior.bin \
    --pairs 2000 --seed 31 --limit "go nodes 2500"
# regenerate the prior
python3 arena.py $W/orca $W/orca-base --aenv ORCA_COLLECT=$W/tables --pairs 1000 --seed 901
python3 mkprior.py "$W/tables*" $W/prior-new.bin 8
```

The collector samples searches at random, so a regenerated prior differs slightly.
Each opening is played with both colours, and the pair is the statistical unit.
Games are adjudicated in `arena.py`: win at |score| >= 700 cp for 6 plies, draw at
|score| <= 8 cp for 12 plies from move 40, or at 400 plies.

## Next: tuning the constants (unfinished)

`parametrize.py` exposes 133 search constants and `spsa.py` tunes the 125 in
`spsa_spec.json` by self-play. The only long run so far was **void**: the PGO makefile
overwrote the compile flag, so both sides were identical. `build.sh` passes the flag
correctly now. A corrected run was stopped early, at 2,000 of 40,000 pairs. Its
state is `spsa_checkpoint.json` and its values are `spsa_checkpoint_values.json`.
They are **unfinished and untested**: no match has been played with them, and the
engine does not use them. To resume, copy the state to `$W/spsa.json` and run:

```sh
python3 spsa.py $W/orca-tune --params spsa_spec.json --state $W/spsa.json \
    --pairs 40000 --r .003 --limits 1500,2500,4500 --prior $W/prior.bin --seed 700
```

Stockfish and this patch are GPLv3.
