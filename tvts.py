"""Tactically-Verified Transformer Search (TVTS) & Sparse Transformer-Guided Alpha-Beta (STAB).

Clean, reproducible research implementations for head-to-head testing against:
  1. Pure Stockfish 19 (1-thread and 6-thread equal-power controls)
  2. Pure Chessformer PUCT-MCTS (BT3-768x15x24h on RTX 4050, zero Stockfish probes)
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import math
import time
from typing import Optional

import chess
import chess.engine
import numpy as np
import torch
import torch.nn.functional as F

from chessnets.utils import board_history, decode_policy

from experiment import BASE, open_engine
from transformer_probe import FastChessformer


def sf_info_to_q(info: dict, board: chess.Board) -> tuple[float, bool]:
    """Convert Stockfish UCI info (with UCI_ShowWDL) to (expected_score in [-1, 1], is_mate)."""
    score = info["score"].relative
    if score.is_mate():
        m = score.mate()
        if m is not None and m > 0:
            return 1.0, True
        return -1.0, True
    wdl = info.get("wdl")
    if wdl is not None:
        rel = wdl.relative
        total = rel.wins + rel.draws + rel.losses
        if total > 0:
            return (rel.wins - rel.losses) / total, False
    cp = score.score(mate_score=10000)
    return math.atan(cp / 290.0) / (math.pi / 2.0), False


class StockfishProbePool:
    """Thread-safe pool of persistent Stockfish 19 workers with UCI_ShowWDL enabled."""

    def __init__(self, workers: int = 2, hash_mb: int = 16, binary: str = BASE):
        self.workers = workers
        self.engines = []
        for _ in range(workers):
            eng = open_engine(binary)
            eng.configure({"Hash": hash_mb, "UCI_ShowWDL": True})
            self.engines.append(eng)
        self._pool = ThreadPoolExecutor(max_workers=workers)
        self._game = object()

    def probe_batch(self, boards: list[chess.Board], nodes: int) -> list[tuple[float, bool]]:
        if not boards:
            return []
        # Split boards round-robin across persistent engines
        buckets: list[list[tuple[int, chess.Board]]] = [[] for _ in range(self.workers)]
        for idx, b in enumerate(boards):
            buckets[idx % self.workers].append((idx, b))
        game_tok = self._game

        def run_worker(eng, items):
            out = []
            for idx, b in items:
                if b.is_game_over(claim_draw=True):
                    res = b.outcome(claim_draw=True)
                    if res is None or res.winner is None:
                        out.append((idx, (0.0, False)))
                    else:
                        out.append((idx, (1.0 if res.winner == b.turn else -1.0, True)))
                    continue
                info = eng.analyse(b, chess.engine.Limit(nodes=nodes), game=game_tok)
                out.append((idx, sf_info_to_q(info, b)))
            return out

        futs = [self._pool.submit(run_worker, eng, bkt)
                for eng, bkt in zip(self.engines, buckets) if bkt]
        results: list[tuple[float, bool]] = [(0.0, False)] * len(boards)
        for fut in futs:
            for item in fut.result():
                if isinstance(item[0], int):
                    results[item[0]] = item[1]
        return results

    def clear_hash(self) -> None:
        self._game = object()

    def close(self) -> None:
        self._pool.shutdown(wait=True)
        for eng in self.engines:
            eng.close()


@dataclass
class MCTSNode:
    history: board_history.BoardHistory
    prior: float = 1.0
    N: int = 0
    W: float = 0.0
    vloss: int = 0
    expanded: bool = False
    terminal: Optional[float] = None  # side-to-move value in [-1, 1] if terminal
    bt_q: float = 0.0
    sf_q: Optional[float] = None
    priors: dict[chess.Move, float] = field(default_factory=dict)
    children: dict[chess.Move, "MCTSNode"] = field(default_factory=dict)

    @property
    def q_stm(self) -> float:
        """Expected value from THIS node's side-to-move perspective."""
        return self.W / self.N if self.N > 0 else self.bt_q


def terminal_value_stm(h: board_history.BoardHistory) -> Optional[float]:
    b = h.active_board
    if b.is_checkmate():
        return -1.0
    if b.is_stalemate() or b.is_insufficient_material() or b.halfmove_clock >= 100:
        return 0.0
    # Threefold repetition check via BoardHistory's own exact repetition tracker
    if h.positions[-1].repetitions >= 2:
        return 0.0
    return None


class TVTSPlayer:
    """Batched PUCT-MCTS with optional parallel Stockfish 19 tactical leaf verification."""

    def __init__(
        self,
        runner: FastChessformer,
        sf_pool: Optional[StockfishProbePool] = None,
        *,
        batch_size: int = 16,
        c_puct: float = 1.75,
        fpu_reduction: float = 0.33,
        sf_probe_nodes: int = 1000,
        sf_probe_top_k: int = 4,
        sf_weight: float = 0.35,
        veto_delta: float = 0.30,
        veto_sf_weight: float = 0.85,
        root_guard_nodes: int = 0,
    ):
        self.runner = runner
        self.sf_pool = sf_pool
        self.batch_size = batch_size
        self.c_puct = c_puct
        self.fpu_reduction = fpu_reduction
        self.sf_probe_nodes = sf_probe_nodes
        self.sf_probe_top_k = sf_probe_top_k
        self.sf_weight = sf_weight
        self.veto_delta = veto_delta
        self.veto_sf_weight = veto_sf_weight
        self.root_guard_nodes = root_guard_nodes
        self.root: Optional[MCTSNode] = None

    def reset_game(self) -> None:
        self.root = None

    def _sync_root(self, board: chess.Board) -> MCTSNode:
        # Try tree reuse along 1 or 2 recent moves
        if self.root is not None:
            r_len = len(self.root.history.moves)
            b_len = len(board.move_stack)
            if b_len >= r_len and [m.uci() for m in board.move_stack[:r_len]] == [m.uci() for m in self.root.history.moves]:
                node = self.root
                ok = True
                for mv in board.move_stack[r_len:]:
                    if mv in node.children:
                        node = node.children[mv]
                    else:
                        ok = False
                        break
                if ok:
                    self.root = node
                    return node
        h = self.runner.history_from_board(board)
        self.root = MCTSNode(history=h)
        return self.root

    def _select_child(self, node: MCTSNode) -> tuple[chess.Move, MCTSNode]:
        total_n = node.N + node.vloss
        sqrt_n = math.sqrt(max(1, total_n))
        visited_p = sum(
            node.priors[mv] for mv, c in node.children.items() if c.N + c.vloss > 0
        )
        fpu = node.q_stm - self.fpu_reduction * math.sqrt(visited_p)

        best_score = -1e9
        best_mv = None
        cpuct = self.c_puct
        for mv, p in node.priors.items():
            child = node.children.get(mv)
            if child is None:
                eff_n = 0
                q_parent = fpu
            else:
                eff_n = child.N + child.vloss
                if eff_n == 0:
                    q_parent = fpu
                else:
                    q_parent = -(child.W + child.vloss) / eff_n
            u = cpuct * p * sqrt_n / (1 + eff_n)
            s = q_parent + u
            if s > best_score:
                best_score = s
                best_mv = mv
        assert best_mv is not None
        child = node.children.get(best_mv)
        if child is None:
            ch_hist = node.history.copy_with_move(best_mv)
            child = MCTSNode(
                history=ch_hist,
                prior=node.priors[best_mv],
                terminal=terminal_value_stm(ch_hist),
            )
            node.children[best_mv] = child
        return best_mv, child

    def _eval_and_expand(self, leaves: list[tuple[MCTSNode, list[MCTSNode]]]) -> int:
        # Deduplicate leaf objects in this batch (virtual loss usually prevents duplicates,
        # but terminal or narrow trees can revisit the same unexpanded leaf).
        unique_nodes: list[MCTSNode] = []
        seen_ids: set[int] = set()
        for leaf, _ in leaves:
            if leaf.terminal is None and not leaf.expanded and id(leaf) not in seen_ids:
                seen_ids.add(id(leaf))
                unique_nodes.append(leaf)

        if unique_nodes:
            hists = [n.history for n in unique_nodes]
            bt_preds = self.runner.eval_histories(hists, batch_size=len(hists))

            # Uncertainty-gated tactical verification: only probe the top-K leaves
            # with highest BT3 predicted uncertainty (st_err) across our parallel SF pool!
            sf_map: dict[int, tuple[float, bool]] = {}
            if self.sf_pool is not None and self.sf_probe_nodes > 0:
                k = len(unique_nodes) if self.sf_probe_top_k <= 0 else min(self.sf_probe_top_k, len(unique_nodes))
                ranked_idx = sorted(
                    range(len(unique_nodes)),
                    key=lambda i: bt_preds[i].get("st_err", 0.0),
                    reverse=True,
                )[:k]
                probe_boards = [unique_nodes[i].history.active_board for i in ranked_idx]
                sf_res = self.sf_pool.probe_batch(probe_boards, self.sf_probe_nodes)
                for idx_i, res_i in zip(ranked_idx, sf_res):
                    sf_map[idx_i] = res_i

            for idx, (node, pr) in enumerate(zip(unique_nodes, bt_preds)):
                q_bt = pr["q"]
                if idx in sf_map:
                    q_sf, is_mate = sf_map[idx]
                    node.sf_q = q_sf
                    if is_mate or abs(q_sf - q_bt) >= self.veto_delta:
                        val = self.veto_sf_weight * q_sf + (1.0 - self.veto_sf_weight) * q_bt
                    else:
                        val = (1.0 - self.sf_weight) * q_bt + self.sf_weight * q_sf
                else:
                    val = q_bt
                node.bt_q = val  # store fused initial evaluation
                pos = node.history.positions[-1]
                node.priors = {
                    mv: pr["policy"].get(mv.uci(), 1e-6)
                    for mv in pos.board.legal_moves
                }
                node.expanded = True

        # Backpropagate all paths in this wave
        for leaf, path in leaves:
            v = leaf.terminal if leaf.terminal is not None else leaf.bt_q
            # Walk back from leaf to root, flipping sign each ply
            cur_v = v
            for node in reversed(path):
                node.vloss -= 1
                node.N += 1
                node.W += cur_v
                cur_v = -cur_v
        return len(unique_nodes)

    def choose_move(
        self,
        board: chess.Board,
        *,
        time_limit_s: Optional[float] = None,
        max_evals: Optional[int] = None,
    ) -> tuple[chess.Move, dict]:
        legal = list(board.legal_moves)
        if len(legal) == 1:
            return legal[0], {"evals": 0, "visits": 0, "wall_s": 0.0}

        t0 = time.monotonic()
        root = self._sync_root(board)
        if not root.expanded and root.terminal is None:
            root.vloss += 1
            self._eval_and_expand([(root, [root])])

        evals = 1
        reserve_s = 0.015 if (self.root_guard_nodes > 0 and self.sf_pool is not None) else 0.005
        while True:
            if time_limit_s is not None and (time.monotonic() - t0) >= max(0.01, time_limit_s - reserve_s):
                break
            if max_evals is not None and evals >= max_evals:
                break

            batch: list[tuple[MCTSNode, list[MCTSNode]]] = []
            for _ in range(self.batch_size):
                node = root
                path = [root]
                root.vloss += 1
                while node.expanded and node.terminal is None and node.priors:
                    _, child = self._select_child(node)
                    child.vloss += 1
                    path.append(child)
                    node = child
                batch.append((node, path))
                # Stop collecting if root has tiny tree or single leaf repeating
                if node.terminal is not None:
                    continue
            evals += self._eval_and_expand(batch)
            if time_limit_s is None and max_evals is None:
                break

        # Pick best move by visits (tie-break by parent-view Q)
        ranked = sorted(
            root.children.items(),
            key=lambda kv: (kv[1].N, -kv[1].q_stm if kv[1].N > 0 else -1e9),
            reverse=True,
        )
        best_mv = ranked[0][0]
        # Optional root tactical safety guard on top-3 visited moves
        if self.root_guard_nodes > 0 and self.sf_pool is not None and len(ranked) >= 2:
            top_cands = [mv for mv, ch in ranked[:3] if ch.N >= max(2, ranked[0][1].N // 5)]
            if len(top_cands) >= 2:
                cand_boards = []
                for mv in top_cands:
                    b2 = board.copy(stack=False)
                    b2.push(mv)
                    cand_boards.append(b2)
                sf_res = self.sf_pool.probe_batch(cand_boards, self.root_guard_nodes)
                # Negate child Q to get root POV
                guard_q = [(-q, m) for q, m in sf_res]
                # Only override if best_mv drops >0.25 below another top candidate in tactical guard!
                best_guard_idx = max(range(len(top_cands)), key=lambda i: guard_q[i][0])
                if guard_q[best_guard_idx][0] - guard_q[0][0] >= 0.25:
                    best_mv = top_cands[best_guard_idx]

        dt = time.monotonic() - t0
        return best_mv, {
            "evals": evals,
            "visits": root.N,
            "wall_s": round(dt, 4),
            "root_q": round(root.q_stm, 4),
            "top3": [(mv.uci(), ch.N, round(-ch.q_stm, 3)) for mv, ch in ranked[:3]],
        }
