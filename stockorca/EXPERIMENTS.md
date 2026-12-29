# What was tried

Every idea tested while building Stock Orca, including the ones that failed. Elo is
the gain of the version with the change, with a 95% interval, in self-play unless
"SF19" is named. Unless a row says otherwise, both sides had the same CPU time per move
(2.5 ms) and the matches had 2,000 to 3,000 games. Raw summaries of all matches are in
[evidence/development.jsonl](evidence/development.jsonl). These are development tests:
many were run, so the best ones are flattered. The claims in the
[README](README.md) come from separate matches on new seeds.

## What worked

| Idea | Result | Note |
|---|---:|---|
| **Stop when the search is settled** (`SaveEnergy`) | about **+117** at equal average CPU time | a tuned rule decides after every pass whether another is worth it; a plain "no new pass after 45% of the budget" gave only about +20 |
| **Tuning all constants at once** (SPSA), first run | +42.6 (+33.5 to +51.8) | 10,000 pairs, 150 constants |
| **Second run**, with new features and CPU time in the objective | +42.4 (+33.7 to +51.1) | 25,000 pairs, 201 constants, `SaveEnergy` on |
| Move-guessing head on the evaluation network | +17.0 (+7.5 to +26.6) | 1,024 features to 64 units to one score per quiet move |
| Reduce moves by how far they trail the best quiet move | +13.2 (+4.0 to +22.5) | |
| Start a few plies below the hash table's depth | +8.1 (-1.6 to +17.9) | instead of at depth 1 |
| Leave out continuation history beyond two plies | +3.6 (-6.2 to +13.4) | and 5% less CPU time |
| Less overhead: no thread hand-off, one line of output, cheap clock, resuming the last position | about 9% less CPU time | fixed cost per move 148 to about 30 microseconds |
| Compiler: clang, profile from short games, BOLT | 3 to 4% less CPU time | the baseline is also built with clang and a profile |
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
| Contempt, three forms, against SF19 | +90.3 to +98.7, control +93.7 | no measurable difference |
| Testing rivals of the best move near the end of the budget, six settings | -24 to -36 | the unfinished pass it replaces is worth more |
| Exact hash cutoffs on the main line | -5.8 (-14 to +2), +5.0 (-3 to +13) | within noise, left out |
| Smaller hash table, fetching network rows earlier, interleaving rows, vector index lookup | slower or no gain | the network code is already limited by plain arithmetic |
| First attempt at tuning all constants | -67.8 and -96.4 | two blends were tuned apart, see below |

## Lessons

- **The first tuning run walked the wrong way.** Two pairs of blend weights have to add up
  to 1,024 but were tuned separately. Shaking everything at once then cost 150 Elo, so the
  tuner learned what suits a broken engine. With the weights tied, the same method gained
  40 Elo per run. Measure what shaking all constants costs before starting a run.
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
