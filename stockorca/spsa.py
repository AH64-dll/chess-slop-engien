"""SPSA self-tuning at tiny node budgets. Each iteration: one reversed-colour
pair between theta+c*d and theta-c*d. State checkpointed; Polyak average kept."""
import argparse, json, math, multiprocessing as mp, os, random, sys, time
from arena import Engine, play, openings
def worker(k,a,env,tq,rq):
    os.sched_setaffinity(0,{k%os.cpu_count()})
    A=Engine(a.engine,env); B=Engine(a.engine,env); gen=openings(a.seed*1000+k)
    while True:
        t=tq.get()
        if t is None: break
        i,p,m,lim=t; A.set(p); B.set(m); f=next(gen)
        r=play(A,B,f,lim)+1-play(B,A,f,lim)-1
        rq.put((i,r*2))   # wins-losses over the pair, in [-2,2]
    A.quit(); B.quit()
def main():
    q=argparse.ArgumentParser(); q.add_argument('engine'); q.add_argument('--params'); q.add_argument('--state')
    q.add_argument('--pairs',type=int); q.add_argument('--r',type=float,default=.004); q.add_argument('--limits',default='2500')
    q.add_argument('--prior',default=''); q.add_argument('--seed',type=int,default=50); a=q.parse_args()
    spec=json.load(open(a.params))  # name: [start, c, lo, hi]
    N=list(spec); x={n:spec[n][0]/spec[n][1] for n in N}; avg=dict(x); na=0; it=0; rng=random.Random(a.seed)
    if os.path.exists(a.state):
        s=json.load(open(a.state)); x,avg,na,it=s['x'],s['avg'],s['na'],s['it']; rng.seed(a.seed+it)
    lims=[f'go nodes {v}' for v in a.limits.split(',')]
    env={'ORCA_PRIOR':a.prior} if a.prior else {}
    tq,rq=mp.Queue(),mp.Queue(); W=os.cpu_count()
    ps=[mp.Process(target=worker,args=(k,a,env,tq,rq)) for k in range(W)]; [p.start() for p in ps]
    clip=lambda n,v:min(max(v,spec[n][2]),spec[n][3])
    pend={}; tot=0; t0=time.time(); sent=it
    def rnd(v): f=math.floor(v); return f+(rng.random()<v-f)
    def send():
        nonlocal sent
        d={n:rng.choice((-1,1)) for n in N}; c=1.0
        P={n:rnd(clip(n,(x[n]+c*d[n])*spec[n][1])) for n in N}; M={n:rnd(clip(n,(x[n]-c*d[n])*spec[n][1])) for n in N}
        pend[sent]=d; tq.put((sent,P,M,rng.choice(lims))); sent+=1
    for _ in range(W+1): send()
    while it<a.pairs:
        i,r=rq.get(timeout=600); d=pend.pop(i); it+=1
        g=a.r*(1+.1)**.5/(it/a.pairs+.1)**.5 if a.pairs else a.r
        for n in N: x[n]=min(max(x[n]+g*r*d[n],spec[n][2]/spec[n][1]),spec[n][3]/spec[n][1])
        if it>a.pairs*.4:
            na+=1
            for n in N: avg[n]+=(x[n]-avg[n])/na
        if sent<a.pairs: send()
        if it%500==0 or it==a.pairs:
            json.dump(dict(x=x,avg=avg,na=na,it=it),open(a.state,'w'))
            json.dump({n:round((avg if na else x)[n]*spec[n][1]) for n in N},open(a.state+'.best','w'))
            mv=sorted(N,key=lambda n:-abs(x[n]-spec[n][0]/spec[n][1]))[:8]
            print(it,round(time.time()-t0),' '.join(f'{n}:{spec[n][0]}->{x[n]*spec[n][1]:.0f}' for n in mv),flush=True)
        if it>=a.pairs: break
    for _ in ps: tq.put(None)
    [p.join() for p in ps]
main()
