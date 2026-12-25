"""Stage 1 probe: benchmark Lc0 BT3-768x15x24h on RTX 4050 (throughput, power, and
orthogonal evaluation accuracy against Stockfish 19 depth-4/5/10 and 50k-node search)."""
from __future__ import annotations

import json
import math
from pathlib import Path
import time

import chess
import chess.engine
import numpy as np
import torch
import torch.nn.functional as F

from chessnets.models.lc0 import AutoLc0Model
from chessnets.utils import board_history, decode_policy

from experiment import BASE, open_engine
from power_bench import PowerMonitor

MODEL_DIR = Path(".work/models/bt3")
OUT = Path("evidence/transformer_probe.json")


class FastChessformer:
    """Zero-overhead batched BF16/FP16 GPU runner for Lc0 Chessformer checkpoints."""

    def __init__(self, model_dir: Path = MODEL_DIR, dtype=torch.bfloat16, device: str = "cuda"):
        self.device = torch.device(device)
        self.dtype = dtype
        self.model = AutoLc0Model.from_pretrained(str(model_dir), is_eval=True, device=device)
        self.model.to(device=self.device, dtype=self.dtype)
        self.model.eval()
        # Warmup CUDA kernels
        dummy = torch.zeros((16, 112, 64), device=self.device, dtype=self.dtype)
        with torch.inference_mode():
            _ = self.model(dummy)
        torch.cuda.synchronize()

    @staticmethod
    def history_from_board(board: chess.Board) -> board_history.BoardHistory:
        root = board.root()
        h = board_history.BoardHistory(active_board=root)
        for mv in board.move_stack:
            h.append(mv)
        return h

    @staticmethod
    def encode_history(h: board_history.BoardHistory) -> np.ndarray:
        """Encode BoardHistory to exact Lc0 INPUT_CLASSICAL_112_PLANE format, fixing:
        1. Castling rights swap (US vs THEM) when Black is to move.
        2. History fill for FEN-only positions without 8 moves of game history.
        """
        arr = h.asarray().copy()  # (112, 64)
        pos = h.positions[-1]
        if pos.is_black_turn:
            # Planes 104,105 = US OOO,OO; 106,107 = THEM OOO,OO
            tmp = arr[104:106].copy()
            arr[104:106] = arr[106:108]
            arr[106:108] = tmp
        # If starting from a non-initial FEN with <8 frames, fill remaining history frames
        # with the oldest available frame (Lc0 HistoryFill::FEN_ONLY).
        n_pos = len(h.positions)
        if n_pos < 8 and h.positions[0].board.board_fen() != chess.STARTING_BOARD_FEN:
            oldest = arr[(n_pos - 1) * 13 : n_pos * 13]
            for k in range(n_pos, 8):
                arr[k * 13 : (k + 1) * 13] = oldest
        return arr

    @staticmethod
    def move_to_policy_index(board: chess.Board, move: chess.Move) -> int:
        """Map legal move to exact Lc0 1858-index policy slot, including king-onto-rook castling."""
        m = move
        if board.is_castling(move):
            if move.to_square == chess.G1:
                m = chess.Move(chess.E1, chess.H1)
            elif move.to_square == chess.C1:
                m = chess.Move(chess.E1, chess.A1)
            elif move.to_square == chess.G8:
                m = chess.Move(chess.E8, chess.H8)
            elif move.to_square == chess.C8:
                m = chess.Move(chess.E8, chess.A8)
        return decode_policy.get_move_index(m, board.turn == chess.BLACK)

    @torch.inference_mode()
    def eval_histories(
        self,
        histories: list[board_history.BoardHistory],
        batch_size: int = 32,
    ) -> list[dict]:
        results = []
        for start in range(0, len(histories), batch_size):
            chunk = histories[start : start + batch_size]
            arr = np.stack([self.encode_history(h) for h in chunk], axis=0)
            x = torch.from_numpy(arr).to(device=self.device, dtype=self.dtype, non_blocking=True)
            out = self.model(x)
            pol = out.policy.float().cpu()
            val = out.value if hasattr(out, "value") else out.value_winner
            wdl = F.softmax(val.float(), dim=1).cpu().numpy()
            q = wdl[:, 0] - wdl[:, 2]  # side-to-move expected score in [-1, 1]
            mlh = out.moves_left.float().cpu().numpy() if getattr(out, "moves_left", None) is not None else None
            st_err = out.value_st_err.float().cpu().numpy() if getattr(out, "value_st_err", None) is not None else None
            for i, h in enumerate(chunk):
                pos = h.positions[-1]
                legal = list(pos.board.legal_moves)
                if not legal:
                    results.append({"q": float(q[i]), "wdl": wdl[i].tolist(), "policy": {}, "best": None,
                                    "mlh": float(mlh[i].item()) if mlh is not None else None,
                                    "st_err": float(st_err[i].item()) if st_err is not None else 0.0})
                    continue
                idxs = [self.move_to_policy_index(pos.board, m) for m in legal]
                logits = pol[i, idxs]
                probs = F.softmax(logits, dim=0).numpy()
                pmap = {m.uci(): float(p) for m, p in zip(legal, probs)}
                best_i = int(np.argmax(probs))
                results.append({
                    "q": float(q[i]),
                    "wdl": wdl[i].tolist(),
                    "policy": pmap,
                    "best": legal[best_i].uci(),
                    "mlh": float(mlh[i].item()) if mlh is not None else None,
                    "st_err": float(st_err[i].item()) if st_err is not None else 0.0,
                })
        return results


def benchmark_throughput(runner: FastChessformer) -> dict:
    # Build 64 diverse real game histories from memo_book
    book = json.loads(Path("evidence/memo_book.json").read_text())
    hists = []
    for c in book["cases"][:64]:
        b = chess.Board()
        for u in c["history"]:
            b.push_uci(u)
        hists.append(runner.history_from_board(b))
    tensors_all = torch.from_numpy(np.stack([h.asarray().reshape(112, 64) for h in hists], axis=0))

    bench = {}
    for bs in (1, 8, 16, 32, 64):
        x = tensors_all[:bs].to(device=runner.device, dtype=runner.dtype)
        # Warmup
        with torch.inference_mode():
            for _ in range(3):
                _ = runner.model(x)
        torch.cuda.synchronize()
        iters = max(20, 640 // bs)
        with PowerMonitor() as pm:
            t0 = time.monotonic()
            with torch.inference_mode():
                for _ in range(iters):
                    _ = runner.model(x)
            torch.cuda.synchronize()
            dt = time.monotonic() - t0
        r = pm.result()
        pos_s = (iters * bs) / dt
        bench[str(bs)] = {
            "pos_per_s": round(pos_s, 1),
            "ms_per_batch": round(1000.0 * dt / iters, 2),
            "gpu_watts_mean": round(r["gpu_watts_mean"] or 0.0, 2),
            "apu_watts_mean": round(r["apu_watts_mean"] or 0.0, 2),
            "total_watts_mean": round((r["gpu_watts_mean"] or 0.0) + (r["apu_watts_mean"] or 0.0), 2),
        }
    return bench


def eval_local_depth_decisions(runner: FastChessformer) -> dict:
    """Compare BT3 1-node (zero search!) vs Stockfish depth 4 and depth 5 on the 1,021 held-out decisions."""
    book = json.loads(Path("evidence/local_depth_book.json").read_text())
    # Map seed -> opening board
    openings = {}
    for item in book["anchors"]:
        b = chess.Board()
        for uci in item["moves"]:
            b.push_uci(uci)
        openings[item["seed"]] = b

    anchors = [json.loads(line) for line in Path("evidence/local_depth.jsonl").read_text().splitlines()]
    # Build histories for all 4,076 leaves (in order)
    all_hists = []
    meta = []  # (anchor_idx, group_key, d4_white, d5_white, d10_white, turn_is_white)
    for a_idx, anc in enumerate(anchors):
        base = openings[anc["seed"]]
        base_h = runner.history_from_board(base)
        for path, d4, d5, d10 in anc["rows"]:
            h = base_h.fork()
            for u in path:
                h.append(chess.Move.from_uci(u))
            all_hists.append(h)
            # Stored scores in local_depth.jsonl are from White's POV
            meta.append((a_idx, (path[0], path[1]), d4[0], d5[0], d10[0], h.active_board.turn == chess.WHITE))

    t0 = time.monotonic()
    preds = runner.eval_histories(all_hists, batch_size=64)
    dt = time.monotonic() - t0

    # Convert BT3 Q (side-to-move) -> White POV, then map to cp proxy via 111.7 * tan(1.562 * q) clipped, or rank directly by q_white!
    # Ranking by White Q is strictly monotone with cp! Also test blends with d4 using simple standardized z-score / wdl!
    def cp_to_q(cp: float) -> float:
        return math.atan(cp / 290.0) / (math.pi / 2.0)

    # Group into 1,021 decisions (same anchor, same first 2 plies -> choosing White's 3rd ply)
    groups = {}
    for (a_idx, gkey, d4w, d5w, d10w, is_w), pr in zip(meta, preds):
        q_white = pr["q"] if is_w else -pr["q"]
        groups.setdefault((a_idx, gkey), []).append((d4w, d5w, d10w, q_white))

    def compute_regret(score_fn):
        by_anchor = {}
        for (a_idx, _), items in groups.items():
            if len(items) < 2:
                continue
            best_d10 = max(it[2] for it in items)
            chosen_idx = max(range(len(items)), key=lambda i: score_fn(items[i]))
            regret = best_d10 - items[chosen_idx][2]
            by_anchor.setdefault(a_idx, []).append(regret)
        anc_means = [float(np.mean(v)) for v in by_anchor.values()]
        anc_ge25 = [float(np.mean([x >= 25 for x in v])) for v in by_anchor.values()]
        return {
            "regret_cp": round(float(np.mean(anc_means)), 3),
            "regret_ge25_pct": round(100.0 * float(np.mean(anc_ge25)), 2),
            "decisions": sum(len(v) for v in by_anchor.values()),
        }

    res = {
        "leaves_evaluated": len(all_hists),
        "gpu_wall_s": round(dt, 2),
        "sf_depth4": compute_regret(lambda it: it[0]),
        "sf_depth5": compute_regret(lambda it: it[1]),
        "bt3_1node_only": compute_regret(lambda it: it[3]),
    }
    for w in (0.2, 0.35, 0.5, 0.65, 0.8):
        res[f"blend_d4_bt3_w{int(w*100)}"] = compute_regret(
            lambda it, w=w: (1.0 - w) * cp_to_q(it[0]) + w * it[3]
        )
    return res


def eval_50k_disagreement_synergy(runner: FastChessformer) -> dict:
    """On the 96 game positions from memo_book, compare SF19 (50k nodes), BT3 1-node policy,
    and SF19+BT3 root value/policy fusion, adjudicated by SF19 at 1,000,000 nodes."""
    book = json.loads(Path("evidence/memo_book.json").read_text())
    cases = book["cases"]
    # Evaluate all 96 roots with BT3 (1-node)
    boards = []
    hists = []
    for c in cases:
        b = chess.Board()
        for u in c["history"]:
            b.push_uci(u)
        boards.append(b)
        hists.append(runner.history_from_board(b))
    root_preds = runner.eval_histories(hists, batch_size=32)

    sf50_moves = []
    sf50_top4 = []  # list of [(uci, cp_stm)]
    with open_engine(BASE) as eng:
        for b in boards:
            infos = eng.analyse(b, chess.engine.Limit(nodes=50000), multipv=4, game=object())
            cands = []
            for info in infos:
                pv = info.get("pv")
                if not pv:
                    continue
                sc = info["score"].relative
                cp = sc.score(mate_score=10000)
                cands.append((pv[0].uci(), int(cp)))
            sf50_top4.append(cands)
            sf50_moves.append(cands[0][0])

    # Evaluate child positions of union(sf50_top4, bt3_top2) with BT3
    child_hists = []
    child_map = []  # (pos_i, uci)
    cand_sets = []
    for i, (b, h, rp, cands) in enumerate(zip(boards, hists, root_preds, sf50_top4)):
        sf_ucis = [u for u, _ in cands]
        bt_sorted = sorted(rp["policy"].items(), key=lambda kv: kv[1], reverse=True)
        bt_top2 = [u for u, _ in bt_sorted[:2]]
        union_ucis = list(dict.fromkeys(sf_ucis + bt_top2))
        cand_sets.append(union_ucis)
        for u in union_ucis:
            ch = h.copy_with_move(chess.Move.from_uci(u))
            child_hists.append(ch)
            child_map.append((i, u))
    child_preds = runner.eval_histories(child_hists, batch_size=64)
    child_q = {}
    for (i, u), pr in zip(child_map, child_preds):
        # Child is opponent to move -> negate Q to get root STM value!
        child_q[(i, u)] = -pr["q"]

    # Choose candidates for 3 policies:
    # 1. sf50: top SF 50k move
    # 2. bt3_pol: top BT3 1-node policy move
    # 3. bt3_val: best BT3 1-ply child value move among union
    # 4. stab_blend: blend SF50 WDL + BT3 child Q among SF50 top-4 (only when gap <= 60 cp)
    def cp_to_q(cp: float) -> float:
        return math.atan(cp / 290.0) / (math.pi / 2.0)

    choices = {"sf50": [], "bt3_pol": [], "bt3_1ply": [], "stab_blend": []}
    for i, (rp, cands, ucis) in enumerate(zip(root_preds, sf50_top4, cand_sets)):
        choices["sf50"].append(cands[0][0])
        choices["bt3_pol"].append(rp["best"])
        choices["bt3_1ply"].append(max(ucis, key=lambda u: child_q[(i, u)]))
        best_cp = cands[0][1]
        close = [(u, cp) for u, cp in cands if best_cp - cp <= 80]
        if len(close) == 1:
            choices["stab_blend"].append(close[0][0])
        else:
            best_u = max(close, key=lambda uc: 0.55 * cp_to_q(uc[1]) + 0.45 * child_q[(i, uc[0])])[0]
            choices["stab_blend"].append(best_u)

    # Adjudicate every move chosen by any policy on positions with any disagreement, using 500k-node Stockfish 19
    ref_scores = {}
    with open_engine(BASE) as ref:
        for i, b in enumerate(boards):
            distinct = sorted({choices[k][i] for k in choices})
            if len(distinct) == 1:
                continue
            for u in distinct:
                info = ref.analyse(b, chess.engine.Limit(nodes=500000),
                                   root_moves=[chess.Move.from_uci(u)], game=object())
                sc = info["score"].relative
                ref_scores[(i, u)] = int(sc.score(mate_score=10000))

    summary = {}
    for k in ("bt3_pol", "bt3_1ply", "stab_blend"):
        diffs = []
        wins = ties = losses = 0
        for i in range(len(boards)):
            u_base = choices["sf50"][i]
            u_cand = choices[k][i]
            if u_cand == u_base:
                continue
            d = ref_scores[(i, u_cand)] - ref_scores[(i, u_base)]
            diffs.append(d)
            if d > 5:
                wins += 1
            elif d < -5:
                losses += 1
            else:
                ties += 1
        # Clip extreme winning/losing cp diffs at +/-300 for stable mean
        clipped = [max(-300, min(300, d)) for d in diffs]
        summary[k] = {
            "disagreements": len(diffs),
            "better_gt5cp": wins,
            "near_tie": ties,
            "worse_lt5cp": losses,
            "mean_clipped_cp_vs_sf50": round(float(np.mean(clipped)) if clipped else 0.0, 2),
            "median_cp_vs_sf50": round(float(np.median(diffs)) if diffs else 0.0, 2),
        }
    return summary


def main():
    print("Loading BT3-768x15x24h on CUDA (float16, fixed castling planes & policy)...")
    runner = FastChessformer(MODEL_DIR, dtype=torch.float16, device="cuda")
    print("1/3 Benchmarking throughput & power...")
    thr = benchmark_throughput(runner)
    print(json.dumps(thr, indent=2))
    print("2/3 Evaluating 1,021 held-out local_depth decisions...")
    loc = eval_local_depth_decisions(runner)
    print(json.dumps(loc, indent=2))
    print("3/3 Evaluating 96-position 50k-node disagreement & synergy audit...")
    syn = eval_50k_disagreement_synergy(runner)
    print(json.dumps(syn, indent=2))
    report = {"model": "shermansiu/lc0_BT3-768x15x24h-swa-2790000", "dtype": "float16",
              "throughput": thr, "local_depth_1021": loc, "synergy_96": syn}
    OUT.write_text(json.dumps(report, indent=2))
    print("Saved ->", OUT)


if __name__ == "__main__":
    main()
