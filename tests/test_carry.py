from pathlib import Path

import chess
import chess.engine
import pytest

from carry import Line, prediction, qualifies
from carry_audit import read, gain
from carry_trace import examples, prefix
from carry_match import CARRY, turn
from experiment import BASE, open_engine

native = pytest.mark.skipif(not Path(CARRY).exists(),reason="run ./build.sh carry")


def test_prediction_requires_played_prefix():
    lines = [Line(8,2000,12,("e2e4","e7e5","g1f3")),
             Line(9,3000,10,("e2e4","c7c5","g1f3")),
             Line(10,5000,9,("e2e4","c7c5","g1f3"))]
    assert prediction(lines,"d2d4") is None
    hint = prediction(lines,"e2e4")
    assert hint[1]==2
    current = [Line(i,i*1000,25,("g1f3",)) for i in range(1,4)]
    assert qualifies(current,hint,"c7c5",2500)
    assert not qualifies(current,hint,"e7e5",2500)
    assert not qualifies(current[:-1],hint,"c7c5",2500)
    assert not qualifies(current+[Line(4,4000,55,("g1f3",))],hint,"c7c5",2500)


def test_replay_audit():
    rows,labels=read()
    seen,changed,eligible=0,0,0
    for i,ply,m,n,lines,prev,hint in examples(rows):
        seen+=1
        assert rows[i]["history"][ply] == m
        part=lines[:prefix(lines,2500)]
        early=part[-1].pv[0]
        score=gain(labels[i]["values"].get(str(ply)),early,m)
        assert -1<=score<=1
        if qualifies(part,hint,prev,2500):
            eligible+=1
            changed+=early!=m
    assert (seen,eligible,changed)==(1958,789,62)


@native
def test_disabled_reproduces_baseline():
    with open_engine(BASE) as sf, open_engine(CARRY) as candidate:
        b=chess.Board()
        token=object()
        for _ in range(12):
            expected=turn(sf,b,token,25000)
            result=turn(candidate,b,token,25000)
            assert expected==result
            b.push(result[0])


@native
def test_bank_reset_and_overshoot():
    with open_engine(CARRY) as e:
        e.configure({"Carry":2,"CarryCredit":23000,"CarryTrace":True})
        game=object()
        b=chess.Board()
        m,n,t=turn(e,b,game,50000)
        assert t[0]==0 and t[2]==23000 and t[3]==23000-n
        b.push(m)
        b.push(next(iter(b.legal_moves)))
        _,n,second=turn(e,b,game,50000)
        assert second[2]==23000+t[3]
        assert second[3]==min(46000,second[2]-n)
        _,_,repeat=turn(e,b,game,50000)
        assert repeat[0]==0 and repeat[2]==23000
        _,_,reset=turn(e,b,object(),50000)
        assert reset[0]==0 and reset[2]==23000


@native
@pytest.mark.parametrize("case",["timed","depth","workers","multipv","restricted","small"])
def test_ineligible(case):
    b=chess.Board()
    with open_engine(CARRY) as e:
        e.configure({"Carry":2,"CarryTrace":True,"Threads":2 if case=="workers" else 1})
        limit={"timed":chess.engine.Limit(time=.05),"depth":chess.engine.Limit(depth=10),
               "small":chess.engine.Limit(nodes=3000)}.get(case,chess.engine.Limit(nodes=20000))
        kwargs={}
        if case=="multipv":
            kwargs["multipv"]=2
        if case=="restricted":
            kwargs["root_moves"]=[b.parse_uci("g1f3")]
        with e.analysis(b,limit,**kwargs) as s:
            assert not any(i.get("string","").startswith("carry ") for i in s)
            assert s.wait().move in b.legal_moves
