"""Unit tests for tvts.py.

The transformer runner and Stockfish probe pool are replaced with deterministic,
duck-typed fakes, while the real ``BoardHistory`` / ``FastChessformer.history_from_board``
plumbing is exercised. The tests load no model weights and never spawn a Stockfish
process, so the whole file runs in well under two seconds.
"""
from __future__ import annotations

import chess
import pytest

from chessnets.utils import board_history
from transformer_probe import FastChessformer
from tvts import MCTSNode, TVTSPlayer, terminal_value_stm


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class MockRunner:
    """Duck-typed FastChessformer with deterministic, scripted evaluations."""

    history_from_board = staticmethod(FastChessformer.history_from_board)

    def __init__(self, *, q: float = 0.0, q_fn=None, policy_fn=None):
        self.q = q
        self.q_fn = q_fn
        self.policy_fn = policy_fn
        self.eval_calls = 0
        self.evaluated_fens: list[str] = []

    def eval_histories(
        self, histories: list[board_history.BoardHistory], batch_size: int = 32
    ) -> list[dict]:
        results = []
        for h in histories:
            board = h.active_board
            self.eval_calls += 1
            self.evaluated_fens.append(board.fen())
            legal = list(board.legal_moves)
            if self.policy_fn is not None:
                policy = self.policy_fn(board, legal)
            elif legal:
                policy = {m.uci(): 1.0 / len(legal) for m in legal}
            else:
                policy = {}
            q = self.q_fn(board) if self.q_fn is not None else self.q
            results.append(
                {
                    "q": q,
                    "wdl": [0.0, 1.0, 0.0],
                    "policy": policy,
                    "best": max(policy, key=policy.get) if policy else None,
                    "mlh": None,
                }
            )
        return results


class MockSFPool:
    """Duck-typed StockfishProbePool returning scripted (q, is_mate) per board."""

    def __init__(self, fn):
        self.fn = fn
        self.probes: list[tuple[list[chess.Board], int]] = []

    def probe_batch(
        self, boards: list[chess.Board], nodes: int
    ) -> list[tuple[float, bool]]:
        self.probes.append(([b.copy() for b in boards], nodes))
        return [self.fn(b) for b in boards]


def _history(fen: str, moves: list[str] | tuple[str, ...] = ()) -> board_history.BoardHistory:
    h = board_history.BoardHistory(active_board=chess.Board(fen))
    for uci in moves:
        h.append(chess.Move.from_uci(uci))
    return h


def _all_nodes(root: MCTSNode) -> list[MCTSNode]:
    seen: set[int] = set()
    stack = [root]
    nodes = []
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        nodes.append(node)
        stack.extend(node.children.values())
    return nodes


def _raise_if_probed(board: chess.Board):
    raise AssertionError("Stockfish pool must not be probed")


# ---------------------------------------------------------------------------
# 1. terminal_value_stm
# ---------------------------------------------------------------------------


def test_terminal_value_checkmate_is_minus_one_for_stm():
    # Fool's mate: White is checkmated.
    h = _history("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    assert h.active_board.is_checkmate()
    assert terminal_value_stm(h) == -1.0


def test_terminal_value_stalemate_is_zero():
    h = _history("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert h.active_board.is_stalemate()
    assert not h.active_board.is_insufficient_material()
    assert terminal_value_stm(h) == 0.0


def test_terminal_value_insufficient_material_is_zero():
    h = _history("8/8/8/8/8/8/8/K6k w - - 0 1")
    assert h.active_board.is_insufficient_material()
    assert not h.active_board.is_stalemate()
    assert terminal_value_stm(h) == 0.0


def test_terminal_value_threefold_repetition_is_draw():
    # Rook on a1 keeps the position out of insufficient-material territory; the
    # knight and black king shuffle to return to the start position three times.
    fen = "4k3/8/8/8/8/8/8/RN2K3 w - - 0 1"
    h = _history(
        fen,
        ["b1c3", "e8d8", "c3b1", "d8e8", "b1c3", "e8d8", "c3b1", "d8e8"],
    )
    b = h.active_board
    assert not b.is_checkmate()
    assert not b.is_stalemate()
    assert not b.is_insufficient_material()
    assert b.halfmove_clock < 100
    assert h.positions[-1].repetitions >= 2
    assert terminal_value_stm(h) == 0.0


def test_terminal_value_normal_position_is_none():
    assert terminal_value_stm(_history(chess.STARTING_FEN)) is None

    b = chess.Board()
    for uci in ("e2e4", "e7e5", "g1f3"):
        b.push_uci(uci)
    h = FastChessformer.history_from_board(b)
    assert terminal_value_stm(h) is None


# ---------------------------------------------------------------------------
# 2. Mate-in-1 discovery through MCTS backup / terminal detection
# ---------------------------------------------------------------------------

MATE_IN_1_FEN = "6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1"
MATE_IN_1_MOVE = chess.Move.from_uci("e1e8")  # Re8#
MATE_IN_1_PRIOR = 0.02  # 2x smaller than uniform over the 20 legal moves


def test_choose_move_finds_mate_in_1_despite_low_transformer_prior():
    def policy_fn(board: chess.Board, legal: list[chess.Move]) -> dict[str, float]:
        if MATE_IN_1_MOVE in legal:
            rest = (1.0 - MATE_IN_1_PRIOR) / (len(legal) - 1)
            return {
                m.uci(): (MATE_IN_1_PRIOR if m == MATE_IN_1_MOVE else rest)
                for m in legal
            }
        return {m.uci(): 1.0 / len(legal) for m in legal}

    # The mock values every non-terminal continuation optimistically for the
    # side to move, which makes the non-mating children unattractive for White.
    runner = MockRunner(q=0.8, policy_fn=policy_fn)
    player = TVTSPlayer(runner, sf_pool=None, batch_size=8)

    board = chess.Board(MATE_IN_1_FEN)
    move, info = player.choose_move(board, max_evals=200)

    assert move == MATE_IN_1_MOVE
    assert info["top3"][0][0] == MATE_IN_1_MOVE.uci()
    assert info["root_q"] > 0.8

    mate_child = player.root.children[MATE_IN_1_MOVE]
    assert mate_child.terminal == -1.0
    assert mate_child.q_stm == -1.0  # child side to move is checkmated
    assert mate_child.N > 0
    assert player.root.priors[MATE_IN_1_MOVE] == pytest.approx(MATE_IN_1_PRIOR)

    # Terminal detection: the checkmated position never goes to the transformer.
    mated = board.copy()
    mated.push(MATE_IN_1_MOVE)
    assert mated.is_checkmate()
    assert mated.fen() not in runner.evaluated_fens


# ---------------------------------------------------------------------------
# 3. Tactical veto fusion
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("q_bt", "q_sf", "is_mate", "expect_veto"),
    [
        pytest.param(0.1, 0.90, False, True, id="large-discrepancy"),
        pytest.param(0.0, 0.35, False, True, id="exact-veto-delta-boundary"),
        pytest.param(0.1, 0.20, True, True, id="is-mate-small-discrepancy"),
        pytest.param(0.1, 0.30, False, False, id="normal-blend-control"),
    ],
)
def test_eval_fusion_veto_weight(q_bt, q_sf, is_mate, expect_veto):
    sf_weight = 0.35
    veto_sf_weight = 0.85
    veto_delta = 0.35
    sf_probe_nodes = 128

    board = chess.Board()
    target = chess.Move.from_uci("e2e4")
    after_target = board.copy()
    after_target.push(target)
    after_fen = after_target.fen()

    def sf_fn(b: chess.Board) -> tuple[float, bool]:
        if b.fen() == after_fen:
            return q_sf, is_mate
        return q_bt, False

    def policy_fn(b: chess.Board, legal: list[chess.Move]) -> dict[str, float]:
        # Heavily favour one child so the single-iteration search expands it.
        return {m.uci(): (100.0 if m == target else 1.0) for m in legal}

    runner = MockRunner(q=q_bt, policy_fn=policy_fn)
    pool = MockSFPool(sf_fn)
    player = TVTSPlayer(
        runner,
        pool,
        batch_size=1,
        sf_probe_nodes=sf_probe_nodes,
        sf_weight=sf_weight,
        veto_delta=veto_delta,
        veto_sf_weight=veto_sf_weight,
    )

    move, _ = player.choose_move(board, max_evals=2)
    assert move == target

    child = player.root.children[target]
    assert child.sf_q == pytest.approx(q_sf)
    assert child.terminal is None

    veto_value = veto_sf_weight * q_sf + (1.0 - veto_sf_weight) * q_bt
    blend_value = sf_weight * q_sf + (1.0 - sf_weight) * q_bt
    expected = veto_value if expect_veto else blend_value
    other = blend_value if expect_veto else veto_value

    # bt_q holds the fused leaf evaluation; W is the value backed up to the node.
    assert child.bt_q == pytest.approx(expected)
    assert child.W == pytest.approx(expected)
    assert child.bt_q != pytest.approx(other)
    assert child.W != pytest.approx(other)

    assert pool.probes, "probe_batch should have been called"
    assert all(nodes == sf_probe_nodes for _, nodes in pool.probes)
    probed_fens = {b.fen() for boards, _ in pool.probes for b in boards}
    assert after_fen in probed_fens


# ---------------------------------------------------------------------------
# 4. Tree reuse via _sync_root
# ---------------------------------------------------------------------------


def test_choose_move_reuses_subtree_across_two_plies_and_resets_on_new_position():
    player = TVTSPlayer(MockRunner(q=0.2), sf_pool=None, batch_size=8)
    board = chess.Board()

    mv1, _ = player.choose_move(board, max_evals=32)
    root1 = player.root
    assert mv1 in root1.children
    node1 = root1.children[mv1]

    # Ply 1: reuse the existing child node as the new root.
    board.push(mv1)
    node1_visits_before = node1.N
    mv2, _ = player.choose_move(board, max_evals=32)
    assert player.root is node1
    assert node1.N > node1_visits_before  # search continued on the reused tree
    assert node1.history.moves == list(board.move_stack)
    assert mv2 in node1.children
    node2 = node1.children[mv2]

    # Ply 2: reuse the already-built 2-ply subtree.
    board.push(mv2)
    player.choose_move(board, max_evals=32)
    assert player.root is node2
    assert node2.history.moves == list(board.move_stack)
    assert len(board.move_stack) == 2

    # A different position (same move-stack length, different prefix) resets the tree.
    other = chess.Board()
    other.push_uci("d2d4")
    other.push_uci("g8f6")
    mv_other, info_other = player.choose_move(other, max_evals=16)
    assert player.root is not node2
    assert player.root is not root1
    assert player.root is not node1
    assert player.root.history.moves == list(other.move_stack)
    assert player.root.history.active_board.fen() == other.fen()
    assert mv_other in other.legal_moves
    assert info_other["visits"] > 0


# ---------------------------------------------------------------------------
# 5. Virtual loss cleanup
# ---------------------------------------------------------------------------


def test_virtual_loss_is_cleared_on_every_node_after_choose_move():
    player = TVTSPlayer(MockRunner(q=0.4), sf_pool=None, batch_size=8)
    board = chess.Board()

    move, _ = player.choose_move(board, max_evals=96)
    nodes = _all_nodes(player.root)
    # The tree must be deeper than a single root->child layer for this to be meaningful.
    assert any(n.history.moves and n.children for n in nodes)
    assert [n.vloss for n in nodes if n.vloss != 0] == []
    assert player.root.vloss == 0

    # A follow-up call (which walks the reused tree) must also leave it clean.
    board.push(move)
    player.choose_move(board, max_evals=64)
    assert [n.vloss for n in _all_nodes(player.root) if n.vloss != 0] == []
    assert player.root.vloss == 0


# ---------------------------------------------------------------------------
# 6. Forced-only-move position
# ---------------------------------------------------------------------------


def test_forced_only_move_returns_the_only_legal_move_with_zero_evals():
    board = chess.Board("7k/8/6K1/8/8/8/8/7R b - - 0 1")
    legal = list(board.legal_moves)
    assert len(legal) == 1

    runner = MockRunner()
    pool = MockSFPool(_raise_if_probed)
    player = TVTSPlayer(runner, pool, batch_size=8)

    move, info = player.choose_move(board, max_evals=100)

    assert move == legal[0]
    assert move in board.legal_moves
    assert info["evals"] == 0
    assert info["visits"] == 0
    assert runner.eval_calls == 0
    assert pool.probes == []
    assert player.root is None
