"""Trains the move-ordering head of Stock Orca. See policy.sh for the whole pipeline.

usage: policy.py train TRAIN_FILES VAL_FILE out.bin [--epochs 6] [--hidden 64]

A record (written by collect.patch) is one position from inside a search: the 1,024
features that the evaluation network computes for it, and every quiet move with its
history score. The label is the best move of a separate, deeper search. The head learns
what the histories do not know: its score is added to theirs before the softmax.
"""
import argparse, glob, time
import numpy as np

MOVES = 56
REC = np.dtype([("x", "u1", 1024), ("bucket", "u1"), ("n", "u1"), ("best", "u1"), ("depth", "u1"),
                ("to", "<i2", MOVES), ("hist", "<i2", MOVES), ("from", "u1", MOVES)])
assert REC.itemsize == 1308


def load(pattern):
    return np.concatenate([np.fromfile(f, REC) for f in sorted(glob.glob(pattern))])


def export(p, path):
    """The integer format of policy.h: inputs in 1/127, hidden units in 1/127, scores in 1/4096."""
    r = lambda x: np.clip(np.rint(x), -127, 127).astype(np.int8)
    w = r(p["W"] * 64).reshape(256, 4, -1).transpose(0, 2, 1)  # [group of 4 inputs][unit][4]
    with open(path, "wb") as f:
        for x in (w, r(p["T"] * 4096 / 127), r(p["U"] * 4096 / 127), np.rint(p["c"] * 127 * 64 + 32).astype("<i4"),
                  np.rint(p["bt"] * 4096).astype("<i4"), np.rint(p["bf"] * 4096).astype("<i4")):
            f.write(np.ascontiguousarray(x).tobytes())


def quantised(path, d, K=64):
    """Scores of all moves as the engine computes them."""
    b = np.fromfile(path, np.uint8); o = 0

    def take(shape, t):
        nonlocal o
        n = int(np.prod(shape)) * np.dtype(t).itemsize; x = b[o:o + n].view(t).reshape(shape).astype(np.int32); o += n
        return x
    w, T, U, c, bt, bf = take((256, K, 4), "i1"), take((384, K), "i1"), take((384, K), "i1"), take((8, K), "<i4"), take(384, "<i4"), take(384, "<i4")
    z = np.clip((d["x"].astype(np.int32) @ w.transpose(0, 2, 1).reshape(1024, K) + c[d["bucket"]]) >> 6, 0, 127)
    to = d["to"].astype(int); fr = to // 64 * 64 + d["from"]
    return (bt[to] + bf[fr] + np.einsum("bi,bki->bk", z, T[to] + U[fr])) / 4096


def main():
    q = argparse.ArgumentParser(); q.add_argument("cmd", choices=["train"]); q.add_argument("train"); q.add_argument("val"); q.add_argument("out")
    q.add_argument("--epochs", type=int, default=6); q.add_argument("--hidden", type=int, default=64)
    a = q.parse_args()
    import jax, jax.numpy as jnp, optax
    tr, va, K = load(a.train), load(a.val), a.hidden; N = len(tr); print("train", N, "val", len(va), flush=True)
    get = lambda d: (d["x"], d["bucket"].astype(np.int32), d["to"].astype(np.int32), d["from"].astype(np.int32),
                     d["hist"].astype(np.float32) / 2048, d["n"].astype(np.int32), d["best"].astype(np.int32))

    def scores(p, x, b, to, fr, h, n):
        z = jnp.clip(x.astype(jnp.float32) / 127 @ p["W"] + p["c"][b], 0, 1); fr = to // 64 * 64 + fr
        s = p["bt"][to] + p["bf"][fr] + jnp.einsum("bi,bki->bk", z, p["T"][to] + p["U"][fr])
        m = jnp.arange(MOVES) < n[:, None]
        return jnp.where(m, p["a"] * h + s, -1e9), jnp.where(m, s, 0), m

    def loss(p, t):
        l, s, m = scores(p, *t[:6]); ce = -jnp.take_along_axis(jax.nn.log_softmax(l), t[6][:, None], 1).mean()
        return ce + .004 * (s ** 2).sum() / m.sum(), ce
    k = jax.random.split(jax.random.PRNGKey(1), 3)
    p = dict(a=jnp.array(1.), bt=jnp.zeros(384), bf=jnp.zeros(384), W=jax.random.normal(k[0], (1024, K)) * .05, c=jnp.full((8, K), .1),
             T=jax.random.normal(k[1], (384, K)) * .02, U=jax.random.normal(k[2], (384, K)) * .02)
    bs = min(2048, N); steps = a.epochs * (N // bs)
    opt = optax.adam(optax.warmup_cosine_decay_schedule(0, 2e-3, min(500, steps // 10 + 1), steps + 1, 1e-5)); s = opt.init(p)

    @jax.jit
    def step(p, s, t):
        (_, ce), g = jax.value_and_grad(loss, has_aux=True)(p, t); u, s = opt.update(g, s, p); p = optax.apply_updates(p, u)
        for n, m in (("W", 1.98), ("T", 3.9), ("U", 3.9)): p[n] = jnp.clip(p[n], -m, m)  # what int8 can hold
        return p, s, ce
    ev = jax.jit(lambda p, t: scores(p, *t[:6])[0])

    def report(l, best):
        r = np.arange(len(best)); nll = np.logaddexp.reduce(l, axis=1) - l[r, best]; rank = (l > l[r, best][:, None]).sum(1)
        return f"log loss {nll.mean():.4f} first {(rank == 0).mean():.4f} top3 {(rank < 3).mean():.4f} mean rank {rank.mean():.3f}"
    val = lambda f: np.concatenate([np.asarray(f(va[i:i + 4096])) for i in range(0, len(va), 4096)])
    mask = lambda d: np.arange(MOVES) < d["n"][:, None]
    print("histories alone:", report(val(lambda d: np.where(mask(d), .8 * d["hist"] / 2048, -1e9)), va["best"].astype(int)), flush=True)
    rng = np.random.default_rng(0); t = time.time()
    for e in range(a.epochs):
        o = rng.permutation(N)
        for i in range(0, N - bs + 1, bs): p, s, ce = step(p, s, get(tr[np.sort(o[i:i + bs])]))
        print(f"epoch {e} {time.time() - t:.0f}s a {float(p['a']):.3f}", report(val(lambda d: ev(p, get(d))), va["best"].astype(int)), flush=True)
    P = {n: np.asarray(v) for n, v in p.items()}; export(P, a.out)
    if K == 64:
        print("as integers:", report(val(lambda d: np.where(mask(d), float(P["a"]) * d["hist"] / 2048 + quantised(a.out, d), -1e9)), va["best"].astype(int)))


if __name__ == "__main__":
    main()
