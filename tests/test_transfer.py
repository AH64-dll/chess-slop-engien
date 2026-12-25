from dataclasses import replace
from itertools import islice
import json
from pathlib import Path

import chess
import chess.engine
import numpy as np
import pytest

from carry import Line, prediction
from carry_match import BASE, open_engine, turn
from carry_replication import GAMES, MANIFEST, schedule, verify_game
from carry_risk import Observation, collect, crossfit, features, fit, quota


def test_shuffle():
    book=dict(samples=[1,2,5,9],cap=6)
    def take(i):
        return list(islice(schedule(book,i,'shuffle'),8))
    assert take(3)==take(3)
    assert sorted(take(3)[:4])==sorted(take(3)[4:])==[1,2,5,6]


def test_held_out():
    data=[Observation(i,j,(j,i),10,100,.1*(j%2),False) for i in range(3) for j in range(5)]
    risk=crossfit(data)
    changed=[replace(a,value=.2) if a.family==1 else a for a in data]
    np.testing.assert_array_equal(risk[5:10],crossfit(changed)[5:10])
    assert quota(data,risk,.5).reshape(3,5).sum(axis=1).tolist()==[2]*3


@pytest.mark.skipif(not GAMES.exists(),reason="requires transfer log")
def test_tampering():
    book=json.loads(MANIFEST.read_text())
    with GAMES.open() as f:
        g=json.loads(next(f))
    verify_game(book,g)
    next(m for m in g["moves"] if m[3])[3][-1]+=1
    with pytest.raises(AssertionError):
        verify_game(book,g)


@pytest.mark.skipif(not Path(".work/risk").is_file(),reason="build risk first")
def test_live_inputs():
    b=chess.Board()
    game=object()
    hint=None
    data=list(collect())
    x=np.array([a.x for a in data],float)
    y=np.array([a.value>=.05 for a in data],float)
    mean,sd,w=fit(x,y)
    threshold=np.quantile(w[0]+np.clip((x-mean)/sd,-5,5)@w[1:],.57)
    bank=0
    checked=hits=0
    with open_engine(".work/risk") as e:
        e.configure({"Carry":4,"CarryCredit":23000,"CarryTrace":True})
        for i in range(16):
            lines=[]
            with e.analysis(b,chess.engine.Limit(nodes=50000),game=game) as stream:
                for info in stream:
                    l=Line.from_info(info)
                    if l:
                        if lines and l.depth==lines[-1].depth:
                            lines.pop()
                        lines.append(l)
                    if info.get("string","").startswith("risk "):
                        raw=np.array(info["string"].split()[3:],float)
                        expected=features(b,lines,hint,b.peek().uci() if i else None)
                        np.testing.assert_allclose(raw,expected,rtol=1e-5)
                        logit,cut=map(float,info["string"].split()[1:3])
                        assert logit==pytest.approx(w[0]+np.clip((raw-mean)/sd,-5,5)@w[1:],abs=1e-5)
                        assert cut==pytest.approx(threshold+.5*(1-bank/23000),abs=1e-5)
                        checked+=1
                        hits+=int(raw[6])
                    if info.get("string","").startswith("carry "):
                        bank=int(info["string"].split()[-1])
                move=stream.wait().move
            hint=prediction(lines,move.uci())
            b.push(move)
            if b.is_game_over():
                break
            if hint:
                b.push_uci(hint[0][1])
            else:
                b.push(next(iter(b.legal_moves)))
    assert checked>=10 and hits>=5


@pytest.mark.skipif(not Path(".work/risk").is_file(),reason="build risk first")
def test_risk_disabled():
    with open_engine(BASE) as baseline, open_engine(".work/risk") as risk:
        game=object()
        b=chess.Board()
        for _ in range(16):
            reference=turn(baseline,b,game,23000)
            assert turn(risk,b,game,23000)==reference
            b.push(reference[0])
