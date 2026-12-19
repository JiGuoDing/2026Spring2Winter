
import json, os
from PIL import Image, ImageOps, ImageDraw, ImageFont
picks = {
 "zhongshan":"zhongshan_x4.jpg",
 "mingxiaoling":"mingxiaoling_stone.jpg",
 "fuzimiao":"fuzimiao_n6.jpg",
 "museum":"museum_n5.jpg",
 "presidential":"presidential_n0.jpg",
 "memorial":"memorial_n6.jpg",
 "meiling":"meiling_n0.jpg",
 "laomendong":"laomendong_n1.jpg",
 "xuanwu":"xuanwu_n1.jpg",
 "jiming":"jiming_wiki.jpg",
 "zhonghua":"zhonghua_wiki.jpg",
 "baoen":"baoen_n3.jpg",
 "niushou":"niushou_n0.jpg",
 "qixia":"qixia_autumn.jpg",
 "avantgarde":"avantgarde_n2.jpg",
 "yihe":"yihe_zh.jpg",
 "yuejiang":"yuejiang_n4.jpg",
 "eye":"eye_n0.jpg",
}
centers = {"baoen":(0.5,0.38),"yuejiang":(0.5,0.5),"jiming":(0.5,0.45),"yihe":(0.5,0.5),"zhongshan":(0.5,0.5)}
os.makedirs("nanjing-3d-tour/build/photos/final",exist_ok=True)
for k,f in picks.items():
    src=f"nanjing-3d-tour/build/picks/{f}"
    im=Image.open(src).convert("RGB")
    im=ImageOps.fit(im,(1000,600),method=Image.LANCZOS,centering=centers.get(k,(0.5,0.45)))
    out=f"nanjing-3d-tour/build/photos/final/{k}.jpg"
    im.save(out,quality=78,optimize=True,progressive=True)
    print(k, os.path.getsize(out)//1024, "KB")
# contact sheet 6x3
font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",20)
keys=list(picks.keys())
W,H=1560,690
sh=Image.new("RGB",(W,H),(12,14,22)); dr=ImageDraw.Draw(sh)
for i,k in enumerate(keys):
    im=Image.open(f"nanjing-3d-tour/build/photos/final/{k}.jpg").resize((260,156))
    x=4+(i%6)*258; y=4+(i//6)*228
    sh.paste(im,(x,y)); dr.text((x+3,y+3),k,font=font,fill=(255,230,120),stroke_width=2,stroke_fill=(0,0,0))
sh.save("nanjing-3d-tour/build/photos/final_contact.jpg",quality=90)
print("total",sum(os.path.getsize(f"nanjing-3d-tour/build/photos/final/{k}.jpg") for k in keys)//1024,"KB")
