import sys, os, glob, cv2, numpy as np
d, out, start, end = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
files=[f for f in sorted(glob.glob(os.path.join(d,"sec_*.jpg"))) if start<=float(os.path.basename(f)[4:-4])<end]
tiles=[]
for f in files:
    im=cv2.imread(f); im=cv2.resize(im,(570,329))
    cv2.putText(im,os.path.basename(f)[4:-4]+"s",(8,28),cv2.FONT_HERSHEY_SIMPLEX,0.9,(0,0,255),2)
    tiles.append(im)
cols=4
while len(tiles)%cols: tiles.append(np.zeros_like(tiles[0]))
rows=[np.hstack(tiles[i:i+cols]) for i in range(0,len(tiles),cols)]
cv2.imwrite(out,np.vstack(rows),[cv2.IMWRITE_JPEG_QUALITY,85])
