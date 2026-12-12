import sys, cv2
src,out=sys.argv[1],sys.argv[2]
cap=cv2.VideoCapture(src); fps=cap.get(cv2.CAP_PROP_FPS)
for spec in sys.argv[3:]:
    t,x0,y0,x1,y1,scale=spec.split(":"); t=float(t)
    cap.set(cv2.CAP_PROP_POS_FRAMES,int(t*fps)); ok,f=cap.read()
    c=f[int(y0):int(y1),int(x0):int(x1)]
    s=float(scale); c=cv2.resize(c,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
    cv2.imwrite(f"{out}/grab_{t:06.2f}_{x0}_{y0}.jpg",c,[cv2.IMWRITE_JPEG_QUALITY,88])
