from pathlib import Path

import chess
import chess.engine
import pytest

from experiment import BASE, CANDIDATE, open_engine

pytestmark = pytest.mark.skipif(not Path(CANDIDATE).exists(), reason="run ./build.sh first")


@pytest.mark.parametrize("scenario", ["mate", "restricted", "multi", "low", "workers", "underpromotion"])
def test_uci(scenario):
    b = chess.Board()
    kwargs = {}
    if scenario == "mate":
        b = chess.Board("7k/8/5KQ1/8/8/8/8/8 w - - 0 1")
    if scenario == "restricted":
        kwargs["root_moves"] = [chess.Move.from_uci("b1a3")]
    if scenario == "multi":
        kwargs["multipv"] = 4
    if scenario == "underpromotion":
        b = chess.Board("k7/2P5/8/8/8/8/8/K7 w - - 0 1")
    with open_engine(CANDIDATE) as e:
        e.configure({"RelationalTrace": True, "Threads": 2 if scenario == "workers" else 1})
        limit = chess.engine.Limit(nodes=500 if scenario == "low" else 50000)
        with e.analysis(b, limit, **kwargs) as stream:
            traces = [r["string"] for r in stream if r.get("string", "").startswith("relational rank")]
            move = stream.wait().move
            assert move in b.legal_moves
            if scenario in ("restricted", "multi", "low", "workers"):
                assert not traces
            if scenario == "restricted":
                assert move == kwargs["root_moves"][0]
            if scenario == "multi":
                assert len(stream.multipv) == 4
            if scenario == "mate":
                b.push(move)
                assert b.is_checkmate()


def test_native_off_and_on():
    b = chess.Board()
    limit = chess.engine.Limit(nodes=50000)
    with open_engine(BASE) as base, open_engine(CANDIDATE) as e:
        ref = base.analyse(b, limit)
        off = e.analyse(b, limit, options={"Relational": 0})
        assert all(ref[k] == off[k] for k in ("pv", "nodes", "score"))
        with e.analysis(b, limit, options={"RelationalTrace": True}, game=object()) as stream:
            assert sum(r.get("string", "").startswith("relational rank") for r in stream) == 1
            assert stream.wait().move in b.legal_moves
