<img src="assets/icon.svg" width="64" height="64" alt="">

# chess slop engien

Created in [T3 Code](https://t3.codes).

A reproducible scientific investigation attempting to beat **Stockfish 19** (`+100 Elo` at equal clocks/energy and/or `-50%` wall energy) across **9 implemented architectures/audits, 800+ controlled games, hardware APU+GPU Joule telemetry, and 175 automated tests**.

**Outcome:** Empirically proven roadblock for both CPU-only Stockfish wrappers/caches/schedulers and bolt-on consumer-GPU Transformer hybrids (Lc0 `BT3-768x15x24h` on RTX 4050) against Stockfish 19 — while demonstrating real shallow-search synergy and a **+109 Elo** gain for uncertainty-gated hybrid search (`TVTS`) over pure BT3 MCTS at lower wattage.

## Stock Orca: stronger than Stockfish 19 at very short thinking times

The exception is **[Stock Orca](stockorca/README.md)**, a chess engine built on Stockfish 19 for a few milliseconds per move. Against Stockfish 19, both on one thread, 10,000 games per row:

| Mode | Budget per move | Elo (95% range) | CPU time against Stockfish 19 |
|---|---|---:|---:|
| Full strength | 2,500 positions | **+171** (+165 to +176) | 0.97× |
| Full strength | 4 ms | **+132** (+127 to +138) | 0.89× |
| Saving energy | 2,500 positions | **+51** (+46 to +56) | 0.487× |
| Saving energy | 4 ms | **+43** (+38 to +48) | 0.499× |

- **[How the engine is built](stockorca/STRUCTURE.md)**: its parts, with drawings
- **[Benchmarks](stockorca/BENCHMARKS.md)**: all results, how they were measured, and what they do not show
- **[Experiments](stockorca/EXPERIMENTS.md)**: what was tried, including what failed

Both targets are met there in CPU time; real energy has not been measured yet. The lead shrinks to +17 (+7 to +26) at 100,000 positions per move, about 0.1 seconds, and normal games were not tested.

## Where to read on

- **For AI agents continuing this research:** [Agent Handoff (`AGENTS.md`)](AGENTS.md) · [Research Skill (`SKILL.md`)](.agents/skills/chess-engine-research/SKILL.md) · [Experiments Ledger](.agents/skills/chess-engine-research/references/experiments-ledger.md) · [Gotchas & Methodology](.agents/skills/chess-engine-research/references/gotchas-and-methodology.md)
- **Full scientific write-up:** [Complete experimental results & roadblock assessment (`RESULTS.md`)](RESULTS.md)
- **Theory & architecture:** [Reviewed architecture & +100 Elo criteria (`ARCHITECTURE.md`)](ARCHITECTURE.md) · [Initial proposal & energy protocol (`RESEARCH.md`)](RESEARCH.md) · [Search study (`SEARCH.md`)](SEARCH.md) · [Evaluation study (`EVALUATION.md`)](EVALUATION.md)

## Playable research build

The native UCI engine runs the four-rank adviser inside Stockfish 19. The exact comparator runs in a separate finite-horizon laboratory. See [pilot results and limitations](RESULTS.md) before interpreting either experiment.

On Linux with Git, patch, GNU Make, a C++17 compiler and uv, run from the repository root.

```sh
uv venv --python 3.12
uv pip install -r requirements.txt
./build.sh
.venv/bin/python -m pytest -q
.venv/bin/python report.py
```

The build downloads the pinned [Stockfish source](https://github.com/official-stockfish/Stockfish/tree/edb0d9db6731067ec50ce619ff372b463bc4dd5d) and its default network. It leaves the original at `.work/stockfish` and the experimental engine at `.work/relational`. Both target the build CPU. Stockfish and the modifications to it are GPLv3. Keep corresponding source, build instructions, the [patch](relational.patch), [generated model](offsets.h) and license available with any redistributed binary.

Add `.work/relational` as a UCI engine in a chess GUI or start it from a terminal. For a trace, send these lines and wait for bestmove before sending quit.

```text
uci
setoption name RelationalTrace value true
isready
position startpos
go nodes 50000
```

Keep Threads and MultiPV at 1. The integer Relational option selects 0 for disabled, 1 for shared scenarios (default), 2 for shuffled, 3 for common shifts and 4 for runner-up. Standard strength, four legal choices and an unrestricted root are required. The pilot activates at 50,000 nodes, 250 ms of requested or optimum time, or depth 10. These are eligibility gates. There is no hard controller budget. The trace reports the chosen rank, scout nodes, total nodes through the scout and four short scores.

## Reproduce the pilot

Use a scratch copy to regenerate evidence. The following commands replace generated data and the compiled offsets. The first command requires a new output file. The bundled results can be checked directly with report.py without rerunning any matches.

```sh
. .venv/bin/activate
python experiment.py .work/new-labels.jsonl
cp .work/new-labels.jsonl evidence/pilot.jsonl
python fit.py evidence/pilot.jsonl
./build.sh
python frontier.py > evidence/frontier.jsonl
python deferred.py > evidence/deferred.jsonl
python screen.py
python audit.py > evidence/audit.jsonl
python match.py > evidence/pilot.pgn
python match.py --timed > evidence/timed.pgn
python report.py
```

Matches use four concurrent pairs and one worker per engine. Wall-clock outcomes and timings will vary. Evidence files contain the raw labels, graph counters, per-position UCI results, deeper probes, one replayable chess proof and complete games.

## Pooled comparison study

Run `.venv/bin/python race_report.py` to replay the saved schedules, recompute node counts and verify the 534 decisions. Recollecting the experiment is optional and uses Stockfish. The following commands overwrite its three compressed evidence files.

```sh
. .venv/bin/activate
python race_study.py > .work/race.jsonl
python ordered_study.py < .work/race.jsonl > .work/ordered.jsonl
python race_quality.py < .work/race.jsonl > .work/quality.jsonl
for name in race ordered quality; do gzip -nc ".work/$name.jsonl" > "evidence/$name.jsonl.gz"; done
python race_report.py
```

## Native ReplyPool experiment

Run `./build.sh pool` to produce `.work/pool` independently of the earlier adviser. The [second patch](pool.patch) applies to the same pinned upstream revision. Set UCI ReplyPool to 0 for off, 1 for challenger-first (default), 2 for incumbent-first or 3 for challenger-first with cache updates alone. PoolTrace enables counts and rival moves. Keep one thread, standard strength and MultiPV 1. The native experiment tests a single score threshold at depth ten. It does not construct the laboratory DAG or produce mathematical certificates.

Recheck the stored evidence with the following commands.

```sh
.venv/bin/python pool_study.py --report < evidence/pool.jsonl
.venv/bin/python pool_wdl.py --report < evidence/pool_wdl.jsonl
.venv/bin/python pool_match.py --report
```

To repeat the experiments in a scratch copy, run the following after building the pool binary. These commands replace the respective evidence files.

```sh
. .venv/bin/activate
python pool_study.py > evidence/pool.jsonl
python pool_wdl.py > evidence/pool_wdl.jsonl
python pool_match.py
```

The new opening book and candidate hashes are saved in [the replication manifest](evidence/replication.json). Check the completed replication with `.venv/bin/python replicate.py --report`. To play the frozen book on the original binaries in a scratch copy without an existing replication PGN, use `--play`. To freeze hashes for a local rebuild, use `--freeze --play` in a scratch copy without either replication artifact. The script uses exclusive creation to protect existing results.

The original frozen binary is `.work/pool-frozen`. Rebuild it using `./build.sh pool-frozen`. The default `./build.sh pool` also applies [the interrupted-depth reporting correction](pool-report.patch). Replication checks the actual hashes before starting and can select either binary by digest. The original match evidence predates this reporting fix.

## Cross-turn budget experiments

Build the [Carry patch](carry.patch) with `./build.sh carry`. The executable is `.work/carry`. This branch targets **single-threaded UCI node limits**. Ordinary clocks, fixed depths, handicaps, pondering, restricted moves and MultiPV bypass the experiment. Carry defaults to 0 (stock behavior). Use UCI position commands with the game history and send ucinewgame between games. Keep one engine instance for one side throughout a game.

| Carry | CarryCredit | UCI command | Behavior |
|---|---:|---|---|
| 1 | unused | `go nodes 50000` | Cross-turn agreement only, unused nodes expire |
| 2 | 23000 | `go nodes 50000` | Conserve nodes on predictable or stable moves |
| 3 | 48000 | `go nodes 100000` | Transfer unused nodes to harder positions |

For example, send `setoption name Carry value 3`, `setoption name CarryCredit value 48000` and `setoption name CarryTrace value true` before starting analysis. The trace reports a predicted position hit, stop reason (0 ordinary, 1 forced, 2 cross-turn agreement, 3 stable), available node limit and ending balance. Stockfish checks node limits periodically. The ledger deducts actual work including overshoot. Short or interrupted searches may not supply a prediction.

Recheck the saved evidence with these commands.

```sh
.venv/bin/python carry_trace.py
.venv/bin/python carry_audit.py
.venv/bin/python carry_match.py --report
```

To regenerate in a scratch copy, run `carry_trace.py --collect`, then `carry_audit.py --collect` using the project Python. They replace their respective output files. Run `carry_match.py --freeze --play` without an existing Carry book or match log. The matches require Linux process statistics. The credit limit is a node count and does not enforce a joule limit.

### Replication and learned stopping

Use `./build.sh risk` for the experimental single-thread UCI binary `.work/risk`. Set `Carry` to 4 and `CarryCredit` to 23000, then use `go nodes 50000`. Send the full move history and use `ucinewgame` between games. The option defaults to 0. Clocked play uses ordinary Stockfish. With `CarryTrace` enabled, the risk line gives the logit, decision threshold and 16 inputs in the order of `carry_risk.features`. Stop reason 4 indicates a low predicted cost of stopping. The decision uses the first eligible completed iteration at or above 2,500 nodes.

Replay and audit the recorded trials from the project root.

```sh
.venv/bin/python carry_replication.py
.venv/bin/python carry_risk.py
.venv/bin/python risk_match.py
.venv/bin/python -m pytest -q
```

The compiled model is included. To regenerate it from the pilot trajectories, run `.venv/bin/python carry_risk.py --export` before building. To collect fresh games in a scratch workspace, start with the pilot evidence and omit the transfer and risk match books and logs. Build Carry and Risk, then run each match script (`carry_replication.py`, `risk_match.py`) with `--freeze --play`. The scripts create the new books and logs exclusively. Run with Python assertions enabled. See [the results](RESULTS.md) for the measured limits of both controllers.

### Local evaluation experiments

Recompute the branch transfer and trajectory analyses with `OPENBLAS_NUM_THREADS=1 .venv/bin/python local_report.py` and `.venv/bin/python view_report.py`. To regenerate in a scratch copy with the transfer and risk books, remove the scratch copies of local_depth_book.json, local_depth.jsonl and local_views.jsonl under evidence. Run `.venv/bin/python local_eval.py --freeze --collect`, then `.venv/bin/python local_views.py`. Both collectors use the pinned stock binary. The earlier incomplete fixed-node sample is archival and excluded from both analyses.

### Exact evaluation cache experiment

Build with `./build.sh memo`. The resulting `.work/memo` binary exposes `EvalMemo`. Mode 0 disables the experiment, mode 1 uses a 32,768-slot per-search cache, and mode 2 additionally counts distinct input boards in an unbounded set. Use mode 2 only for bounded diagnostics because memory grows with distinct evaluations. Both enabled modes require one thread and a node limit. The diagnostic line reports raw network calls requested, direct hits and distinct inputs (zero placeholder in mode 1).

Run `.venv/bin/python memo.py` to verify the recorded comparisons. In a scratch copy with no existing memo book or log, run `.venv/bin/python memo.py --run` on Linux to repeat the measurement. It pins the engine threads to the first allowed CPU and randomizes the order of the four binaries/settings within each position.

### Compute ceiling audit and Chessformer GPU+CPU hybrid campaign

- **Stockfish 19 internal ceiling profiler:** Run `.venv/bin/python audit_ceilings.py --build` to instrument a clean Stockfish 19 build (`rdtsc` cycle breakdown + per-depth cutoff/LMR waste) and reproduce [evidence/ceilings.json](evidence/ceilings.json).
- **Hardware power telemetry:** Run `.venv/bin/python power_bench.py` for an idle APU PPT + NVIDIA GPU baseline reading.
- **BT3-768x15x24h RTX 4050 probe & hybrid matches:** With PyTorch CUDA and `chessnets` installed in `.venv` and `shermansiu/lc0_BT3-768x15x24h-swa-2790000` cached in `.work/models/bt3`, run:
  - `.venv/bin/python transformer_probe.py` (throughput, power, 1,021-decision regret, and 96-position 50k disagreement audit -> [evidence/transformer_probe.json](evidence/transformer_probe.json))
  - `.venv/bin/python hybrid_match.py --cand <bt3|tvts|stab1> --base sf1 --book evidence/risk_book.json --pairs 8 --movetime 0.25 --out evidence/match_<cand>_vs_sf1.jsonl`

See [RESULTS.md](RESULTS.md) for all experimental outcomes and the final scientific roadblock assessment.

