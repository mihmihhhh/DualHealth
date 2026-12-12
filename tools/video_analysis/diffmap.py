# find frames where small localized changes happen (button presses) in 4-27s range: report bbox of change
import sys, cv2, numpy as np
cap=cv2.VideoCapture(sys.argv[1]); fps=cap.get(cv2.CAP_PROP_FPS)
t0,t1=float(sys.argv[2]),float(sys.argv[3])
cap.set(cv2.CAP_PROP_POS_FRAMES,int(t0*fps)); prev=None; i=int(t0*fps)
while i < t1*fps:
    ok,f=cap.read(); i+=1
    if not ok: break
    g=cv2.cvtColor(cv2.resize(f,(855,494)),cv2.COLOR_BGR2GRAY).astype(np.int16)
    if prev is not None:
        m=(np.abs(g-prev)>12).astype(np.uint8)
        m[440:,:]=0  # ignore bottom UI bar
        if m.sum()>15:
            ys,xs=np.nonzero(m); print(f"{i/fps:6.2f}s px={m.sum():5d} bbox=({xs.min()*4},{ys.min()*4})-({xs.max()*4},{ys.max()*4})")
    prev=g
