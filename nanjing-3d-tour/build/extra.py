
import json, urllib.request, time, os
d=json.load(open("nanjing-3d-tour/build/data/photo-candidates.json",encoding="utf-8"))
items=[
 ("jiming_wiki","https://thumb.wikimedia.org/wikipedia/commons/thumb/7/78/Jiming_Temple_Nanjing%2C_2019_%28cropped%29.jpg/1280px-Jiming_Temple_Nanjing%2C_2019_%28cropped%29.jpg"),
 ("zhonghua_wiki","https://thumb.wikimedia.org/wikipedia/commons/thumb/3/30/20240604_Zhonghua_Men.jpg/1280px-20240604_Zhonghua_Men.jpg"),
 ("jiming_2",d["jiming"]["candidates"][2]["thumb"]),
 ("jiming_3",d["jiming"]["candidates"][3]["thumb"]),
 ("zhonghua_6",d["zhonghua"]["candidates"][6]["thumb"]),
 ("zhonghua_7",d["zhonghua"]["candidates"][7]["thumb"]),
]
UA="NanjingTravelMapBuilder/1.0"
for tag,url in items:
    url=url.split("?")[0]
    if "/1400px-" in url: url=url.replace("/1400px-","/1280px-")
    fn=f"nanjing-3d-tour/build/picks/{tag}.jpg"
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA})
        with urllib.request.urlopen(req,timeout=60) as f: open(fn,"wb").write(f.read())
        print("ok",tag,os.path.getsize(fn))
    except Exception as e:
        print("ERR",tag,e)
    time.sleep(6)
from PIL import Image, ImageDraw, ImageFont
font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",22)
sh=Image.new("RGB",(1360,640),(14,16,24)); dr=ImageDraw.Draw(sh)
for i,(tag,url) in enumerate(items):
    fn=f"nanjing-3d-tour/build/picks/{tag}.jpg"
    if not os.path.exists(fn) or os.path.getsize(fn)==0: continue
    im=Image.open(fn).convert("RGB"); im.thumbnail((430,400))
    x=10+(i%3)*450; y=10+(i//3)*310
    sh.paste(im,(x,y)); dr.text((x+4,y+4),tag,font=font,fill=(255,255,0),stroke_width=2,stroke_fill=(0,0,0))
sh.save("nanjing-3d-tour/build/picksheets/extra.jpg",quality=90)
print("saved extra")
