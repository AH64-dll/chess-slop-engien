# Agent Handoff & Research Rules

This repository documents a completed, evidence-driven scientific investigation
into beating **Stockfish 19** (`+100 Elo` at equal clocks/energy and/or `-50%`
wall energy) on consumer hardware (AMD Ryzen 5 8645HS + NVIDIA RTX 4050 Laptop).

## Read This First

Load the workspace skill before making plans or writing code:

- **Agent Skill (start here):** [`.agents/skills/chess-engine-research/SKILL.md`](.agents/skills/chess-engine-research/SKILL.md)
- **All 9 experiments & power curves:** [`.agents/skills/chess-engine-research/references/experiments-ledger.md`](.agents/skills/chess-engine-research/references/experiments-ledger.md)
- **Solved bugs & test protocol:** [`.agents/skills/chess-engine-research/references/gotchas-and-methodology.md`](.agents/skills/chess-engine-research/references/gotchas-and-methodology.md)
- **Full scientific report:** [`RESULTS.md`](RESULTS.md)
- **Architecture proofs & theory:** [`ARCHITECTURE.md`](ARCHITECTURE.md), [`RESEARCH.md`](RESEARCH.md)

## Current State

- **Status:** Reached **Outcome 1 (Empirically Proven Roadblock)** across 9
  implemented architectures/audits and 800+ controlled games.
- **Exception at very small budgets:** [Stock Orca](stockorca/README.md) beats Stockfish 19
  by +170.6 (+165.0 to +176.3) Elo at 2,500 nodes per move and +132.3 (+127.1 to +137.5) at 4 ms, and still leads
  with half the CPU time. Not shown: energy in Joules (run `stockorca/laptop.sh` on the reference
  laptop), or any advantage at normal thinking times. With four threads the lead at 4 ms is
  +62.7 (+52.9 to +72.6). Everything that was tried is in [`stockorca/EXPERIMENTS.md`](stockorca/EXPERIMENTS.md), the engine's
  structure in [`stockorca/STRUCTURE.md`](stockorca/STRUCTURE.md), all results in
  [`stockorca/BENCHMARKS.md`](stockorca/BENCHMARKS.md).
- **Test suite:** `175 passed` (plus 36 in `tests/test_stockorca.py` after `stockorca/build.sh`) via:
  ```sh
  taskset -c 1-5 env OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest -q --tb=short
  ```
- **Build & assets:** `.work/` (compiled Stockfish binaries and downloaded BT3
  weights) and `.venv/` are gitignored; run `./build.sh` to rebuild Stockfish 19
  and patches from pinned upstream commit `edb0d9db6731067ec50ce619ff372b463bc4dd5d`.

## Non-Negotiable Research Rules

1. **Do not repeat the 9 refuted approaches** listed in the skill ledger unless
   a fundamental bottleneck (such as training a new evaluator at cluster scale
   or porting TVTS to native C++/TensorRT to target Lc0) has changed.
2. **Never claim Elo from shallow proxies or small pilots** — require frozen
   opening manifests, reversed-color pairs, ablation controls, and hardware
   APU+GPU Joule telemetry (`power_bench.py`).
3. **Preserve bit-exact parity** when any Stockfish UCI experimental option is
   disabled (`0`), and keep all automated tests passing.
