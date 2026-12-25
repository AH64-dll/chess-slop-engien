from copy import deepcopy
from pathlib import Path
import json

import chess
import chess.engine
import pytest

from memo import BASE, MEMO, DATA, open_engine, measure, verify

native=pytest.mark.skipif(not Path(MEMO).is_file(),reason="build memo first")


@native
@pytest.mark.parametrize("fen",[
    chess.STARTING_FEN,
    "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",
    "4k3/8/8/3pP3/8/8/4K3/8 w - d6 0 40",
    "8/1P6/4k3/8/4K3/8/6p1/8 b - - 0 56",
    "5k2/8/8/8/8/2B5/3N4/3K4 w - - 94 79",
    "4k3/4R3/8/1r6/8/8/8/4K3 b - - 0 21",
])
def test_exact(fen):
    b=chess.Board(fen)
    assert b.is_valid()
    with open_engine(BASE) as stock,open_engine(MEMO) as e:
        results={"stock":measure(stock,b,30000)}
        for mode,key in enumerate(("off","cache","count")):
            e.configure({"EvalMemo":mode})
            results[key]=measure(e,b,30000)
        verify(dict(results=results))


@native
@pytest.mark.parametrize("threads,nodes",[(1,None),(2,5000)])
def test_bypass(threads,nodes):
    with open_engine(MEMO) as e:
        e.configure({"EvalMemo":2,"Threads":threads})
        with e.analysis(chess.Board(),chess.engine.Limit(nodes=nodes,depth=6)) as stream:
            assert not any(i.get("string","").startswith("memo ") for i in stream)


@pytest.mark.skipif(not DATA.exists(),reason="requires memo log")
def test_tamper():
    with DATA.open() as f:
        row=json.loads(next(f))
    verify(row)
    altered=deepcopy(row)
    altered["results"]["cache"]["search"][0]+=1
    with pytest.raises(AssertionError):
        verify(altered)
    row["results"]["count"]["trace"][2]+=10**8
    with pytest.raises(AssertionError):
        verify(row)
