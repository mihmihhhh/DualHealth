import numpy as np
from PIL import Image, ImageDraw
import os
OUT=os.path.expanduser('~/dualhealth-media/dualsense-latest-round2/')
D='/tmp/dsr2/'
def bbox(p):
    a=np.asarray(Image.open(p).convert('RGB')).astype(int); m=a.max(2)>40; m[:, :200]=False; m[:,1000:]=False; m[:120]=False
    ys,xs=np.where(m); return (max(0,xs.min()-10),max(0,ys.min()-10),xs.max()+10,ys.max()+10)
def tile(p,label,H,crop=None,fit=False):
    im=Image.open(p).convert('RGB')
    if crop=='bbox': im=im.crop(bbox(p))
    elif crop: im=im.crop(crop)
    im=im.resize((int(im.width*H/im.height),H),Image.LANCZOS)
    d=ImageDraw.Draw(im); d.rectangle([0,0,im.width,20],fill=(0,0,0)); d.text((6,5),label,fill=(255,255,255))
    return im
def trip(name,items,H=520,crop=None):
    ts=[tile(p,l,H,crop) for l,p in items]
    sh=Image.new('RGB',(sum(t.width for t in ts)+6*(len(ts)-1),H),(30,30,30)); x=0
    for t in ts: sh.paste(t,(x,0)); x+=t.width+6
    sh.save(OUT+name,optimize=True); print(name,sh.size)
T=[('BEFORE (LATEST)',),('AFTER (LATEST)',),('STABLE',)]
# 1 light bar
trip('lightbar-end-down-the-leg.png',[('BEFORE (LATEST)',D+'b2/proto-e3.png'),('AFTER (LATEST)',D+'after/proto-lb3.png'),('STABLE (framing differs)',D+'b2/app-e3.png')])
trip('lightbar-mid.png',[('BEFORE (LATEST)',D+'before/proto-lb_mid.png'),('AFTER (LATEST)',D+'after/proto-lbm.png'),('STABLE (framing differs)',D+'stable/app-lb_mid.png')])
trip('lightbar-top-corner.png',[('BEFORE (LATEST)',D+'before/proto-lb_top.png'),('AFTER (LATEST)',D+'after/proto-lbt.png'),('STABLE (framing differs)',D+'stable/app-lb_top.png')])
trip('lightbar-right-strip-and-volcanic.png',[('AFTER right strip (white)',D+'after/proto-lb3r.png'),('AFTER left strip (volcanic)',D+'after/proto-lbv.png')])
# 2 LEDs
trip('leds-player1.png',[('BEFORE (LATEST)',D+'before/proto-leds.png'),('AFTER (LATEST)',D+'after/proto-leds_v0.png'),('STABLE (player_leds=4)',D+'s2/app-leds_v0.png')])
trip('leds-all-five.png',[('AFTER (LATEST) mask 31',D+'after/proto-leds_v1.png'),('STABLE player_leds=31',D+'s2/app-leds_v1.png')])
trip('leds-off.png',[('AFTER (LATEST) mask 0',D+'after/proto-leds_v2.png')])
# 3 mute
trip('mute-off.png',[('BEFORE (LATEST)',D+'before/proto-mute.png'),('AFTER (LATEST)',D+'after/proto-mute_v0.png'),('STABLE (mute_led=0)',D+'s2/app-mute_v0.png')])
trip('mute-on.png',[('BEFORE (LATEST): no on state',D+'before/proto-mute.png'),('AFTER (LATEST)',D+'after/proto-mute_v1.png'),('STABLE (mute_led=1)',D+'s2/app-mute_v1.png')])
# 4 metals
for nm,key in (('cobalt','cb'),('volcanic','vr'),('silver','ss')):
    trip(f'metal-{nm}-grip.png',[('BEFORE (LATEST)',D+f'm0/proto-{key}_g.png'),('AFTER (LATEST)',D+f'after/proto-{key}_g.png'),('STABLE',D+f'm0/app-{key}_g.png')],H=560,crop='bbox')
    trip(f'metal-{nm}-tilt-a.png',[('BEFORE (LATEST)',D+f'm0/proto-{key}_a.png'),('AFTER (LATEST)',D+f'after/proto-{key}_a.png'),('STABLE (framing differs)',D+f'm0/app-{key}_a.png')],H=520)
    trip(f'metal-{nm}-tilt-b.png',[('BEFORE (LATEST)',D+f'm0/proto-{key}_b.png'),('AFTER (LATEST)',D+f'after/proto-{key}_b.png'),('STABLE (framing differs)',D+f'm0/app-{key}_b.png')],H=520)
    trip(f'metal-{nm}-left-grip.png',[('AFTER (LATEST)',D+f'after/proto-{key}_l.png'),('STABLE',D+f'm0/app-{key}_l.png')],H=560,crop='bbox')
