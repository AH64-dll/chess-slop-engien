# Evidence

What Stock Orca's development left behind. The final results are not here but in
[../results.jsonl](../results.jsonl), explained in [../BENCHMARKS.md](../BENCHMARKS.md).

| File | What it is |
|---|---|
| `development.jsonl` | the result of every development match, one per line |
| `tuning/run1` to `run4` | the four tuning runs: 14,000, 60,000, 30,000 and 20,000 pairs of games. `.log` is the progress, `-state.json` the end state, `-values.json` the values it suggested |
| `experiment-scripts.tar.xz` | the scripts and patches behind the experiments in [../EXPERIMENTS.md](../EXPERIMENTS.md), including those that failed |
| `first-version/` | the unfinished tuning run of the first version |

The scripts are kept as they were used and are not maintained. In them, `/REPO` stands for this repository and
`/SCRATCH` for a temporary folder. Not every suggested value was used: `../tuned.json` holds the ones that won their test matches.

A line of `development.jsonl` gives the two engines (`a`, `b`), the budget (`limit`), the number of games, Elo
with its 95% range (`elo`, `lo`, `hi`), and the CPU time of `a` divided by that of `b` (`move_cpu_ratio`).
