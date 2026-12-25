import json
from pathlib import Path
import random

import chess
import pytest

from deferred import evaluate
from frontier import Frontier, Limit, replay, study


def test_replay_saved_chess_proof():
    doc = json.loads(Path("evidence/proof.json").read_text())
    assert doc["result"]["tracked"]
    assert replay(doc)
    i = doc["result"]["tracked"][0]
    doc["graph"][i]["lo"] += 1
    assert not replay(doc)


@pytest.mark.parametrize("fen,moves,depth", [
    (chess.STARTING_FEN, "d2d4 e2e4", 3),
    ("k7/2P5/8/8/8/8/8/K7 w - - 0 1", "c7c8q c7c8n", 3),
    ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6 e5e6", 3),
    ("7k/8/5KQ1/8/8/8/8/8 w - - 149 80", "g6g7 g6f7", 2),
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", "e1g1 e1c1", 2),
    ("6k1/8/8/8/8/8/P7/6K1 w - - 99 70", "a2a3 g1f1", 4),
])
def test_analysis(fen, moves, depth):
    b = chess.Board(fen)
    pair = list(map(chess.Move.from_uci, moves.split()))
    data, doc = study(b, pair, depth)
    assert replay(doc)
    if fen == chess.STARTING_FEN:
        assert data["joins"] > 0
    if b.halfmove_clock == 149:
        assert data["values"] == (30000, 0)
    _, lazy_doc = evaluate(b, pair, depth)
    assert replay(lazy_doc)
    assert b.fen() == fen


def test_limit_restores_board():
    b = chess.Board()
    with pytest.raises(Limit):
        Frontier(b.turn).actions(b, list(b.legal_moves)[:2], 4)
    assert not b.move_stack and b.fen() == chess.STARTING_FEN


def test_legal_trajectory():
    rng = random.Random(193)
    b = chess.Board()
    for _ in range(40):
        pair = rng.sample(list(b.legal_moves), 2)
        before = b.fen()
        _, doc = study(b, pair, 2, batch=1)
        assert replay(doc)
        assert b.fen() == before
        b.push(pair[0])
