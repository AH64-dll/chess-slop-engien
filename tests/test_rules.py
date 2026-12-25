"""Tests for :mod:`rules`: node keys, terminal results and draw claims.

The negative ("near join") cases matter most.  The comparison graph may only
merge two nodes when every rule difference that can still affect play is
absent - effective en passant, castling, repetition and fifty-move claim
rights, remaining depth and root perspective.  A false join can reverse a
result, so each of those is tested from both sides: a real join that must be
found, and a near join that must be rejected.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import chess
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import rules  # noqa: E402

WHITE = chess.WHITE
BLACK = chess.BLACK


def play(moves: str, board: chess.Board | None = None) -> chess.Board:
    """Push a whitespace separated SAN sequence (validates legality)."""
    board = chess.Board() if board is None else board
    for san in moves.split():
        board.push_san(san)
    return board


def node_key(board: chess.Board, depth: int = 0, root: chess.Color = WHITE) -> tuple:
    return rules.key(board, depth, root)


def snapshot(board: chess.Board) -> tuple:
    """Everything these functions must leave untouched."""
    return (
        board.fen(en_passant="fen"),
        board.turn,
        board.halfmove_clock,
        board.fullmove_number,
        board.castling_rights,
        board.ep_square,
        tuple(board.move_stack),
    )


# --------------------------------------------------------------------------
# Keys: real joins
# --------------------------------------------------------------------------


def test_key_is_a_stable_hashable_tuple() -> None:
    board = play("e4 e5 Nf3 Nc6 Bb5 a6")
    first = node_key(board, 2, BLACK)
    assert isinstance(first, tuple)
    assert first == node_key(board, 2, BLACK)
    assert hash(first) == hash(node_key(board, 2, BLACK))
    assert {first: "score"}[node_key(board.copy(), 2, BLACK)] == "score"


def test_architecture_join_example() -> None:
    """1.d4 a6 2.e4 and 1.e4 a6 2.d4 share a key at ply 3."""
    a = play("d4 a6 e4")
    b = play("e4 a6 d4")
    assert a.board_fen() == b.board_fen()
    assert a.turn == b.turn == BLACK
    assert a.halfmove_clock == b.halfmove_clock == 0
    # Both double pushes leave a raw en passant square, but no black pawn can
    # use either one, so neither is legally effective.
    assert a.ep_square == chess.E3
    assert b.ep_square == chess.D3
    assert not a.has_legal_en_passant()
    assert not b.has_legal_en_passant()
    for root in (WHITE, BLACK):
        assert node_key(a, 3, root) == node_key(b, 3, root)


def test_pawn_move_erases_reversible_history() -> None:
    a = play("Nf3 Nf6 Ng1 Ng8 d4")
    b = play("Nc3 Nc6 Nb1 Nb8 d4")
    assert a.board_fen() == b.board_fen()
    assert a.halfmove_clock == b.halfmove_clock == 0
    assert node_key(a, 0) == node_key(b, 0)


def test_capture_erases_reversible_history() -> None:
    a = play("d4 d5 Nf3 Nf6 Ng1 Ng8 e4 dxe4")
    b = play("d4 d5 Nc3 Nc6 Nb1 Nb8 e4 dxe4")
    assert a.fen() == b.fen()
    assert a.halfmove_clock == b.halfmove_clock == 0
    assert node_key(a, 0) == node_key(b, 0)


def test_fullmove_number_is_not_rule_state() -> None:
    a = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    b = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 42")
    assert a.fullmove_number != b.fullmove_number
    assert node_key(a, 5) == node_key(b, 5)


def test_ineffective_castling_rights_are_ignored() -> None:
    stale = chess.Board("4k3/8/8/8/8/8/8/4K3 w KQkq - 0 1")
    plain = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    assert stale.castling_rights  # the FEN asks for rights that do not exist
    assert stale.clean_castling_rights() == 0
    assert node_key(stale, 0) == node_key(plain, 0)


def test_illegal_en_passant_is_ignored() -> None:
    # exd6 would open the e-file and expose the white king to the e8 rook, so
    # the en passant right is not real and the position is the same as without.
    pinned = chess.Board("4r2k/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    plain = chess.Board("4r2k/8/8/3pP3/8/8/8/4K3 w - - 0 2")
    assert pinned.ep_square == chess.D6
    assert not pinned.has_legal_en_passant()
    assert node_key(pinned, 0) == node_key(plain, 0)


def test_raw_en_passant_square_never_reaches_the_key() -> None:
    board = play("d4 a6 e4")
    assert board.ep_square is not None
    fresh = chess.Board(board.fen())  # fen() writes "-" for an illegal ep
    assert fresh.ep_square is None
    assert node_key(board, 3) == node_key(fresh, 3)


# --------------------------------------------------------------------------
# Keys: near joins that must be rejected
# --------------------------------------------------------------------------


def test_board_image_is_not_enough() -> None:
    """Same pieces, same clock, same turn - but a different reversible history."""
    a = play("Nf3 Nf6 Ng1 Ng8")
    b = play("Nc3 Nc6 Nb1 Nb8")
    assert a.board_fen() == b.board_fen() == chess.Board().board_fen()
    assert a.turn == b.turn == WHITE
    assert a.halfmove_clock == b.halfmove_clock == 4
    assert node_key(a, 0) != node_key(b, 0)


def test_repetition_count_changes_the_key() -> None:
    twice = play("Nf3 Nf6 Ng1 Ng8")
    thrice = play("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8")
    assert twice.board_fen() == thrice.board_fen()
    assert twice.is_repetition(2) and not twice.is_repetition(3)
    assert thrice.is_repetition(3)
    assert node_key(twice, 0) != node_key(thrice, 0)


def test_halfmove_clock_changes_the_key() -> None:
    a = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    b = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 40 1")
    assert node_key(a, 0) != node_key(b, 0)


def test_castling_rights_change_the_key() -> None:
    full = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    short = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w Kq - 0 1")
    assert full.board_fen() == short.board_fen()
    assert node_key(full, 0) != node_key(short, 0)


def test_effective_en_passant_changes_the_key() -> None:
    legal = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    plain = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - - 0 2")
    assert legal.board_fen() == plain.board_fen()
    assert legal.has_legal_en_passant()
    assert not plain.has_legal_en_passant()
    assert node_key(legal, 0) != node_key(plain, 0)


def test_side_to_move_changes_the_key() -> None:
    white = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    black = chess.Board("4k3/8/8/8/8/8/8/4K3 b - - 0 1")
    assert white.board_fen() == black.board_fen()
    assert node_key(white, 0) != node_key(black, 0)


def test_depth_changes_the_key() -> None:
    board = play("e4 e5")
    assert node_key(board, 1) != node_key(board, 2)


def test_root_perspective_changes_the_key() -> None:
    board = play("e4 e5 Nf3")
    assert board.turn == BLACK
    assert node_key(board, 1, WHITE) != node_key(board, 1, BLACK)
    assert node_key(board, 0, WHITE) != node_key(board, 0, BLACK)


def test_promotion_changes_the_key() -> None:
    board = chess.Board("4k3/1P6/8/8/8/8/8/4K3 w - - 0 1")
    queen = board.copy()
    queen.push_uci("b7b8q")
    knight = board.copy()
    knight.push_uci("b7b8n")
    assert queen.board_fen() != knight.board_fen()
    assert queen.halfmove_clock == knight.halfmove_clock == 0
    assert node_key(queen, 0) != node_key(knight, 0)


def test_key_records_the_whole_reversible_window() -> None:
    board = play("Nf3 Nf6 Ng1 Ng8")
    key = node_key(board, 0)
    assert len(key[3]) == board.halfmove_clock + 1  # oldest first, current last
    # A pawn move collapses the window to the current position only.
    board.push_san("d4")
    assert len(node_key(board, 0)[3]) == 1


# --------------------------------------------------------------------------
# Keys: history edge cases inside the window
# --------------------------------------------------------------------------


def test_ineffective_en_passant_inside_the_window_is_ignored() -> None:
    # 1.d4 leaves a raw en passant square that no black pawn can use.  After a
    # quiet reply the window starts at that position, and it must compare
    # equal to the same position written without the en passant square.
    played = play("d4 Nf6")
    written = chess.Board("rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1")
    written.push_san("Nf6")
    assert played.fen() == written.fen()
    assert node_key(played, 0) == node_key(written, 0)


def test_legal_en_passant_inside_the_window_is_preserved() -> None:
    played = play("e4 Nf6 e5 d5 Nf3")
    written = chess.Board("rnbqkb1r/ppp1pppp/5n2/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 3")
    written.push_san("Nf3")
    assert played.fen() == written.fen()
    assert node_key(played, 0) == node_key(written, 0)


def test_stale_castling_rights_from_fen_inside_the_window() -> None:
    # A FEN may ask for rights that no rook can use.  The window starts at
    # that position, so the stored rights must be filtered before they reach
    # the history.
    stale = chess.Board("4k3/8/8/8/8/8/8/4K3 w KQkq - 0 1")
    plain = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    for board in (stale, plain):
        board.push_san("Kd1")
        board.push_san("Kd8")
    assert stale.fen() == plain.fen()
    assert stale.halfmove_clock == 2
    assert node_key(stale, 0) == node_key(plain, 0)


def test_history_matches_a_public_replay() -> None:
    """The stack shortcut must agree with replaying a copy, move by move."""
    rng = random.Random(424242)
    checked = 0
    for _ in range(4):
        board = chess.Board()
        for _ in range(120):
            if board.is_game_over():
                break
            board.push(rng.choice(list(board.legal_moves)))

            window = min(board.halfmove_clock, len(board.move_stack))
            scratch = board.copy(stack=window)
            expected = [rules._signature(scratch)]
            for _ in range(window):
                scratch.pop()
                expected.append(rules._signature(scratch))
            expected.reverse()
            assert rules._repetition_history(board) == tuple(expected)
            checked += 1
    assert checked > 300


# --------------------------------------------------------------------------
# Terminal results
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "winner"),
    [
        ("f3 e5 g4 Qh4#", BLACK),  # fool's mate
        ("e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#", WHITE),  # scholar's mate
    ],
)
def test_checkmate(line: str, winner: chess.Color) -> None:
    board = play(line)
    assert board.is_checkmate()
    assert rules.terminal(board, winner) == rules.WIN
    assert rules.terminal(board, not winner) == rules.LOSS


@pytest.mark.parametrize(
    ("fen", "winner"),
    [
        ("6rk/5Npp/8/8/8/8/8/6K1 b - - 0 1", WHITE),  # smothered mate
        ("R5k1/5ppp/8/8/8/8/8/6K1 b - - 0 1", WHITE),  # back rank mate
    ],
)
def test_checkmate_from_fen(fen: str, winner: chess.Color) -> None:
    board = chess.Board(fen)
    assert board.is_checkmate()
    assert rules.terminal(board, winner) == rules.WIN
    assert rules.terminal(board, not winner) == rules.LOSS


def test_stalemate_is_a_draw() -> None:
    board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert board.is_stalemate()
    assert rules.terminal(board, WHITE) == rules.DRAW
    assert rules.terminal(board, BLACK) == rules.DRAW


@pytest.mark.parametrize(
    "fen",
    [
        "8/8/8/4k3/8/8/8/4K3 w - - 0 1",  # K vs K
        "8/8/8/4k3/8/8/8/2B1K3 w - - 0 1",  # K+B vs K
        "8/8/8/4k3/8/8/8/1N2K3 w - - 0 1",  # K+N vs K
        "5b2/8/8/4k3/8/8/8/2B1K3 w - - 0 1",  # bishops on one colour
    ],
)
def test_dead_positions_are_draws(fen: str) -> None:
    board = chess.Board(fen)
    assert board.is_insufficient_material()
    assert rules.terminal(board, WHITE) == rules.DRAW
    assert rules.terminal(board, BLACK) == rules.DRAW


@pytest.mark.parametrize(
    "fen",
    [
        "8/8/8/4kb2/8/8/8/2B1K3 w - - 0 1",  # opposite coloured bishops
        "8/8/8/4k3/8/8/8/1N2K2n w - - 0 1",  # K+N vs K+N
    ],
)
def test_material_is_not_dead(fen: str) -> None:
    board = chess.Board(fen)
    assert not board.is_insufficient_material()
    assert rules.terminal(board, WHITE) is None


def test_seventyfive_moves_is_automatic() -> None:
    board = chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 150 100")
    assert rules.terminal(board, WHITE) == rules.DRAW
    assert rules.terminal(board, BLACK) == rules.DRAW


def test_seventyfive_moves_in_check_is_still_a_draw() -> None:
    board = chess.Board("7k/8/8/8/8/8/8/r5K1 w - - 150 100")
    assert board.is_check()
    assert not board.is_checkmate()
    assert rules.terminal(board, WHITE) == rules.DRAW


def test_fifty_moves_is_not_terminal() -> None:
    board = chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 100 100")
    assert board.is_fifty_moves()
    assert rules.terminal(board, WHITE) is None
    assert rules.claim(board) is True


def test_mate_takes_precedence_over_seventyfive_moves() -> None:
    board = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 150 100")
    assert board.is_checkmate()
    assert board.halfmove_clock >= 150
    assert rules.terminal(board, WHITE) == rules.WIN
    assert rules.terminal(board, BLACK) == rules.LOSS
    assert rules.claim(board) is False


def test_fivefold_repetition_is_automatic() -> None:
    board = chess.Board()
    for _ in range(3):
        for san in ("Nf3", "Nf6", "Ng1", "Ng8"):
            board.push_san(san)
    assert board.is_repetition(4)
    assert not board.is_repetition(5)
    assert rules.terminal(board, WHITE) is None
    assert rules.claim(board) is True  # threefold is claimable, not automatic

    for san in ("Nf3", "Nf6", "Ng1", "Ng8"):
        board.push_san(san)
    assert board.is_repetition(5)
    assert rules.terminal(board, WHITE) == rules.DRAW
    assert rules.terminal(board, BLACK) == rules.DRAW
    assert rules.claim(board) is False  # already over, nothing left to claim


def test_game_continues() -> None:
    assert rules.terminal(chess.Board(), WHITE) is None
    assert rules.terminal(play("e4 e5 Nf3 Nc6 Bb5 a6"), BLACK) is None


# --------------------------------------------------------------------------
# Claims
# --------------------------------------------------------------------------


def test_no_claim_in_the_opening() -> None:
    assert rules.claim(chess.Board()) is False
    assert rules.claim(play("e4 e5 Nf3 Nc6 Bb5 a6")) is False


def test_twofold_repetition_is_not_yet_claimable() -> None:
    board = play("Nf3 Nf6 Ng1 Ng8")
    assert board.is_repetition(2)
    assert rules.claim(board) is False


def test_threefold_claim_now() -> None:
    board = play("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8")
    assert board.is_repetition(3)
    assert rules.claim(board) is True
    assert rules.terminal(board, WHITE) is None


def test_threefold_claim_by_intended_move() -> None:
    board = play("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1")
    assert not board.is_repetition(3)  # current position has occurred twice
    assert rules.claim(board) is True  # 4...Ng8 makes the start position threefold
    board.push_san("Ng8")
    assert board.is_repetition(3)
    assert rules.claim(board) is True


def test_fifty_move_claim_now() -> None:
    board = chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 100 100")
    assert board.is_fifty_moves()
    assert rules.claim(board) is True


def test_fifty_move_claim_by_intended_move() -> None:
    board = chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 99 100")
    assert not board.is_fifty_moves()
    assert rules.claim(board) is True  # a quiet move completes fifty moves


def test_fifty_move_claim_needs_a_quiet_move() -> None:
    # The white king is boxed in and every legal move is a pawn move, so the
    # clock cannot stay at 100 plies.
    board = chess.Board("7k/7b/8/8/8/8/PP6/K7 w - - 99 60")
    assert all(board.piece_at(move.from_square).piece_type == chess.PAWN for move in board.legal_moves)
    assert not board.can_claim_fifty_moves()
    assert rules.claim(board) is False


def test_claim_too_early() -> None:
    board = chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 6 60")
    assert rules.claim(board) is False


def test_claim_implies_the_game_is_not_over() -> None:
    boards = [
        chess.Board(),
        play("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8"),
        play("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1"),
        chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 100 100"),
        chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 99 100"),
        chess.Board("8/8/8/4k3/8/8/8/4K3 w - - 100 100"),
        chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 150 100"),
        chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"),
    ]
    for board in boards:
        for root in (WHITE, BLACK):
            if rules.claim(board):
                assert rules.terminal(board, root) is None


# --------------------------------------------------------------------------
# Cross-check against python-chess over random playouts
# --------------------------------------------------------------------------


def test_matches_python_chess_rules_over_random_playouts() -> None:
    """terminal()/claim() must agree with python-chess on every reached node."""
    rng = random.Random(20261216)
    ended = 0
    for _ in range(3):
        board = chess.Board()
        for _ in range(400):
            if board.is_game_over():
                break
            board.push(rng.choice(list(board.legal_moves)))

            outcome = board.outcome()
            ended += outcome is not None
            for root in (WHITE, BLACK):
                result = rules.terminal(board, root)
                if outcome is None:
                    assert result is None
                elif outcome.winner is None:
                    assert result == rules.DRAW
                else:
                    assert result == (rules.WIN if outcome.winner == root else rules.LOSS)
                # claim() is exactly the optional part of can_claim_draw().
                assert rules.claim(board) == (board.can_claim_draw() and outcome is None)
    assert ended, "the playouts never finished; the cross-check proved nothing"


# --------------------------------------------------------------------------
# The functions leave the board alone
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "",
        "e4 e5 Nf3 Nc6 Bb5 a6",
        "Nf3 Nf6 Ng1 Ng8",
        "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8",
        "d4 a6 e4",
        "f3 e5 g4 Qh4#",
        "e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#",
    ],
)
def test_functions_do_not_mutate_the_board(line: str) -> None:
    board = play(line) if line else chess.Board()
    before = snapshot(board)
    rules.key(board, 2, BLACK)
    rules.terminal(board, WHITE)
    rules.terminal(board, BLACK)
    rules.claim(board)
    assert snapshot(board) == before
