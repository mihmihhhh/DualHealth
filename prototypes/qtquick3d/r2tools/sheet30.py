import sys
from PIL import Image, ImageDraw
import os
R=os.environ.get('REFERENCE_PHOTO','reference-photo.jpg')  # the reference photo to compare against
def crop_render(p, box):
    return Image.open(p).convert('RGB').crop(box)
H=int(sys.argv[3]) if len(sys.argv)>3 else 420
photo=Image.open(R).convert('RGB').crop((60,0,1140,780))
tiles=[('REFERENCE PHOTO',photo),('STABLE before',crop_render('/tmp/dsr2/c30/app-f30.png',(360,170,910,560))),('STABLE after',crop_render('/tmp/dsr2/c30c/app-f30.png',(360,170,910,560))),('LATEST after',crop_render('/tmp/dsr2/c30c/proto-f30.png',(360,170,910,560)))]
if len(sys.argv)>1 and sys.argv[1]=='dirs':
    tiles=[(a,b) for a,b in tiles]
out=[]
for t,im in tiles:
    im=im.resize((int(im.width*H/im.height),H)); d=ImageDraw.Draw(im); d.rectangle([0,0,im.width,16],fill=(0,0,0)); d.text((4,2),t,fill=(255,255,255)); out.append(im)
sh=Image.new('RGB',(sum(i.width for i in out),H)); x=0
for i in out: sh.paste(i,(x,0)); x+=i.width
sh.save(sys.argv[2],quality=75)
print(sh.size)
