# What was tried

Every idea tested while building Stock Orca, including the ones that failed. Elo is
the gain of the version with the change, with a 95% interval, in self-play unless
"SF19" is named. Unless a row says otherwise, both sides had the same CPU time per move
(2.5 ms) and the matches had 2,000 to 3,000 games. Raw summaries of all matches are in
[evidence/development.jsonl](evidence/development.jsonl). These are development tests:
many were run, so the best ones are flattered. The claims in
[BENCHMARKS.md](BENCHMARKS.md) come from separate matches on new seeds.

## What worked

| Idea | Result | Note |
|---|---:|---|
| **Stop when the search is settled** (`SaveEnergy`) | about **+117** at equal average CPU time | measured: +42.4 (+28.6 to +56.4) against a fixed budget that used 25% more CPU time, converted at 230 Elo per doubling of the budget. A tuned rule decides after every pass whether another is worth it; a plain "no new pass after 45% of the budget" gave only about +20 |
| **Tuning all constants at once** (SPSA), first run | +42.6 (+33.5 to +51.8) | 150 constants, after 10,000 of its 14,000 game pairs |
| **Second run**, with more features and CPU time in the objective | +41.1 (+32.6 to +49.6) | 201 constants, `SaveEnergy` on, after 25,000 game pairs, with 4% less CPU time |
| The rest of the second run, to 60,000 pairs | +20.8 (+12.8 to +28.8) | but with 4% more CPU time, so worth about +8 |
| Move-guessing head on the evaluation network | +17.0 (+7.5 to +26.6) | 1,024 features to 64 units to one score per quiet move |
| Reduce moves by how far they trail the best quiet move | +13.2 (+4.0 to +22.5) | |
| Start a few plies below the hash table's depth | +8.1 (-1.6 to +17.9) | instead of at depth 1 |
| Leave out continuation history beyond two plies | +3.6 (-6.2 to +13.4) | and 5% less CPU time |
| Less overhead: no thread hand-off, one line of output, cheap clock, resuming the last position | about 9% less CPU time | fixed cost per move 148 to about 30 microseconds |
| Compiler: clang, profile from short games, BOLT | 3 to 4% less CPU time | the baseline is also built with clang and a profile; this recipe makes it only 1.1% faster |
| Remembering the head's hidden layer between passes | 4.7% less CPU time | same moves |

## What failed

| Idea | Result | Why, as far as known |
|---|---:|---|
| Evaluation network cut to 3/4 width | -128.9 (-150 to -108) at equal nodes | accuracy matters far more than the speed gained |
| Evaluation network cut to 1/2 width | -291.3 (-321 to -265) at equal nodes | |
| Refitting the network's last layers on small searches | -138, -145, -61 at equal nodes | fits the labels better, plays worse |
| Small scout network that decides which positions need the real one | -86.9 at equal time, -105 and -153 at equal nodes | |
| Guessing an evaluation from the parent position | not played | wrong side of the bound in 15 to 25% of cases |
| Learned judge for early cutoffs, three strengths | -11.3, -11.3, -20.2 | |
| Move-ordering tables trained offline | -73.8, -27.3, -10.0, -18.4, -9.8 | predicts best moves better, plays worse |
| Ageing the tables towards the learned start instead of zero | -3.4 (-13 to +6) | |
| Learned order for bad captures and quiets | -7.6 (-17 to +1) at equal nodes | |
| Averaging the evaluation with the parent's | -1.4, +2.9, -12.4 | |
| Move-guessing head already at depth 1 | -6.6, -4.0, -1.4 | costs what it gains; the tuner later chose it together with other changes |
| Trying fewer or more captures in quiescence | -6.8, -10.1 | |
| Thirteen further inputs to the stopping rule, the move picker and the reductions (counter moves, ply, number of pieces, ...) | +1.9 (-5.1 to +8.9) for the engine **without** them | the tuner left them near zero, so they were removed |
| Contempt, three forms, against SF19 | +90.3 to +98.7, control +93.7 | no measurable difference |
| Testing rivals of the best move near the end of the budget, six settings | -24 to -36 | the unfinished pass it replaces is worth more |
| Exact hash cutoffs on the main line | -5.8 (-14 to +2), +5.0 (-3 to +13) | within noise, left out |
| Smaller hash table, fetching network rows earlier, interleaving rows, vector index lookup | slower or no gain | the network code is already limited by plain arithmetic |
| First attempt at tuning all constants | -67.8 and -96.4 | two blends were tuned apart, see below |

## Gears for longer searches

With one set of constants (commit c0d0462) the lead over Stockfish 19 was +148 Elo at 2,500 nodes,
+20 at 25,000 and none at 100,000. So the search now exists in four compiled copies. It starts with the constants of
`tuned.json` and goes a third of the way back to Stockfish's at 5,400 nodes, two thirds at 25,000
and all the way at 116,000, in the middle of an iteration if need be. The later copies leave out
the move-guessing head, and the last two use the continuation histories that small trees skip.
The size of the tree does not depend on knowing the time limit. When all copies hold Stockfish's
constants, the engine gives Stockfish's signature.

Development matches of a prototype against Stockfish 19. It moved the constants over in 16 steps
between 2,500 and 250,000 nodes.

| Per move | Games | No change of constants | Gradual change | The same, keeping the head |
|---|---:|---:|---:|---:|
| 25 ms | 1,200 each | +21 (+9 to +32) | +37 (+25 to +49) | +39 (+28 to +50) |
| 100 ms | 696 each | −9 (−22 to +3) | +18 (+5 to +32) | +2 (−12 to +15) |

At 4 ms the gradual change cost nothing (+4 ±10 against the same engine without it, 2,000 games).
A sudden change at 25,000 nodes is much worse than the gradual one: −24 (−35 to −13) at 50 ms per
move, 1,200 games. Ending the change at 1,000,000 nodes instead of 250,000 made no difference
(+4 ±10). Constants in between are better there than either end, which is why there are four copies.

Development matches of the compiled four-copy engine. Its first copy already held better-tuned
constants than c0d0462, so the first two rows measure those and the cost of the copies together:

| Per move | Opponent | Games | Elo | CPU time |
|---|---|---:|---:|---:|
| 2,500 nodes | c0d0462 | 2,000 | +12 (+2 to +22) | 1.02× |
| 4 ms | c0d0462 | 2,000 | +6 (−4 to +16) | 1.00× |
| 50 ms | the prototype | 1,200 | +10 (−1 to +20) | 1.00× |
| 100 ms | Stockfish 19 | 696 | +3 (−9 to +16) | 1.00× |
| 400 ms | Stockfish 19 | 456 | +8 (−8 to +23) | 1.00× |

So the prototype's +18 at 100 ms did not repeat. The compiled engine is about level with
Stockfish 19 at 100 and 400 ms; a lead is not shown, and a deficit of 8 or 9 Elo is not ruled out.

After these matches the first copy was tuned for another 20,000 game pairs at 4 to 5.5 ms of CPU
time per move. `tuned.json` holds the result. Against the constants before that, 3,000 games each:
+11 (+3 to +19) at 5 ms, +7 (−1 to +16) at 2,500 nodes, −4 (−13 to +4) at 2,500 nodes with
`SaveEnergy` 85.

The confirmation on new openings, against Stockfish 19 at full strength, with CPU time:

| Nodes per move | One set of constants (c0d0462) | Tuned further, with gears |
|---|---:|---:|
| 5,000 | +86.3 (+75.4 to +97.5), 0.97× | +108.7 (+98.1 to +119.5), 1.02× |
| 10,000 | +58.8 (+49.4 to +68.2), 1.00× | +71.0 (+61.1 to +81.0), 1.04× |
| 25,000 | +20.0 (+10.3 to +29.7), 1.01× | +31.0 (+22.5 to +39.5), 1.01× |
| 100,000 | -8.3 (-20.3 to +3.7), 1.03× | +16.6 (+7.2 to +26.2), 1.04× |

With four threads each, one game at a time on four cores, after the thread bug below was fixed:

| Per move | Games | Elo against Stockfish 19 | CPU time |
|---|---:|---:|---:|
| 4 ms | 2,000 | +62.7 (+52.9 to +72.6) | 0.97× |
| 25 ms | 1,200 | +10.1 (-0.3 to +20.6) | 1.01× |

Both are below the results with one thread (+132.3 and +27.2). Two likely reasons, not tested
separately: more threads search more nodes in the same time, and the lead shrinks with nodes; and the
search without a thread hand-off works only with one thread. Nothing was tuned for several threads.

## Energy-saving mode at longer times

A setting of `SaveEnergy` means less CPU time, relative to Stockfish 19, the larger the budget is. So the
setting confirmed at 4 ms is too thrifty on a faster machine, where 4 ms is a larger budget:

| Per move | `SaveEnergy` | Games | Elo against Stockfish 19 | CPU time |
|---|---:|---:|---:|---:|
| 5 ms | 81 | 4,000 | -15.3 (-22.5 to -8.1) | 0.430× |
| 5 ms | 77 | 4,000 | +13.3 (+5.9 to +20.7) | 0.460× |
| 5 ms | 75 | 4,000 | +6.4 (-1.0 to +13.9) | 0.467× |
| 6 ms | 81 | 4,000 | -28.5 (-35.6 to -21.4) | 0.406× |
| 6 ms | 74 | 4,000 | -10.6 (-17.6 to -3.6) | 0.448× |
| 6 ms | 71 | 4,000 | -4.3 (-11.6 to +2.9) | 0.471× |
| 5 ms, rule fixed before | 74 | 10,000 | **+14.4 (+9.7 to +19.1)** | 0.479× |
| 6 ms, rule fixed before | 68 | 10,000 | **+7.4 (+2.9 to +12.0)** | 0.495× |

The rule is `half_setting()` in `energy.py`: 80 where Stockfish gets 4,500 nodes in 4 ms, and one less for
every 190 nodes more. The lead at half the CPU time shrinks with the budget, so on a machine much faster
than 6 ms stands for, the target will be missed at 4 ms. At 2,500 nodes speed plays no part.

## Lessons

- **The first tuning run walked the wrong way.** Two pairs of blend weights have to add up
  to 1,024 but were tuned separately. Shaking everything at once then cost 150 Elo, so the
  tuner learned what suits a broken engine. With the weights tied, the same method gained
  40 Elo per run. Measure what shaking all constants costs before starting a run.
- **Test the engine that you ship.** A test that the compiled engine plays exactly like the one
  that was tuned found five tuned values that never reached it, and a build step that was silently
  skipped. The matches would have shown neither.
- **Faster printing broke several threads.** Taking C++ streams off C's meant that reading a command
  flushed the output buffer while the search thread wrote to it. One answer in a thousand came twice, and
  the engine then seemed to play one move behind. All tests used one thread; the first match with four
  found it within a minute.
- **Better offline prediction did not become Elo.** Four separate models predicted best
  moves or cutoffs better on held-out positions and lost games. Only matches count.
- **Where the nodes go decides more than how the tree looks.** With a fixed budget the last,
  unfinished pass takes 37% of the nodes and changes the move 4.5% of the time. Saving
  them on settled positions was the largest single gain. This differs from the repository's two
  earlier attempts at allocation (a node bank across moves, a learned risk model, both at
  50,000 to 100,000 nodes): nothing is carried over between moves, no move may exceed the
  normal budget, and the rule is a dozen tuned weights instead of a trained model.
- **Judging moves with a stronger engine** (`movequality.py`) is only 1.5 to 3.5 times as
  efficient as playing games, because any change to the search alters about 39% of the moves.
