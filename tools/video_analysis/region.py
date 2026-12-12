import sys, cv2, numpy as np
cap=cv2.VideoCapture(sys.argv[1]); fps=cap.get(cv2.CAP_PROP_FPS)
t0,t1=float(sys.argv[2]),float(sys.argv[3]); regs={}
for r in sys.argv[4:]:
    n,x0,y0,x1,y1=r.split(":"); regs[n]=tuple(map(int,(x0,y0,x1,y1)))
cap.set(cv2.CAP_PROP_POS_FRAMES,int(t0*fps)); prev={}; i=int(t0*fps); full=None
while i<t1*fps:
    ok,f=cap.read(); i+=1
    if not ok: break
    g=cv2.cvtColor(f,cv2.COLOR_BGR2GRAY).astype(np.int16)
    whole=float(np.mean(np.abs(g[::8,::8]-full[::8,::8]))) if full is not None else 0; full=g
    out=[]
    for n,(x0,y0,x1,y1) in regs.items():
        c=g[y0:y1,x0:x1]
        if n in prev:
            d=float(np.mean(np.abs(c-prev[n])))
            if d>0.8 and whole<1.5: out.append(f"{n}={d:.1f}")
        prev[n]=c
    if out: print(f"{i/fps:6.2f}s (frame {i}) whole={whole:.2f}", " ".join(out))
