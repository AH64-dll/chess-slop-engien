---
name: chess-engine-research
description: >-
  Scientific research playbook, negative-result ledger, hardware ceiling
  measurements, and experimental harness for trying to beat Stockfish 19
  (+100 Elo and/or -50% wall energy). Use when continuing chess engine
  research in this repository, designing new search/evaluation architectures,
  running controlled Stockfish/Lc0 hybrid matches, or measuring APU+GPU energy.
---

# Chess Engine Research Skill (Stockfish 19 Breakthrough Investigation)

Use this skill before proposing, implementing, or benchmarking any new chess
engine architecture in this repository. It captures **9 completed experimental
campaigns, 800+ controlled games, 175 passing tests, and direct cycle/wattage
measurements** so future agents do not repeat refuted ideas or hit already-solved
engineering traps.

## 1. Mission, Baseline & Current Verdict

- **Baseline to beat:** Stockfish 19, pinned at upstream commit
  `edb0d9db6731067ec50ce619ff372b463bc4dd5d` with default network
  `nn-1a298aa575a0.nnue` (`SFNNv16`, `L1=1024`, `HalfKAv2_hm + FullThreats +
  PP_3Wide`, AVX-512 ICL).
- **Target criteria:**
  1. **+100 Elo** vs Stockfish 19 (`≥ 64.01%` match score, requires draw rate
     `< 72%` even with zero losses) at equal clocks and `≤ 1.0×` wall energy, OR
  2. **≤ 50% wall energy** within 5 Elo (`≥ 49.28%` one-sided confidence floor).
- **Reference hardware:** AMD Ryzen 5 8645HS (6C/12T, AVX-512) + NVIDIA GeForce
  RTX 4050 Laptop GPU (6 GB VRAM).
  - Stockfish 19 `bench 64 <T> 16` baselines (`power_bench.py`):
    - **1 thread:** `1.29M nps` @ `34.6 W` APU (+`2.0 W` idle GPU = `36.6 W`)
    - **6 threads:** `7.25M nps` (`5.6×`) @ `45.2 W` APU
    - **12 threads:** `10.49M nps` (`8.1×`) @ `44.4 W` APU
- **Current scientific status:** **Outcome 1 — Empirically Proven Roadblock**
  for both (a) pure-CPU wrappers/schedulers/caches around Stockfish 19's frozen
  NNUE and (b) bolt-on consumer-GPU Transformer hybrids (BT3-768x15x24h on RTX
  4050) at equal energy/clock against Stockfish 19.
- **Exception, very small budgets:** Stock Orca (`stockorca/`) meets both score targets at
  2,500 nodes and at 4 ms per move on one thread, **in CPU time only** (no Joules measured yet).
  The ceilings below were measured at 100,000 to 1,000,000 nodes per move and do not bind there. Read
  `stockorca/EXPERIMENTS.md` before trying anything at small budgets: about 20 ideas failed.

## 2. Hard Quantitative Ceilings (Do Not Violate These Math Bounds)

Measured on Stockfish 19 across 96 positions (`20,408,190` nodes, `9,188,463`
NNUE evaluations) in `audit_ceilings.py` -> `evidence/ceilings.json` and
`memo.py` -> `evidence/memo.jsonl`:

| Bottleneck | Measured Fact | Hard Implication |
|---|---|---|
| **NNUE total cycles** | **47.51%** of total search cycles (`43.00%` accumulator updates, `4.08%` feature transform, `0.43%` dense MLP `fc_0/1/2`) | Even a **0-ns magic NNUE** yields at most **1.905× speedup** (`52.5%` energy). Cannot reach `-50%` energy or `+100 Elo` (~4–5× speedup needed). |
| **Non-NNUE search cycles** | **52.49%** in `search()`, movegen, `do_move`, TT, `MovePicker`, history | Hard floor on any evaluation-only optimization. |
| **Lazy eval (`psqt` vs `beta`)** | Mean `|positional| = 362.4` (~175 cp); `psqt` safely `> 800` units from `beta` on only **8.72%** of evals | Max possible lazy-eval cycle saving is `≤ 4.1%`. Skipping only `fc_0/1/2` saves `< 0.5%`. |
| **Exact NNUE repeats after TT** | **0.37%** @ 100k nodes, **3.28%** @ 1M nodes (**1.96%** aggregate) | Stockfish's TT already eliminates 96.7%–99.6% of repeats. A 32k direct-mapped cache ran **7.3% slower** (`1.073×`). |
| **Move ordering & cutoffs** | **85.91%** of beta cutoffs happen on Move #1 (**93.85%** top-2, **97.83%** top-4); wasted loop nodes before cutoff are **4.59%–7.91%** per depth tier | Even an **omniscient zero-cost ordering oracle** saves `≤ 20–25%` of nodes (~`+15–20 Elo`). |
| **ALL-nodes & LMR** | **49.4%–59.8%** of loop nodes are ALL-nodes; LMR fail-high rate is **4.65%** | Half the tree cannot be pruned by better move ordering; LMR already predicts fail-lows 95.35% of the time. |
| **Language rewrite** | Stockfish 19 is already hand-tuned C++17 + AVX-512 intrinsics | Rewriting in Rust/Assembly will not yield a breakthrough. |

## 3. Do-Not-Repeat Ledger (9 Refuted Approaches)

Read `references/experiments-ledger.md` for full statistics, evidence paths, and
reproduction commands. Summary of what was already built and disproven:

1. **Exact 3-ply DAG dominance (`dominance.py`, `frontier.py`, `deferred.py`)** — Proved 5 real chess comparisons with an unevaluated shared leaf, but cost **+4.4% more leaves** than alpha-beta even ignoring graph construction.
2. **4-rank correlated residual adviser (`relational.patch`, `adviser.py`)** — Shuffled scenarios matched the PCA model on held-out opportunity; deeper 200k-node audit preferred stock Stockfish 14–9 on disagreements; pilot 51.56% (32g) / 53.13% (16g).
3. **Cold pooled opponent-reply racing (`race.py`)** — Saved 25.87% nodes vs artificial finite-horizon alpha-beta, but lost heavily to selective warm-TT Stockfish at matched nodes (26 vs 14 worse choices).
4. **Native `ReplyPool` threshold test (`pool.patch`)** — Pilot 56.25% (32g) **failed to replicate** on 128 fresh games (**49.22%**, e-value `750,097` against +100 Elo); gains were mostly TT cache warming.
5. **Cross-turn node credit transfer (`carry.patch`)** — Pilot 53.13% (48g) **failed to replicate** on 192 fresh games (**46.88%** vs **52.34%** for fixed average budget).
6. **Learned early-stopping risk controller (`risk.patch`, `carry_risk.py`)** — Cut CPU time to `44.59%`, but collapsed in strength to **35.94%** vs fixed 23k (`39.84%`) over 128 games.
7. **Per-opening local residual evaluator & shallow-trajectory combiner (`local_eval.py`, `local_views.py`)** — Local piece-square/attack fits *worsened* MAE (`24.76 → 26.83 cp`) and regret (`9.17 → 10.12 cp`); trajectory blending (`8.35 cp`) still lost to 1 extra ply of ordinary search (`7.69 cp`).
8. **Exact NNUE memoization (`memo.patch`, `memo.py`)** — Only `1.96%` repeats exist after TT; bounded cache slowed wall time by **7.3%**.
9. **Bolt-on RTX 4050 BT3-768x15x24h Transformer hybrids (`tvts.py`, `hybrid_match.py`)** — Genuine shallow-search synergy (BT3 1-node `5.82 cp` regret vs SF d4 `9.17 cp`; SF d4 + BT3 fusion `5.33 cp`; sparse 50k fusion beat SF 50k 9–5). However, at `250 ms/move` against 1-thread SF19 (~350k nodes, ~3500+ Elo):
   - Pure BT3 PUCT-MCTS (`bt3`, ~260 evals/move): **21.88%** (`−221 Elo`, `65.8 W`)
   - Uncertainty-Gated TVTS (`tvts`, BT3 + 4-worker SF 1k-node probes + 5k root guard): **34.38%** (`−112 Elo`, `58.2 W`) — **+109 Elo over pure BT3 at lower wattage**, yet still `−112 Elo` behind 1T SF19 (`~−235 Elo` behind equal-wattage 12T SF19).
   - Agreement-Gated STAB-v2 (`stab1`, 1T SF19 + concurrent 5 ms BT3 root challenge): **43.75%** (`−44 Elo`, `38.3 W`).

## 4. Critical Engineering Pitfalls Already Solved

Read `references/gotchas-and-methodology.md` before writing any GPU/UCI/power
code. The top traps:

- **3 upstream `chessnets==0.1.1` bugs** (fixed in `FastChessformer` in `transformer_probe.py`):
  1. `to_aux_plane()` did not swap White/Black castling planes on Black's turn (~300 cp corruption!).
  2. `get_move_index()` mapped standard castling (`e1g1`) instead of Lc0 king-onto-rook slots (`e1h1`).
  3. FEN-only inputs without 8 moves of history lacked Lc0 `HistoryFill` frame repetition.
- **`python-chess` `ucinewgame` stall:** Calling `eng.analyse(board, limit)` without a persistent `game=` object clears Stockfish's TT on every probe (~15 ms penalty). Always reuse a per-game token (`StockfishProbePool` in `tvts.py`).
- **Alternating-turn GPU power bleed:** In fast alternating 250 ms games, the RTX 4050 stays in its P0/P2 idle tail during the opponent's turn. Always compare steady-state power against standalone `power_bench.py` baselines.
- **Pilot overfitting:** Both `ReplyPool` (56.25% → 49.22%) and `Carry Invest` (53.13% → 46.88%) showed positive pilots on small opening sets that completely reversed on fresh frozen books. Never claim strength without a frozen replication book and reversed colors.

## 5. Standard Verification Workflow

Before accepting any new code or research claim in this repo:

1. **Run the full test suite** (must stay green — currently 175 tests):
   ```sh
   taskset -c 1-5 env OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest -q --tb=short
   ```
2. **Bit-exact off-switch test:** Any Stockfish C++ patch must prove bit-exact parity (`bestmove`, `depth`, `nodes`) with unmodified `.work/stockfish` when its UCI option is `0`.
3. **Frozen book + reversed colors + paired bootstrap:** Use `power_bench.paired_stats()` and stratified opening books (`evidence/risk_book.json` or fresh seeds). Treat each reversed-color pair as one observation.
4. **Measure real hardware Joules:** Wrap runs with `power_bench.PowerMonitor` (reads AMD APU PPT via `/sys/class/hwmon/*/power1_input` + persistent `nvidia-smi`). Never equate node counts or CPU ticks with wall energy.
5. **Audit disagreements with a stronger referee** and legally replay every PGN/JSONL game.

## 6. Promising Directions for Future Agents

If continuing this work, **pivot the goal or compute scale** rather than adding another wrapper around Stockfish 19's existing search:

1. **TVTS vs Pure Lc0 (Native C++/TensorRT/ONNX):** TVTS already beat pure Python BT3 MCTS by **+109 Elo at lower wattage** (`58.2 W` vs `65.8 W`) using `value_st_err` uncertainty gating + 1,000-node Stockfish tactical veto. Porting TVTS into native Lc0 C++ (CUDA/TensorRT/FP8 with BT4) could credibly test whether **uncertainty-gated alpha-beta tactical verification beats pure Lc0** on equal GPU+CPU hardware — a publishable contribution even if Stockfish 19 remains ahead on pure CPU wattage.
2. **Next-Gen Evaluator Training (Requires Cluster Compute):** To genuinely beat Stockfish 19 by +100 Elo or −50% energy, train a **new neural architecture from scratch** (billions of positions):
   - Distill Chessformer global spatial attention into a sub-microsecond incrementally updatable CPU architecture (breaking the `43.0%` accumulator bottleneck), OR
   - Train a compact sparse/quantized Transformer specifically for low-wattage NPUs/Tensor Cores with a learned policy+uncertainty head co-designed for hybrid alpha-beta verification.
3. **Accumulator Kernel Research:** Since `43.00%` of Stockfish 19's cycles are in `HalfKAv2_hm + FullThreats + PP_3Wide` accumulator updates (`nnue_accumulator.cpp`), any genuine CPU-only speedup must compress or sparsify the `HalfKAv2_hm` / `FullThreats` feature set or incremental update pipeline without losing eval accuracy.
4. **Domain Transfer:** The `value_st_err`-gated hybrid MCTS + tactical alpha-beta veto (`tvts.py`) and paired-bootstrap power harness (`power_bench.py`) transfer cleanly to games where classical alpha-beta is weaker (e.g., Shogi, Chess variants, Fairy-Stockfish variants, or imperfect-information/custom board games).

## 7. Repository Map

- **Core research docs:** `RESULTS.md` (all 9 experiments & verdict), `ARCHITECTURE.md` (formal dominance proofs & review), `RESEARCH.md` (initial theory & break-even math), `SEARCH.md`, `EVALUATION.md`, `README.md`.
- **Skill references:** `references/experiments-ledger.md`, `references/gotchas-and-methodology.md`.
- **Native Stockfish 19 patches:** `build.sh`, `relational.patch`, `pool.patch`, `pool-report.patch`, `carry.patch`, `risk.patch`, `memo.patch`.
- **Ceiling & power instrumentation:** `audit_ceilings.py`, `power_bench.py`.
- **GPU Transformer & hybrids:** `transformer_probe.py`, `tvts.py`, `hybrid_match.py`.
- **Evidence & tests:** `evidence/` (all raw JSONL/PGN/JSON logs & frozen books), `tests/` (175 automated tests).
