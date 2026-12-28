import numpy as np, glob, sys
S=[(2,65536),(16,64,8),(2,2,16,64,16,64),(16,64,16,64),(16,64)]
n=0; tot=None
for f in glob.glob(sys.argv[1]):
    n+=int(np.fromfile(f,'<i8',1)[0]); a=np.fromfile(f,'<i8',offset=8)
    tot=a if tot is None else tot+a
print('samples',n,len(tot))
H=len(tot)//2; K=float(sys.argv[3]); C=tot[H:].astype(float); V=tot[:H].astype(float); out=[]; o=0
P=np.arange(16)^8; P[[0,7,8,15]]=[0,7,8,15]; Q=np.arange(64)^56; R=np.arange(65536)^(56|56<<6)
for i,s in enumerate(S):
    k=int(np.prod(s)); t=V[o:o+k].reshape(s); cc=C[o:o+k].reshape(s); o+=k
    def mir(t):
      if i==0: return t[::-1][:,R]
      elif i in(1,): return t[P][:,Q]
      elif i==2: return t[:,:,P][:,:,:,Q][:,:,:,:,P][:,:,:,:,:,Q]
      elif i==3: return t[P][:,Q][:,:,P][:,:,:,Q]
      else: return t[P][:,Q]
    m=mir(t); mc=mir(cc)
    c=np.corrcoef(t.ravel(),m.ravel())[0,1]
    t=(t+m)/(cc+mc+K); print(s,'colour corr %.3f'%c,'min %.0f max %.0f rms %.1f nz %.3f'%(t.min(),t.max(),(t**2).mean()**.5,(abs(t)>.5).mean()))
    out.append(np.clip(np.rint(t),-32000,32000).astype('<i2').ravel())
np.concatenate(out).tofile(sys.argv[2])
