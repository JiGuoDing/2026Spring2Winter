
from PIL import Image
import random, base64, io
random.seed(7)
w=h=64
im=Image.new("RGBA",(w,h))
px=[]
for y in range(h):
    for x in range(w):
        v=random.choice([70,90,110,130,150,170,190,210])
        a=random.choice([0,6,10,14,18])
        px.append((v,v,v,a))
im.putdata(px)
buf=io.BytesIO(); im.save(buf,"PNG",optimize=True)
b=buf.getvalue()
open("nanjing-3d-tour/build/assets/noise.png","wb").write(b)
print(len(b), len(base64.b64encode(b)))
