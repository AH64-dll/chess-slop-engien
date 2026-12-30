# Complete Experiments Ledger (All 10 Campaigns)

Baseline engine for every experiment: **Stockfish 19** at commit
`edb0d9db6731067ec50ce619ff372b463bc4dd5d` with `nn-1a298aa575a0.nnue`.
Target: **+100 Elo** (`≥ 64.01%` score at `≤ 1.0×` energy) and/or **≤ 50% wall
energy** (`≥ 49.28%` score).

## Summary Table

| # | Architecture / Study | Key Files | Sample Size | Primary Metric vs SF19 | Compute / Power | Verdict |
|---|---|---|---:|---|---|---|
| 1 | Exact 3-ply DAG dominance (`deferred.py`) | `dominance.py`, `frontier.py`, `deferred.py`, `evidence/deferred.jsonl`, `evidence/proof.json` | 165 positions (5 symbolic proofs) | 100% minimax exactness | **+4.4% leaves** vs alpha-beta (excl. DAG build) | **Rejected** — detection/probes cost more than deferred leaf |
| 2 | 4-rank correlated residual adviser (`relational`) | `relational.patch`, `adviser.py`, `offsets.h`, `evidence/pilot.pgn`, `evidence/timed.pgn`, `evidence/audit.jsonl` | 32g (50k nodes), 16g (250ms), 165 eval rows | 51.56% (nodes), 53.13% (timed); 200k audit **9W–1T–14L** (`−6.5 cp` median) | Overhead up to 4,069 scout nodes | **Rejected** — shuffled scenarios matched model; deeper audit negative |
| 3 | Cold pooled opponent-reply racing (`race.py`) | `race.py`, `race_study.py`, `ordered_study.py`, `race_quality.py`, `evidence/race.jsonl.gz` | 89 positions (534 decisions) | **−25.87% nodes** vs artificial finite-horizon AB, but **26 vs 14** worse moves vs matched SF19 | Cold depth-6 probes | **Rejected** — selective warm-TT Stockfish beats cold finite model |
| 4 | Native `ReplyPool` threshold test (`pool`) | `pool.patch`, `pool-report.patch`, `replicate.py`, `evidence/replication.pgn` | 96g pilot + **128g frozen replication** | Pilot 56.25% -> Replication **49.22%** (19W/88D/21L, 95% CI 45.31–53.13%, e-value `750,097` vs +100 Elo) | 50k nodes/move | **Rejected** — failed replication; pilot gain was TT cache warming |
| 5 | Cross-turn node credit transfer (`carry`) | `carry.patch`, `carry_match.py`, `carry_replication.py`, `evidence/transfer.jsonl` | 144g pilot + **192g frozen replication** | Pilot Invest 53.13% -> Replication **46.88%** vs Fixed **52.34%** (Shuffled 42.19%) | 87.9% nodes, 92.9% CPU ticks | **Rejected** — failed replication vs fixed equal-average budget |
| 6 | Learned early-stopping risk controller (`risk`) | `risk.patch`, `carry_risk.py`, `risk_model.h`, `evidence/risk_match.jsonl` | **128g frozen match** | **35.94%** (5W/36D/23L) vs Fixed 23k **39.84%** | 40.0% nodes, 44.6% CPU ticks | **Rejected** — huge strength collapse below 49.28% floor |
| 7 | Local residual evaluator & trajectory combiner | `local_eval.py`, `local_views.py`, `evidence/local_depth.jsonl`, `evidence/local_views.jsonl` | 4,076 leaves, 1,021 decisions | Local piece-sq+attacks: **10.12 cp** regret (vs d4 `9.17 cp`); trajectory blend: **8.35 cp** (vs d5 `7.69 cp`) | Local fit cost `38.8×` d4 nodes | **Rejected** — worse than 1 extra ply of ordinary search |
| 8 | Exact NNUE evaluation cache (`memo`) | `memo.patch`, `memo.py`, `evidence/memo.jsonl` | 96 positions (`9.19M` NNUE calls) | Bit-exact parity; only **1.96%** repeats exist after TT (`0.37%` @ 100k, `3.28%` @ 1M) | **1.073× slower** (95% CI 1.043–1.112) | **Rejected** — TT already removes 96.7%–99.6% of exact repeats |
| 9a | Stockfish 19 cycle & search-tree ceiling audit | `audit_ceilings.py`, `evidence/ceilings.json` | 96 positions (`20.4M` nodes, `9.19M` evals) | NNUE = **47.51%** cycles (`43.00%` accum, `4.08%` transform, `0.43%` MLP); Search = **52.49%**; Move #1 cutoffs = **85.91%**; ALL-nodes = **49–60%** | `rdtsc` zero-perturbation | **Roadblock proven** for pure CPU search/eval wrappers |
| 9b | RTX 4050 BT3-768x15x24h Transformer probe | `transformer_probe.py`, `evidence/transformer_probe.json` | 4,076 leaves (1,021 decisions) + 96 pos 50k audit | BT3 1-node: **5.82 cp** regret (6.56% ≥25cp) vs SF d4 `9.17 cp` & d5 `7.69 cp`; **SF d4 + BT3 fusion: 5.33 cp**; 50k fusion beat SF **9–5** | 1,361–1,774 pos/s FP16 (`37–58 W` GPU) | **Genuine shallow synergy**, motivating match tests |
| 9c | GPU+CPU Hybrid Matches (`bt3`, `tvts`, `stab1`) vs SF19 1T | `tvts.py`, `hybrid_match.py`, `power_bench.py`, `evidence/match_*_vs_sf1.jsonl` | **48 games** (3 × 16g, 8 pairs, 250ms/move) | `bt3`: **21.88%** (`−221 Elo`); `tvts`: **34.38%** (`−112 Elo`, **+109 Elo over `bt3`**); `stab1`: **43.75%** (`−44 Elo`) | `bt3`: `65.8 W`; `tvts`: `58.2 W`; `stab1`: `38.3 W` (vs SF19 1T `36.6 W`, 12T `44.4 W`) | **Roadblock proven** for bolt-on consumer-GPU hybrids vs SF19 |
| 10 | **Stock Orca**: Stockfish 19 rebuilt for a few thousand nodes per move | `stockorca/`, `stockorca/results.jsonl`, `stockorca/EXPERIMENTS.md` | 4 × **10,000g** on new seeds, protocol fixed first (`confirm.sh`), plus checks | 2,500 nodes: **+148.4 (+142.9 to +154.1) Elo**; 4 ms: **+105.1 (+100.1 to +110.2) Elo**; `SaveEnergy`: **+43.6 (+38.6 to +48.5)** and **+18.1 (+13.4 to +22.8)** | CPU time 0.93×, 0.90×; saving 0.49×, 0.48×. **Joules not measured** | **Both score targets met in CPU time**, only at tiny budgets: +58.8 at 10,000 nodes, -8.3 at 100,000 |
| 10b | **Stock Orca with gears**: constants tuned further, and changed in steps towards Stockfish's as the tree grows | `stockorca/gears.json`, `stockorca/results.jsonl` (version 3) | The same protocol on new seeds, fixed first (`confirm.sh`), 4 × **10,000g** plus checks | 2,500 nodes: **+170.6 (+165.0 to +176.3) Elo**; 4 ms: **+132.3 (+127.1 to +137.5) Elo**; `SaveEnergy`: **+50.8 (+45.8 to +56.0)** and **+42.9 (+38.1 to +47.7)** | CPU time 0.97×, 0.89×; saving 0.487×, 0.499×. **Joules not measured** | **Both score targets met in CPU time**, only at tiny budgets: +71.0 at 10,000 nodes, +31.0 at 25,000, +16.6 at 100,000 |

## Key Hardware Power Curve (Ryzen 5 8645HS + RTX 4050 Laptop)

Measured via `power_bench.py` (AMD APU PPT `hwmon5/power1_input` + `nvidia-smi`):

| Workload | Throughput | APU Power | GPU Power | Total Package |
|---|---:|---:|---:|---:|
| System idle | — | ~22.3 W | ~2–12 W | ~24–35 W |
| Stockfish 19 (1 thread) | `1.29M nps` | `34.6 W` | `2.0 W` | `36.6 W` |
| Stockfish 19 (6 threads) | `7.25M nps` (`5.6×`) | `45.2 W` | ~`2.0 W` | ~`47.2 W` |
| Stockfish 19 (12 threads) | `10.49M nps` (`8.1×`) | `44.4 W` | ~`2.0 W` | ~`46.4 W` |
| BT3-768x15x24h FP16 (batch 8) | `1,361 pos/s` (`5.88 ms/batch`) | — | `37.2 W` | ~`60+ W` |
| BT3-768x15x24h FP16 (batch 32) | `1,774 pos/s` (`18.04 ms/batch`) | — | `57.6 W` | ~`80+ W` |

Notice the devastating efficiency ratio of multi-threaded Stockfish 19 on this
APU: going from 1 thread to 12 threads gives **8.1× NPS** (~`+120–150 Elo`) for
only **+9.8 W** (`34.6 W → 44.4 W`), whereas waking the discrete RTX 4050 adds
`35–58 W` on its own.

## Quick Verification Commands

```sh
# Run all 175 automated tests (CPU-pinned, single-threaded BLAS)
taskset -c 1-5 env OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest -q --tb=short

# Replay & verify saved evidence without rerunning heavy matches
.venv/bin/python report.py
.venv/bin/python race_report.py
.venv/bin/python replicate.py --report
.venv/bin/python carry_replication.py
.venv/bin/python risk_match.py
.venv/bin/python memo.py
OPENBLAS_NUM_THREADS=1 .venv/bin/python local_report.py
.venv/bin/python view_report.py

# Check hardware power sensors
.venv/bin/python power_bench.py
```
