"""Online search budget controller. Uses only completed UCI reports."""
from dataclasses import dataclass

import chess
import chess.engine


@dataclass(frozen=True)
class Line:
    depth: int
    nodes: int
    cp: int
    pv: tuple

    @classmethod
    def from_info(cls, info):
        if (not info.get("pv") or "score" not in info or "nodes" not in info
                or info.get("upperbound") or info.get("lowerbound")):
            return None
        return cls(info["depth"], info["nodes"], info["score"].relative.score(mate_score=30000),
                   tuple(m.uci() for m in info["pv"][:5]))


def prediction(lines, actual):
    """Length of final consecutive agreement on three plies."""
    if not lines or len(lines[-1].pv)<3 or lines[-1].pv[0]!=actual:
        return None
    pv = lines[-1].pv[:3]
    count = 0
    for line in reversed(lines):
        if line.pv[:3]!=pv:
            break
        count += 1
    return pv, count, lines[-1].cp


def prefix(lines, minimum):
    return next((i+1 for i,l in enumerate(lines) if l.nodes>=minimum),len(lines))


def qualifies(lines, hint, previous, minimum, streak=3, agreement=2, margin=40):
    """At a fixed prefix, require continuation, current agreement and stable score."""
    if not hint or hint[0][1] != previous or hint[1] < agreement:
        return False
    if len(lines)<streak or lines[-1].nodes<minimum:
        return False
    return all(l.pv[0]==hint[0][2] and abs(l.cp-hint[2])<=margin for l in lines[-streak:])


def search(e, b, game, budget, stop=None):
    lines = []
    stopped = False
    with e.analysis(b, chess.engine.Limit(nodes=budget), game=game) as stream:
        for info in stream:
            l = Line.from_info(info)
            if l is None:
                continue
            if lines and l.depth==lines[-1].depth:
                lines[-1] = l
            else:
                lines.append(l)
            if stop and not stopped and stop(lines):
                stream.stop()
                stopped = True
        move = stream.wait().move
        if move not in b.legal_moves:
            raise ValueError("illegal engine move")
        return move, lines, stream.info["nodes"], stopped
