import sys, cv2, numpy as np
cap=cv2.VideoCapture(sys.argv[1]); f0,f1,step=int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5]); x0,y0,x1,y1=map(int,sys.argv[6:10])
tiles=[]
for k in range(f0,f1,step):
    cap.set(cv2.CAP_PROP_POS_FRAMES,k); ok,f=cap.read(); c=f[y0:y1,x0:x1].copy()
    cv2.putText(c,str(k),(5,25),cv2.FONT_HERSHEY_SIMPLEX,0.8,(0,0,255),2); tiles.append(c)
cols=6
while len(tiles)%cols: tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(sys.argv[2],np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0,len(tiles),cols)]),[cv2.IMWRITE_JPEG_QUALITY,85])
