"""SPSA self-tuning at tiny budgets. Each iteration: one reversed-colour pair between
theta+c*d and theta-c*d. State is checkpointed; the Polyak average is kept.

For every parameter the run also keeps z, the significance of "the side with the higher
value scored better" over all games. With ~150 parameters most of the final movement is
noise, so <state>.best holds the average shrunk by max(0, 1 - 1/z^2) (James-Stein).

The gradient is that of an engine whose constants are ALL shaken at once. Check first
how much strength that costs: it was 150 Elo until the weights of two blends were tied
(see parametrize.py), and the tuner then learned what suits a broken engine."""
import argparse, json, math, multiprocessing as mp, os, queue, random, time
from arena import Engine, play, openings


def worker(k, a, env, fixed, tq, rq):
    os.sched_setaffinity(0, {k % os.cpu_count()})
    A = Engine(a.engine, env, fixed); B = Engine(a.engine, env, fixed); gen = openings(a.seed * 1000 + k)
    while True:
        t = tq.get()
        if t is None: break
        i, p, m, (lim, opts) = t; A.set({**p, **opts}); B.set({**m, **opts}); f = next(gen); A.spent = B.spent = 0
        r = 2 * (play(A, B, f, lim, a.win_cp, 4) - play(B, A, f, lim, a.win_cp, 4))  # wins - losses, in [-2, 2]
        rq.put((i, r - a.cost * math.log2(A.spent / B.spent)))
    A.quit(); B.quit()


def main():
    q = argparse.ArgumentParser(); q.add_argument('engine'); q.add_argument('--params'); q.add_argument('--state')
    q.add_argument('--pairs', type=int); q.add_argument('--r', type=float, default=.0025)
    q.add_argument('--limits', default='2500', help='comma separated, one is drawn for every pair; a bare number means nodes, or e.g. "cputime 2000,nodes 3000 SaveEnergy=85" with options for both sides')
    q.add_argument('--prior', default='', help='short for --env ORCA_PRIOR=FILE')
    q.add_argument('--env', nargs='*', default=[]); q.add_argument('--fixed', nargs='*', default=[])
    q.add_argument('--win-cp', type=int, default=500); q.add_argument('--cscale', type=float, default=1.)
    q.add_argument('--cost', type=float, default=0., help='what twice the CPU time must bring, in wins - losses per pair; 1.3 is the rate of a plain larger budget')
    q.add_argument('--seed', type=int, default=50); a = q.parse_args()
    spec = {n: [v[0], v[1] * a.cscale, v[2], v[3]] for n, v in json.load(open(a.params)).items()}  # name: [start, c, lo, hi]
    N = list(spec); x0 = {n: spec[n][0] / spec[n][1] for n in N}; x = dict(x0); avg = dict(x)
    S = dict.fromkeys(N, 0.); R2 = 0.; na = it = 0; rng = random.Random(a.seed)
    if os.path.exists(a.state):
        s = json.load(open(a.state)); x, avg, na, it = (s[k] for k in ('x', 'avg', 'na', 'it')); rng.seed(a.seed + it)
        S.update(s.get('S', {})); R2 = s.get('R2', 0.)  # absent from older checkpoints
    lims = []
    for v in a.limits.split(','):
        w = [x for x in v.split() if '=' not in x]
        lims.append(('go ' + ' '.join(w if len(w) > 1 else ['nodes'] + w), dict(x.split('=', 1) for x in v.split() if '=' in x)))
    env = dict(e.split('=', 1) for e in a.env + ([f'ORCA_PRIOR={a.prior}'] if a.prior else [])); fixed = dict(e.split('=', 1) for e in a.fixed)
    tq, rq = mp.Queue(), mp.Queue(); W = os.cpu_count()
    ps = [mp.Process(target=worker, args=(k, a, env, fixed, tq, rq)) for k in range(W)]; [p.start() for p in ps]
    clip = lambda n, v: min(max(v, spec[n][2]), spec[n][3])
    pend = {}; t0 = time.time(); sent = it

    def rnd(v): f = math.floor(v); return f + (rng.random() < v - f)

    def send():
        nonlocal sent
        d = {n: rng.choice((-1, 1)) for n in N}
        P, M = ({n: rnd(clip(n, (x[n] + g * d[n]) * spec[n][1])) for n in N} for g in (1, -1))
        pend[sent] = d; tq.put((sent, P, M, rng.choice(lims))); sent += 1

    def result():
        while True:
            try: return rq.get(timeout=60)
            except queue.Empty:  # a paused machine is fine, a dead worker is not
                if any(p.exitcode is not None for p in ps): [p.terminate() for p in ps]; raise SystemExit('a worker died')

    for _ in range(W + 1): send()
    while it < a.pairs:
        i, r = result(); d = pend.pop(i); it += 1; R2 += r * r
        g = a.r * (1.1 / (it / a.pairs + .1)) ** .5
        for n in N:
            S[n] += r * d[n]
            x[n] = min(max(x[n] + g * r * d[n], spec[n][2] / spec[n][1]), spec[n][3] / spec[n][1])
        if it > a.pairs * .4:
            na += 1
            for n in N: avg[n] += (x[n] - avg[n]) / na
        if sent < a.pairs: send()
        if it % 500 == 0 or it == a.pairs:
            z = {n: S[n] / math.sqrt(R2 or 1) for n in N}; y = avg if na else x
            json.dump(dict(x=x, avg=avg, na=na, it=it, S=S, R2=R2), open(a.state + '.tmp', 'w')); os.replace(a.state + '.tmp', a.state)
            shr = {n: max(0., 1 - 1 / z[n] ** 2) if z[n] else 0. for n in N}
            json.dump({n: round((x0[n] + (y[n] - x0[n]) * shr[n]) * spec[n][1]) for n in N}, open(a.state + '.best', 'w'))
            json.dump({n: round(y[n] * spec[n][1]) for n in N}, open(a.state + '.raw', 'w'))
            mv = sorted(N, key=lambda n: -abs(z[n]))[:10]
            print(it, f'{time.time() - t0:.0f}s chi2/n {sum(v * v for v in z.values()) / len(N):.2f}',
                  ' '.join(f'{n}:{spec[n][0]}->{x[n] * spec[n][1]:.0f}(z{z[n]:+.1f})' for n in mv), flush=True)
    for _ in ps: tq.put(None)
    [p.join() for p in ps]


if __name__ == '__main__':
    main()
