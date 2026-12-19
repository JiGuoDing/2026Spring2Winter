
from PIL import Image, ImageDraw, ImageFont
import json, os
pois=json.load(open("nanjing-3d-tour/build/data/pois.json",encoding="utf-8"))["pois"]
font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",20)
fontC=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",18)
os.makedirs("nanjing-3d-tour/build/sheets2",exist_ok=True)
# map crops 600x480 around active center, 6 cols x 3 rows
W,H=6*320,3*300
sh=Image.new("RGB",(W,H),(10,12,20)); dr=ImageDraw.Draw(sh)
for i,p in enumerate(pois):
    fn=f"nanjing-3d-tour/build/shots/stops/{i}.png"
    im=Image.open(fn).convert("RGB")
    crop=im.crop((216,170,816,650)).resize((310,248))
    x=(i%6)*320+5; y=(i//6)*300+30
    sh.paste(crop,(x,y))
    dr.text((x,y-22),f"{i+1:02d} {p['name']}",font=font,fill=(255,225,150))
sh.save("nanjing-3d-tour/build/sheets2/map_all.jpg",quality=90)
# sidebar top 390x310, 6 cols x 3 rows
W,H=6*310,3*275
sh2=Image.new("RGB",(W,H),(10,12,20)); dr2=ImageDraw.Draw(sh2)
for i,p in enumerate(pois):
    im=Image.open(f"nanjing-3d-tour/build/shots/stops/{i}.png").convert("RGB")
    crop=im.crop((1032,0,1422,300)).resize((306,235))
    x=(i%6)*310+5; y=(i//6)*275+30
    sh2.paste(crop,(x,y))
    dr2.text((x,y-22),f"{i+1:02d} {p['name']}",font=fontC,fill=(255,225,150))
sh2.save("nanjing-3d-tour/build/sheets2/sidebar_all.jpg",quality=90)
print("saved")
