"""Controlled equal-clock & hardware-power-measured match harness comparing:
  - sf1 / sf6: Unmodified Stockfish 19 (1 or 6 threads)
  - bt3:       Pure BT3-768x15x24h Batched PUCT-MCTS (RTX 4050, zero Stockfish)
  - tvts:      Tactically-Verified Transformer Search (BT3 PUCT + parallel SF19 leaf verification)
  - stab:      Sparse Transformer-Guided Alpha-Beta (SF19 + single micro-batch BT3 root guidance)
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import time
from typing import Optional

import chess
import chess.engine
import torch

from experiment import BASE, open_engine
from power_bench import PowerMonitor, paired_stats
from transformer_probe import FastChessformer, MODEL_DIR
from tvts import StockfishProbePool, TVTSPlayer, sf_info_to_q


class SFPlayer:
    def __init__(self, threads: int = 1, hash_mb: int = 64):
        self.threads = threads
        self.eng = open_engine(BASE)
        self.eng.configure({"Threads": threads, "Hash": hash_mb, "UCI_ShowWDL": True})
        self._game = object()

    def reset_game(self) -> None:
        self._game = object()

    def choose_move(self, board: chess.Board, time_limit_s: float) -> tuple[chess.Move, dict]:
        t0 = time.monotonic()
        res = self.eng.play(board, chess.engine.Limit(time=time_limit_s), game=self._game)
        dt = time.monotonic() - t0
        assert res.move is not None
        return res.move, {"wall_s": round(dt, 4)}

    def close(self) -> None:
        self.eng.close()


class STABPlayer:
    """Agreement-Gated Transformer Challenge (STAB-v2):
    Runs Stockfish 19 at FULL-SPEED MultiPV=1 while BT3 evaluates the root IN PARALLEL (~5 ms).
    - When BT3's #1 policy move agrees with Stockfish (~70% of moves): Stockfish uses 100% of
      the clock at MultiPV=1 with ZERO depth loss and only 1 GPU eval (~5 ms).
    - When BT3's #1 policy move disagrees with Stockfish and has strong confidence (p >= 0.25):
      Stockfish spends the last 30% of the move clock verifying BT3's challenger via a restricted
      root search. If tactically sound (within close_cp of incumbent), ONE 2-board BT3 batch
      evaluates both children and fused WDL selects the move.
    """

    def __init__(
        self,
        runner: FastChessformer,
        threads: int = 1,
        hash_mb: int = 64,
        bt_weight: float = 0.45,
        close_cp: int = 55,
        min_bt_prob: float = 0.25,
    ):
        self.runner = runner
        self.threads = threads
        self.bt_weight = bt_weight
        self.close_cp = close_cp
        self.min_bt_prob = min_bt_prob
        self.eng = open_engine(BASE)
        self.eng.configure({"Threads": threads, "Hash": hash_mb, "UCI_ShowWDL": True})
        self._game = object()
        self._gpu_exec = ThreadPoolExecutor(max_workers=1)

    def reset_game(self) -> None:
        self._game = object()

    def choose_move(self, board: chess.Board, time_limit_s: float) -> tuple[chess.Move, dict]:
        legal = list(board.legal_moves)
        if len(legal) == 1:
            return legal[0], {"wall_s": 0.0, "gpu_calls": 0, "changed": False}

        t0 = time.monotonic()
        h = self.runner.history_from_board(board)
        # Kick off BT3 root evaluation IN PARALLEL while Stockfish runs MultiPV=1!
        bt_fut = self._gpu_exec.submit(self.runner.eval_histories, [h], 1)

        # Phase 1: Full-speed MultiPV=1 Stockfish for 68% of budget
        sf_t1 = max(0.02, time_limit_s * 0.68)
        info1 = self.eng.analyse(board, chess.engine.Limit(time=sf_t1), game=self._game)
        sf_mv = info1["pv"][0]
        sc1 = info1["score"].relative
        cp1 = sc1.score(mate_score=10000)
        q_sf1, is_mate1 = sf_info_to_q(info1, board)

        root_pr = bt_fut.result()[0]
        bt_top_uci = root_pr["best"]
        bt_top_p = root_pr["policy"].get(bt_top_uci, 0.0) if bt_top_uci else 0.0

        # Case A: Forced mate, decisive advantage, BT3 agrees, or BT3 has low confidence ->
        # spend remaining 32% continuing Stockfish MultiPV=1 (ZERO wasted depth!)
        if (
            is_mate1
            or abs(cp1) > 450
            or not bt_top_uci
            or bt_top_uci == sf_mv.uci()
            or bt_top_p < self.min_bt_prob
        ):
            rem = time_limit_s - (time.monotonic() - t0)
            if rem > 0.015:
                info2 = self.eng.analyse(board, chess.engine.Limit(time=rem), game=self._game)
                sf_mv = info2["pv"][0]
            return sf_mv, {"wall_s": round(time.monotonic() - t0, 4), "gpu_calls": 1, "changed": False}

        # Case B: BT3 strongly disagrees! Tactically verify BT3's challenger with Stockfish
        bt_mv = chess.Move.from_uci(bt_top_uci)
        rem = max(0.02, time_limit_s - (time.monotonic() - t0) - 0.012)
        info_bt = self.eng.analyse(board, chess.engine.Limit(time=rem), root_moves=[bt_mv], game=self._game)
        sc_bt = info_bt["score"].relative
        cp_bt = sc_bt.score(mate_score=10000)
        q_sf_bt, is_mate_bt = sf_info_to_q(info_bt, board)

        # If Stockfish finds bt_mv is clearly better outright, adopt immediately
        if is_mate_bt and q_sf_bt > 0.5:
            return bt_mv, {"wall_s": round(time.monotonic() - t0, 4), "gpu_calls": 1, "changed": True}
        # If Stockfish tactically refutes bt_mv (worse by > close_cp), reject immediately
        if is_mate_bt or (cp1 - cp_bt) > self.close_cp:
            return sf_mv, {"wall_s": round(time.monotonic() - t0, 4), "gpu_calls": 1, "changed": False}

        # Tactically sound strategic disagreement: evaluate BOTH children in 1 GPU batch (~5 ms)
        c_preds = self.runner.eval_histories([h.copy_with_move(sf_mv), h.copy_with_move(bt_mv)], batch_size=2)
        q_bt_sf = -c_preds[0]["q"]
        q_bt_ch = -c_preds[1]["q"]

        w = self.bt_weight
        score_sf = (1.0 - w) * q_sf1 + w * q_bt_sf
        score_ch = (1.0 - w) * q_sf_bt + w * q_bt_ch
        chosen = bt_mv if score_ch > score_sf else sf_mv
        return chosen, {
            "wall_s": round(time.monotonic() - t0, 4),
            "gpu_calls": 3,
            "changed": chosen != sf_mv,
        }

    def close(self) -> None:
        self._gpu_exec.shutdown(wait=True)
        self.eng.close()


def play_game(opening_ucis: list[str], white_player, black_player, movetime_s: float, max_plies: int = 240) -> dict:
    white_player.reset_game()
    black_player.reset_game()
    board = chess.Board()
    for u in opening_ucis:
        board.push_uci(u)

    moves_played = []
    stats = {"white": {"wall_s": 0.0, "apu_j": 0.0, "gpu_j": 0.0, "moves": 0},
             "black": {"wall_s": 0.0, "apu_j": 0.0, "gpu_j": 0.0, "moves": 0}}

    # Use ONE persistent PowerMonitor? No, per-game total + per-turn timing via a single reader would be nicest,
    # or simple per-side timing with a persistent monitor sampling wall time!
    # Actually, let's measure per-side Joules cleanly by reading the raw samples from ONE game-level PowerMonitor
    # and partitioning intervals by each move's (t_start, t_end)!
    turn_spans = []  # (side, t0, t1)
    with PowerMonitor(poll_interval=0.05) as pm:
        while not board.is_game_over(claim_draw=True) and len(moves_played) < max_plies:
            side = "white" if board.turn == chess.WHITE else "black"
            player = white_player if side == "white" else black_player
            t0 = time.monotonic()
            mv, info = player.choose_move(board, time_limit_s=movetime_s)
            t1 = time.monotonic()
            assert mv in board.legal_moves, f"Illegal move {mv} on {board.fen()}"
            board.push(mv)
            moves_played.append(mv.uci())
            turn_spans.append((side, t0, t1))
            stats[side]["wall_s"] += (t1 - t0)
            stats[side]["moves"] += 1

    # Partition PowerMonitor's timestamped samples across White and Black turns!
    samples = pm._samples  # list of PowerSample(t, apu_w, gpu_w)
    if len(samples) >= 2:
        si = 0
        for side, t0, t1 in turn_spans:
            while si < len(samples) - 1 and samples[si + 1].t < t0:
                si += 1
            j = si
            while j < len(samples) - 1 and samples[j].t < t1:
                a = max(samples[j].t, t0)
                b = min(samples[j + 1].t, t1)
                if b > a:
                    dt = b - a
                    s0, s1 = samples[j], samples[j + 1]
                    if s0.apu_w is not None and s1.apu_w is not None:
                        stats[side]["apu_j"] += 0.5 * (s0.apu_w + s1.apu_w) * dt
                    if s0.gpu_w is not None and s1.gpu_w is not None:
                        stats[side]["gpu_j"] += 0.5 * (s0.gpu_w + s1.gpu_w) * dt
                j += 1

    outcome = board.outcome(claim_draw=True)
    if outcome is None or outcome.winner is None:
        result = "1/2-1/2"
        white_score = 0.5
        term = "max_plies" if outcome is None else outcome.termination.name
    elif outcome.winner == chess.WHITE:
        result = "1-0"
        white_score = 1.0
        term = outcome.termination.name
    else:
        result = "0-1"
        white_score = 0.0
        term = outcome.termination.name

    return {
        "result": result,
        "white_score": white_score,
        "termination": term,
        "plies": len(moves_played),
        "moves": moves_played,
        "stats": stats,
        "game_power": pm.result(),
    }


def load_openings(book_path: Path, count: int) -> list[dict]:
    data = json.loads(book_path.read_text())
    out = []
    if "openings" in data:
        for item in data["openings"][:count]:
            b = chess.Board()
            for san in item["opening"].split():
                b.push_san(san)
            out.append({"seed": item["seed"], "group": item.get("group", 0),
                        "ucis": [m.uci() for m in b.move_stack]})
    elif "anchors" in data:
        for item in data["anchors"][:count]:
            out.append({"seed": item["seed"], "group": 0, "ucis": item["moves"]})
    return out


def make_player(name: str, runner: Optional[FastChessformer], sf_pool: Optional[StockfishProbePool]):
    if name == "sf1":
        return SFPlayer(threads=1, hash_mb=64)
    if name == "sf6":
        return SFPlayer(threads=6, hash_mb=64)
    if name == "bt3":
        assert runner is not None
        return TVTSPlayer(runner, sf_pool=None, batch_size=16, c_puct=1.75, fpu_reduction=0.33)
    if name == "tvts":
        assert runner is not None and sf_pool is not None
        return TVTSPlayer(
            runner, sf_pool=sf_pool, batch_size=16, c_puct=1.75, fpu_reduction=0.33,
            sf_probe_nodes=1000, sf_weight=0.35, veto_delta=0.30, veto_sf_weight=0.85,
            root_guard_nodes=5000,
        )
    if name == "stab1":
        assert runner is not None
        return STABPlayer(runner, threads=1, hash_mb=64)
    if name == "stab6":
        assert runner is not None
        return STABPlayer(runner, threads=6, hash_mb=64)
    raise ValueError(f"Unknown player: {name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cand", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--book", default="evidence/risk_book.json")
    ap.add_argument("--pairs", type=int, default=8)
    ap.add_argument("--movetime", type=float, default=0.25)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    openings = load_openings(Path(args.book), args.pairs)
    needs_gpu = any(x in (args.cand, args.base) for x in ("bt3", "tvts", "stab1", "stab6"))
    needs_pool = "tvts" in (args.cand, args.base)

    runner = FastChessformer(MODEL_DIR, dtype=torch.float16, device="cuda") if needs_gpu else None
    sf_pool = StockfishProbePool(workers=4, hash_mb=16) if needs_pool else None

    cand = make_player(args.cand, runner, sf_pool)
    base = make_player(args.base, runner, sf_pool)

    out_path = Path(args.out)
    pair_scores = []
    wins = draws = losses = 0
    cand_j = base_j = cand_apu_j = base_apu_j = cand_gpu_j = base_gpu_j = 0.0
    cand_w = base_w = 0.0

    try:
        with out_path.open("w") as f:
            for idx, op in enumerate(openings):
                p_score = 0.0
                for cand_white in (True, False):
                    w_p, b_p = (cand, base) if cand_white else (base, cand)
                    g = play_game(op["ucis"], w_p, b_p, movetime_s=args.movetime)
                    c_sc = g["white_score"] if cand_white else (1.0 - g["white_score"])
                    p_score += c_sc / 2.0
                    if c_sc == 1.0:
                        wins += 1
                    elif c_sc == 0.5:
                        draws += 1
                    else:
                        losses += 1
                    cs = g["stats"]["white" if cand_white else "black"]
                    bs = g["stats"]["black" if cand_white else "white"]
                    cand_apu_j += cs["apu_j"]
                    cand_gpu_j += cs["gpu_j"]
                    cand_j += cs["apu_j"] + cs["gpu_j"]
                    cand_w += cs["wall_s"]
                    base_apu_j += bs["apu_j"]
                    base_gpu_j += bs["gpu_j"]
                    base_j += bs["apu_j"] + bs["gpu_j"]
                    base_w += bs["wall_s"]

                    rec = {"pair": idx, "seed": op["seed"], "cand": args.cand, "base": args.base,
                           "cand_white": cand_white, "cand_score": c_sc, **g}
                    print(json.dumps(rec, separators=(",", ":")), file=f, flush=True)
                pair_scores.append(p_score)
                print(f"Pair {idx+1}/{len(openings)} | W/D/L={wins}/{draws}/{losses} | "
                      f"score={100*sum(pair_scores)/len(pair_scores):.1f}% | "
                      f"cand={cand_j/max(1e-6,cand_w):.1f}W base={base_j/max(1e-6,base_w):.1f}W",
                      flush=True)
    finally:
        if hasattr(cand, "close"):
            cand.close()
        if hasattr(base, "close"):
            base.close()
        if sf_pool is not None:
            sf_pool.close()

    st = paired_stats(pair_scores)
    summary = {
        "cand": args.cand,
        "base": args.base,
        "movetime_s": args.movetime,
        "wdl": [wins, draws, losses],
        "stats": st,
        "energy": {
            "cand_total_j": round(cand_j, 1),
            "cand_apu_j": round(cand_apu_j, 1),
            "cand_gpu_j": round(cand_gpu_j, 1),
            "cand_mean_w": round(cand_j / max(1e-6, cand_w), 2),
            "base_total_j": round(base_j, 1),
            "base_apu_j": round(base_apu_j, 1),
            "base_gpu_j": round(base_gpu_j, 1),
            "base_mean_w": round(base_j / max(1e-6, base_w), 2),
            "energy_ratio_cand_over_base": round(cand_j / max(1e-6, base_j), 3),
        },
    }
    print(json.dumps(summary, indent=2))
    out_path.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
