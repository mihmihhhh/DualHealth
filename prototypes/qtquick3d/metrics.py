"""metrics.py A.png B.png : bbox + mean colour of 'controller' pixels (differing from the corner background) + bg samples + shell sample."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QImage, QGuiApplication
app = QGuiApplication([])
def stat(f):
    im = QImage(f).convertToFormat(QImage.Format.Format_RGB32); w, h = im.width(), im.height()
    bg = im.pixelColor(5, 5); xs = []; ys = []; acc = [0, 0, 0]; n = 0; lum = []
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            c = im.pixelColor(x, y)
            if abs(c.red()-bg.red())+abs(c.green()-bg.green())+abs(c.blue()-bg.blue()) > 150:
                xs.append(x); ys.append(y); acc[0]+=c.red(); acc[1]+=c.green(); acc[2]+=c.blue(); n += 1
                lum.append(0.2126*c.red()+0.7152*c.green()+0.0722*c.blue())
    lum.sort()
    bgs = [tuple(im.pixelColor(*p).getRgb()[:3]) for p in [(5,5),(w//2,5),(w//4,h//2),(w//2,int(h*.92)),(int(w*.9),int(h*.9))]]
    return dict(bbox=(min(xs),max(xs),min(ys),max(ys)), size=(max(xs)-min(xs), max(ys)-min(ys)), mean=tuple(round(a/n) for a in acc),
                lum_p10_50_90=(round(lum[len(lum)//10]), round(lum[len(lum)//2]), round(lum[len(lum)*9//10])), bg=bgs)
for f in sys.argv[1:]:
    print(os.path.basename(f), stat(f))
