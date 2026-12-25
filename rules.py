"""Rule state for the comparison graph: node key, terminal result, draw claim.

Standard chess only (no Chess960, no variants).  This module is the single
place where "the same position" and "the game is over" are decided, so the
graph builder and the comparator cannot drift apart.

Score convention, always from the root player's point of view:

* ``WIN``  = +30000 - the root player has checkmated the opponent.
* ``LOSS`` = -30000 - the root player is checkmated.
* ``DRAW`` = 0      - an automatic draw: dead position, seventy-five-move
  rule or fivefold repetition.

A draw that must be *claimed* (fifty-move rule, threefold repetition) is not
terminal.  It is an optional action for the player to move and is reported by
:func:`claim`, so the comparator can keep both the claim and the continuation.

Checkmate takes precedence over every automatic draw (FIDE 9.6.2): a quiet
mating move can arrive with the halfmove clock at 150 or the position on its
fifth occurrence, and the result is still a win.

None of these functions change the board.  python-chess temporarily pops and
replays the move stack inside its repetition helpers, but restores it in a
``finally`` block.
"""

from __future__ import annotations

import chess

WIN = 30000
LOSS = -30000
DRAW = 0

__all__ = ["DRAW", "LOSS", "WIN", "claim", "key", "terminal"]


def _signature(board: chess.Board) -> tuple:
    """Repetition identity of the position, ignoring clocks.

    Pieces, side to move, *effective* castling rights and *legally effective*
    en passant.  A double pawn push that no enemy pawn can exploit, or one
    whose only capture is illegal because it would expose the king, does not
    make the position different (FIDE 9.2.2).  Stale castling rights for a
    rook or king that is not on its home square are dropped for the same
    reason.
    """
    ep_square = board.ep_square
    if ep_square is not None and not board.has_legal_en_passant():
        ep_square = None
    return (
        board.pawns,
        board.knights,
        board.bishops,
        board.rooks,
        board.queens,
        board.kings,
        board.occupied_co[chess.WHITE],
        board.occupied_co[chess.BLACK],
        board.turn,
        board.clean_castling_rights(),
        ep_square,
    )


def _state_signature(state) -> tuple:
    """Signature of a position remembered on the move stack.

    Same layout as :func:`_signature`.  ``push()`` already normalises the
    castling rights it stores there, but a stored en passant square is raw, so
    the caller still has to check positions that carry one.
    """
    return (
        state.pawns,
        state.knights,
        state.bishops,
        state.rooks,
        state.queens,
        state.kings,
        state.occupied_w,
        state.occupied_b,
        state.turn,
        state.castling_rights,
        state.ep_square,
    )


def _repetition_history(board: chess.Board) -> tuple:
    """Positions since the last pawn move or capture, oldest first.

    The last element is the current position.  Pawn moves and captures are
    irreversible, so no earlier position can ever occur again and the window
    is exactly the history that still matters for threefold and fifty-move
    claims.

    Positions from before the board was created (a FEN with a non-zero
    halfmove clock) are unknown and therefore not represented; the halfmove
    clock itself is part of the key, so that case stays consistent.

    The window is read straight off the states python-chess keeps beside the
    move stack, because ``Board.copy()`` copies every move and dominates the
    cost.  Only two stored positions can differ from :func:`_signature` of a
    board standing there: the position the board was created from, whose
    castling rights were never filtered, and a position with a raw en passant
    square, which counts only when the capture is legal there.  Both are rare,
    so just those are restored into a scratch board.
    """
    window = board.halfmove_clock
    stack = board._stack
    if len(stack) != len(board.move_stack):
        raise RuntimeError("unexpected python-chess move stack layout")
    if window > len(stack):
        window = len(stack)
    if not window:
        # Fast path: the last move was irreversible, or nothing was played.
        return (_signature(board),)

    states = stack[len(stack) - window :]
    history = [_state_signature(state) for state in states]
    for index, state in enumerate(states):
        if state.ep_square is not None or (window == len(stack) and index == 0):
            scratch = board.copy(stack=False)
            state.restore(scratch)
            history[index] = _signature(scratch)

    history.append(_signature(board))
    return tuple(history)


def key(board: chess.Board, depth: int, root_color: chess.Color) -> tuple:
    """Hashable identity of a search node.

    Two nodes share a key exactly when every rule-relevant difference is
    absent:

    * identical pieces and side to move, so the board image alone is never
      enough;
    * identical effective castling rights;
    * identical legally effective en passant square;
    * identical halfmove clock;
    * identical repetition history since the last pawn move or capture, so
      threefold and fifty-move claim rights cannot be confused;
    * identical remaining depth;
    * identical root perspective, i.e. whether the root player is to move.
      With the side to move in the signature this also fixes the root colour.

    The history is the exact recorded window, not just a count of the current
    position.  That is deliberately finer than claim equivalence: two windows
    with the same position counts in a different order stay distinct, so a
    shared key never hides a difference in draw rights.  The fullmove number
    is not rule state and is ignored.
    """
    return (
        board.turn == root_color,
        depth,
        board.halfmove_clock,
        _repetition_history(board),
    )


def terminal(board: chess.Board, root_color: chess.Color) -> int | None:
    """Automatic game end from the root player's perspective, else ``None``.

    Returns ``WIN``/``LOSS`` for checkmate and ``DRAW`` for an automatic draw.
    Checkmate is tested first and therefore outranks every automatic draw.
    Claimable draws are *not* terminal; see :func:`claim`.
    """
    # Mate and stalemate.  One legal move scan, which stops at the first move.
    if not any(board.generate_legal_moves()):
        if board.is_check():
            return LOSS if board.turn == root_color else WIN
        return DRAW

    # Automatic draws, now that mate cannot be the answer.
    if board.halfmove_clock >= 150:  # seventy-five-move rule
        return DRAW
    if board.is_insufficient_material():  # dead position
        return DRAW
    if board.is_fivefold_repetition():
        return DRAW

    return None


def claim(board: chess.Board) -> bool:
    """True when the player to move has an optional draw claim available.

    Covers a claim that already exists (threefold repetition or fifty moves
    reached) and an intended claim (FIDE 9.3: a legal move that would reach
    one).  Automatic draws are not claims - once the game is already over the
    result is not the player's option - so ``claim()`` implies
    ``terminal()`` is ``None``.
    """
    # Cheapest rejection first: a current or intended threefold repetition
    # needs at least seven reversible plies, the fifty-move rule needs 99.
    if board.halfmove_clock < 7:
        return False

    if board.halfmove_clock >= 150:
        return False
    if board.is_insufficient_material():
        return False
    if board.is_fivefold_repetition():
        return False

    return board.can_claim_draw()
