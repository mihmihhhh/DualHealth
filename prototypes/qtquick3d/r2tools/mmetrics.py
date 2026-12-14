import sys, numpy as np
from PIL import Image
def lin(a): a=a/255.0; return np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4)
def metrics(p):
    a=np.asarray(Image.open(p).convert('RGB')).astype(float)
    mx=a.max(2); mn=a.min(2)
    m=(mx>60); m[:, :200]=False; m[:, 1000:]=False
    # drop the thin light-bar/halo blue and the dark core: keep shell-like pixels = bright or saturated, exclude pure-blue bar (B>200, R,G<80 for cobalt handled by bright)
    Y=0.2126*lin(a[...,0])+0.7152*lin(a[...,1])+0.0722*lin(a[...,2])
    sat=np.where(mx>0,(mx-mn)/np.maximum(mx,1),0)
    S=m
    y=Y[S]; s=sat[S]
    white=((mn>170)&(sat<0.3))[S].mean()
    return dict(n=int(S.sum()),Yp50=np.percentile(y,50),Yp95=np.percentile(y,95),Yp99=np.percentile(y,99),sat=s.mean(),satp50=np.percentile(s,50),white=white,hi=(y>0.5*np.percentile(y,99.9)).mean())
if __name__=='__main__':
    for p in sys.argv[1:]:
        m=metrics(p); print(p.split('/')[-1], ' '.join(f'{k}={v:.3f}' if isinstance(v,float) else f'{k}={v}' for k,v in m.items()))
