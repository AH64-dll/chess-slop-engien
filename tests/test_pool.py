from pathlib import Path

import chess
import json
import chess.engine
import pytest

from experiment import BASE, open_engine
from pool_study import POOL, run

pytestmark = pytest.mark.skipif(not Path(POOL).exists(), reason="run ./build.sh pool")


def test_controls():
    b = chess.Board()
    with open_engine(POOL) as e, open_engine(BASE) as sf:
        assert run(sf,b,None) == run(e,b,0)
        normal = run(e,b,1)
        assert normal["trace"]["probes"] in (1,2)
        assert run(e,b,3)["trace"] == normal["trace"]
        assert run(e,b,2)["trace"] is not None
        assert run(e,b,1,49999)["trace"] is None


def test_interrupt_and_restart():
    # Seed 6000 finishes depth 9 around 6700 nodes. Interrupt verification
    # deterministically between that iteration and completion of depth 10.
    b = chess.Board()
    with open("evidence/pool.jsonl") as f:
        for move in json.loads(next(f))["history"]:
            b.push_uci(move)
    with open_engine(POOL) as e:
        e.configure({"PoolTrace":True})
        limit = chess.engine.Limit(depth=12,nodes=15000)
        with e.analysis(b,limit,game=object()) as stream:
            infos = list(stream)
            move = stream.wait().move
            assert any(i.get("string","").startswith("pool probes") for i in infos)
            last = [i for i in infos if i.get("pv") and i["depth"] >= 9]
            assert len(last) >= 2
            assert last[-1]["nodes"] >= 15000
            assert last[0]["depth"] == last[-1]["depth"] == 9
            assert last[0]["score"] == last[-1]["score"]
            assert last[0]["pv"] == last[-1]["pv"]
            assert move == last[0]["pv"][0] and move in b.legal_moves
        assert run(e,b,1)["trace"] is not None


@pytest.mark.parametrize("case",["mate","multipv","forced","restricted","workers","handicap"])
def test_bypass(case):
    b = chess.Board()
    kwargs = {}
    options = {"PoolTrace": True}
    if case == "mate":
        b = chess.Board("7k/8/5KQ1/8/8/8/8/8 w - - 0 1")
    elif case == "forced":
        b = chess.Board("7k/8/6K1/8/8/8/8/7R b - - 0 1")
        assert b.legal_moves.count()==1
    elif case == "multipv":
        kwargs["multipv"] = 3
    elif case == "restricted":
        kwargs["root_moves"] = [b.parse_uci(m) for m in ("d2d4","b1c3")]
    elif case == "workers":
        options["Threads"] = 2
    elif case == "handicap":
        options["Skill Level"] = 5
    with open_engine(POOL) as e:
        e.configure(options)
        with e.analysis(b,chess.engine.Limit(nodes=50000),**kwargs) as stream:
            assert not any(i.get("string","").startswith("pool probes") for i in stream)
            move = stream.wait().move
            assert move in b.legal_moves
            if case == "restricted":
                assert move in kwargs["root_moves"]
            if case == "mate":
                b.push(move)
                assert b.is_checkmate()
