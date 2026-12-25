# Engineering Gotchas, Fixed Bugs & Scientific Methodology

## 1. Upstream `chessnets==0.1.1` Bugs (Already Fixed in `FastChessformer`)

If you use `chessnets` with Lc0 BT3/BT4 safetensors checkpoints, **do not call
`BoardHistory.to_aux_plane()` or `decode_policy.get_move_index()` directly**.
Three critical bugs were discovered and fixed in `FastChessformer` inside
`transformer_probe.py`:

1. **Black-to-move castling plane inversion (~300 cp corruption):**
   - `BoardHistory.to_aux_plane()` leaves White castling rights in planes `104:106` and Black castling rights in planes `106:108` even when Black is to move.
   - Lc0's `INPUT_CLASSICAL_112_PLANE` expects `us_ooo, us_oo, them_ooo, them_oo` from the side-to-move's perspective.
   - Example symptom: after `5. O-O` in the Ruy Lopez, BT3 scored `+0.5067` instead of `+0.0557`.
   - Fix: swap `(104, 105) <-> (106, 107)` whenever `board.turn == chess.BLACK`.
2. **Castling policy slot mismatch (Chess960 / Lc0 encoding):**
   - `decode_policy.get_move_index()` encodes `e1g1`/`e1c1`/`e8g8`/`e8c8` directly, whereas Lc0 BT3/BT4 policy heads put castling probability on king-onto-rook slots (`e1h1`/`e1a1`/`e8h8`/`e8a8`).
   - Symptom: castling got `0.4%` prior instead of `#1` (`~55–60%`).
   - Fix: `FastChessformer.move_to_policy_index()` remaps standard castling moves to king-onto-rook squares before indexing.
3. **Missing `HistoryFill` on FEN-only positions:**
   - When a `BoardHistory` has fewer than 8 plies of history (e.g., from a FEN), zero-filled history planes cause BT3 to emit degenerate `[0, 1, 0]` or `-0.999` values.
   - Fix: repeat the earliest available board frame across empty history slots (`HistoryFill` semantics).

## 2. `python-chess` & Stockfish UCI Pitfalls

- **TT wipe on every `analyse()` call:** In `python-chess`, `engine.analyse(board, limit)` without a `game=` argument sends `ucinewgame` (clearing Stockfish's hash table) on every call, adding ~15 ms of stall per probe. Always pass a persistent object `game=self._game` and rotate that object only when starting a new game (`StockfishProbePool.clear_hash()` in `tvts.py`).
- **Interrupted iterative deepening reporting:** When a custom search patch interrupts Stockfish mid-iteration and rolls back the root move/score to depth `d-1`, you must also roll back the reported `completedDepth` (see `pool-report.patch`).
- **Fixed-node bias in offline datasets:** Collecting leaf scores with a fixed node limit drops positions that return upper/lower bounds (`fail-high`/`fail-low`), biasing the sample toward easy positions. Use completed fixed depths for offline supervised datasets (`local_depth.jsonl`).
- **Eager MCTS expansion overhead in Python:** Copying `chess.Board` for all ~35 legal children upon expanding every leaf kills throughput in Python. Store `(priors, moves)` lazily on the node and instantiate child `Board` objects only on first visit (`tvts.py`).
- **Move-time reserve for post-search guards:** Reserve `reserve_s` before ending the MCTS loop when running a root tactical safety guard so total turn time stays within `movetime`.

## 3. Hardware Power Telemetry (`power_bench.py`)

- **No root needed on AMD+NVIDIA Linux laptops:**
  - AMD APU PPT: `/sys/class/hwmon/hwmon*/name == "amdgpu"` -> `power1_input` (µW -> W), fallback `power1_average`.
  - NVIDIA GPU board draw: persistent `stdbuf -oL nvidia-smi --query-gpu=power.draw --format=csv,noheader,nounits -lms 100` behind a daemon reader thread (avoids per-poll fork overhead).
- **Watch out for two measurement artifacts:**
  1. **Alternating-turn P-state tail:** During fast 250 ms alternating turns, the GPU stays in P0/P2 idle draw during the CPU opponent's turn. Always record standalone steady-state baselines (`bench 64 <T> 16`) alongside match Joules.
  2. **Wakeup spike:** `nvidia-smi` can emit a single transient power spike when the GPU transitions from P8 sleep to P3/P0. Keep a short warmup inference before starting the timed window.

## 4. Scientific Protocol (Preventing False Positives)

Both `ReplyPool` (+6.25% pilot -> −0.78% replication) and `Carry Invest` (+3.13% pilot -> −3.12% replication) would have been falsely declared wins without strict discipline. Enforce these rules in every future experiment:

1. **Frozen manifests:** Before running a confirmation match, freeze binary SHA-256 hashes and opening histories into a manifest JSON using exclusive file creation.
2. **Stratified, reversed-color opening pairs:** Play every opening as both White and Black against the baseline; treat each pair `(white_score + black_score) / 2` as one statistical unit for bootstrap CIs (`power_bench.paired_stats`).
3. **Never pool pilot and replication games** or reuse pilot openings for confirmation.
4. **Always include an ablation control:**
   - Cache-warming control (run the same probes without changing move order)
   - Equal-average-budget fixed control (when testing adaptive node/time allocation)
   - Shuffled-signal control (when testing a learned predictor/adviser)
5. **Never extrapolate shallow-search regret to Elo:** BT3 + SF d4 slashed ≥25 cp misses in half (`12.24% -> 6.09%`), yet `stab1` still scored `43.75%` (`−44 Elo`) at `250 ms/move` because depth-20 Stockfish tactical search scales far beyond depth-4 proxies.
6. **Legal replay:** Verify every game's moves, starting opening, colors, and termination rule programmatically (`chess.Board` replay).
