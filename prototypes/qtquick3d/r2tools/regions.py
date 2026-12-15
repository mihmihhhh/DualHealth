"""Region tone sampler for the 30th Anniversary front views: photo vs renders. Usage: regions.py IMAGE [photo|render] [--mark OUT.jpg]"""
import sys
import numpy as np
from PIL import Image, ImageDraw

REG = {  # fractions of the controller bbox (x, y)
    "shell_wing_L": (0.075, 0.72), "shell_wing_R": (0.925, 0.72),
    "touchpad": (0.50, 0.17), "core": (0.40, 0.53), "core_low": (0.50, 0.66),
    "stick_L": (0.29, 0.50), "stick_R": (0.71, 0.50),
    "bumper_L": (0.085, 0.025), "dpad": (0.115, 0.30), "cross": (0.885, 0.39),
}

PHOTO = {"shell_wing_L": (190, 580), "shell_wing_R": (1020, 580), "touchpad": (600, 140), "core": (500, 392), "core_low": (594, 524),
         "stick_L": (400, 390), "stick_R": (780, 390), "bumper_L": (190, 24), "dpad": (220, 230), "cross": (944, 336)}  # picked on the reference photo (1200x840)

def bbox(im, kind):
    a = np.asarray(im).astype(int)
    if kind == "photo":
        m = a.min(2) < 205; m[:6]=False; m[-6:]=False; m[:, :6]=False; m[:, -6:]=False
    else:
        m = a.max(2) > 34
        m[:, :330] = False; m[:, 930:] = False; m[:150] = False; m[560:] = False
    if kind == 'photo': return 124, 6, 1064, 800   # picked on the photo (controller extent)
    ys, xs = np.where(m)
    return xs.min(), ys.min(), xs.max(), ys.max()

def sample(path, kind, mark=None, r=6):
    im = Image.open(path).convert("RGB")
    x0, y0, x1, y1 = bbox(im, kind)
    a = np.asarray(im).astype(float)
    out = {}
    d = ImageDraw.Draw(im)
    for k, (fx, fy) in REG.items():
        x = int(x0 + fx * (x1 - x0)); y = int(y0 + fy * (y1 - y0))
        if kind == "photo": x, y = PHOTO[k]
        px = a[y-r:y+r+1, x-r:x+r+1].reshape(-1, 3).mean(0)
        out[k] = px
        d.ellipse([x-r, y-r, x+r, y+r], outline=(255, 0, 255), width=2)
    if mark:
        im.crop((x0-10, y0-10, x1+10, y1+10)).save(mark, quality=70)
    return out, (x0, y0, x1, y1)

def lin(c): c = c/255; return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4
def Y(rgb): return .2126*lin(rgb[0]) + .7152*lin(rgb[1]) + .0722*lin(rgb[2])
def hexs(rgb): return "#%02X%02X%02X" % tuple(int(round(v)) for v in rgb)

if __name__ == "__main__":
    res, bb = sample(sys.argv[1], sys.argv[2], sys.argv[4] if len(sys.argv) > 4 else None)
    ref = Y(res["shell_wing_L"])
    print(path := sys.argv[1], "bbox", bb)
    for k, v in res.items(): print(f"  {k:13s} {hexs(v)}  Y={Y(v):.3f}  ratio_to_wing={Y(v)/max(ref,1e-6):.2f}")
