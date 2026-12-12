import sys, os, cv2, numpy as np
src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
cap = cv2.VideoCapture(src)
fps = cap.get(cv2.CAP_PROP_FPS); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
print(f"fps={fps:.3f} frames={n} size={w}x{h} duration={n/fps:.2f}s")
prev=None; diffs=[]; i=0
while True:
    ok, f = cap.read()
    if not ok: break
    g = cv2.cvtColor(cv2.resize(f,(160,int(160*h/w))), cv2.COLOR_BGR2GRAY).astype(np.float32)
    diffs.append(0 if prev is None else float(np.mean(np.abs(g-prev))))
    prev=g
    if i % int(round(fps)) == 0:  # one per second overview
        cv2.imwrite(os.path.join(out, f"sec_{i/fps:06.2f}.jpg"), cv2.resize(f,(w//2,h//2)), [cv2.IMWRITE_JPEG_QUALITY,80])
    i+=1
d=np.array(diffs); print("motion mean",d.mean().round(3),"max",d.max().round(3))
# print motion timeline per 0.5s
step=max(1,int(fps/2))
print("t(s):motion", " ".join(f"{k/fps:.1f}:{d[k:k+step].mean():.2f}" for k in range(0,len(d),step)))
