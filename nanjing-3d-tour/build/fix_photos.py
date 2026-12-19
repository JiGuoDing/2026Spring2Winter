
import os
from PIL import Image, ImageOps
for k, f, c in [("zhongshan","zhongshan_x4.jpg",(0.5,0.28)),("yihe","yihe_n4.jpg",(0.5,0.48))]:
    im=Image.open(f"nanjing-3d-tour/build/picks/{f}").convert("RGB")
    im=ImageOps.fit(im,(1000,600),method=Image.LANCZOS,centering=c)
    im.save(f"nanjing-3d-tour/build/photos/final/{k}.jpg",quality=78,optimize=True,progressive=True)
    print(k)
