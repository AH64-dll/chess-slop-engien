"""Small deterministic, paired node-budget smoke match. No evaluation adjudication."""
from concurrent.futures import ProcessPoolExecutor
import time
import sys
from functools import partial

import chess
import chess.engine
import chess.pgn

from experiment import BASE, CANDIDATE, open_engine

OPENINGS = [
    "", "e4 e5 Nf3 Nc6 Bb5 a6", "d4 d5 c4 e6", "e4 c5 Nf3 d6 d4 cxd4",
    "c4 e5 Nc3 Nf6", "e4 e6 d4 d5 Nc3 Bb4", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6",
    "e4 c6 d4 d5 e5 Bf5", "e4 e5 f4 exf4", "d4 Nf6 c4 e5 dxe5 Ng4",
    "e4 d5 exd5 Qxd5", "e4 e5 Nf3 Nc6 Bc4 Bc5 b4 Bxb4",
    "d4 d5 c4 dxc4", "e4 c5 c3 d5", "d4 f5 g3 Nf6", "Nf3 d5 g3 c5",
]


def pair(index, timed=False, pool_mode=None, opening=None, pool_path=".work/pool"):
    limit = chess.engine.Limit(time=0.25) if timed else chess.engine.Limit(nodes=50000)
    games = []
    path = CANDIDATE if pool_mode is None else pool_path
    with open_engine(BASE) as sf, open_engine(path) as pilot:
        if pool_mode is not None:
            pilot.configure({"ReplyPool": pool_mode})
        for color in (chess.WHITE, chess.BLACK):
            b = chess.Board()
            for san in (OPENINGS[index] if opening is None else opening).split():
                b.push_san(san)
            names = {color: "Relational" if pool_mode is None else f"Pool{pool_mode}", not color: "sf19"}
            nodes, elapsed = [0, 0], [0., 0.]
            while not b.is_game_over(claim_draw=True):
                engine = pilot if b.turn == color else sf
                start = time.perf_counter()
                result = engine.play(b, limit, game=b,
                                     info=chess.engine.INFO_ALL)
                elapsed[b.turn] += time.perf_counter() - start
                nodes[b.turn] += result.info["nodes"]
                assert result.move in b.legal_moves
                b.push(result.move)
            g = chess.pgn.Game.from_board(b)
            g.headers.update(Event="250ms pilot" if timed else "50k pilot", Round=str(index+1),
                             White=names[True], Black=names[False],
                             Result=b.result(claim_draw=True),
                             Termination=b.outcome(claim_draw=True).termination.name,
                             WhiteNodes=str(nodes[1]), BlackNodes=str(nodes[0]),
                             WhiteSeconds=f"{elapsed[1]:.3f}", BlackSeconds=f"{elapsed[0]:.3f}")
            games.append(str(g))
    return games


if __name__ == "__main__":
    timed = "--timed" in sys.argv
    indices = [0, 1, 2, 3, 8, 9, 11, 15] if timed else range(len(OPENINGS))
    with ProcessPoolExecutor(4) as pool:
        for games in pool.map(partial(pair, timed=timed), indices):
            for game in games:
                print(game, end="\n\n", flush=True)
