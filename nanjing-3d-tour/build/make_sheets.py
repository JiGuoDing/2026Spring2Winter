
import json, os, re, urllib.request, time
from PIL import Image, ImageDraw, ImageFont
d=json.load(open("nanjing-3d-tour/build/data/photo-candidates.json",encoding="utf-8"))
os.makedirs("nanjing-3d-tour/build/thumbs",exist_ok=True)
UA="NanjingTravelMapBuilder/1.0 (local experiment)"
mapping={}
for key,v in d.items():
    picked=v["candidates"][:6]
    mapping[key]=[]
    for i,c in enumerate(picked):
        url=re.sub(r"/1400px-","/360px-",c["thumb"])
        fn=f"nanjing-3d-tour/build/thumbs/{key}_{i}.jpg"
        if not os.path.exists(fn):
            for attempt in range(3):
                try:
                    req=urllib.request.Request(url,headers={"User-Agent":UA})
                    with urllib.request.urlopen(req,timeout=40) as f, open(fn,"wb") as o:
                        o.write(f.read())
                    break
                except Exception as e:
                    print("dl err",key,i,e); time.sleep(3)
        mapping[key].append({"i":i,"title":c["title"],"file":fn,"artist":c["artist"],"license":c["license"],"desc_url":c["desc_url"],"w":c["w"],"h":c["h"],"thumb":c["thumb"]})
    print("thumbs",key,flush=True)
json.dump(mapping,open("nanjing-3d-tour/build/data/photo-thumbs.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
# contact sheets: 2 POIs per sheet, 3x2 grid each
try:
    font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",22)
    fontbig=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",26)
except:
    font=ImageFont.load_default(); fontbig=font
keys=list(mapping.keys())
os.makedirs("nanjing-3d-tour/build/sheets",exist_ok=True)
for s in range(0,len(keys),2):
    group=keys[s:s+2]
    W,H=1320,760
    sheet=Image.new("RGB",(W,H),(18,20,30))
    dr=ImageDraw.Draw(sheet)
    dr.text((16,10),f"{group[0]} / {group[1]}",font=fontbig,fill=(255,210,90))
    for gi,key in enumerate(group):
        y0=50+gi*350
        dr.text((16,y0),key,font=font,fill=(120,220,255))
        for i,item in enumerate(mapping[key]):
            fn=item["file"]
            try:
                im=Image.open(fn).convert("RGB")
            except: continue
            im.thumbnail((400,285))
            x=16+i*430; y=y0+32
            sheet.paste(im,(x,y))
            dr.rectangle((x,y,x+399,y+285),outline=(60,70,90))
            dr.text((x+4,y+4),str(i),font=fontbig,fill=(255,255,0),stroke_width=2,stroke_fill=(0,0,0))
            dr.text((x+4,y+290),item["title"][5:][:45],font=font,fill=(200,200,210))
    out=f"nanjing-3d-tour/build/sheets/sheet{s//2+1}.jpg"
    sheet.save(out,quality=88)
    print(out,flush=True)
