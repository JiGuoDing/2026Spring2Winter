
import json, os, re, urllib.request, time
from PIL import Image, ImageDraw, ImageFont
d=json.load(open("nanjing-3d-tour/build/data/photo-candidates.json",encoding="utf-8"))
zh={
 "zhongshan":"https://upload.wikimedia.org/wikipedia/commons/a/aa/Hall_of_Sun_Yat-sen_Mausoleum.jpg",
 "mingxiaoling":"https://upload.wikimedia.org/wikipedia/commons/d/d1/Nanjing_Ming_Xiaoling_2017.11.11_08-10-27.jpg",
 "memorial":"https://upload.wikimedia.org/wikipedia/commons/a/a1/The_monument_in_the_front_of_Nanjing_Massacre_Memorial_Hall_%2820090614_9921%29.jpg",
 "jiming":"https://upload.wikimedia.org/wikipedia/commons/7/78/Jiming_Temple_Nanjing%2C_2019_%28cropped%29.jpg",
 "zhonghua":"https://upload.wikimedia.org/wikipedia/commons/3/30/20240604_Zhonghua_Men.jpg",
}
files={
 "stone":"Stone Elephant Road - camels - P1060452.JPG",
 "qixia_autumn":"Qixia Mountain Autumn.jpg",
 "qixia_temple":"Qixiachansi.jpg",
 "yihe_road8":"Yihe Road 8.jpg",
 "yihe_zh":"南京颐和路.jpg"
}
sel={
 "zhongshan":[("wiki",zh["zhongshan"]),("x4",d["zhongshan"]["candidates"][4]["thumb"]),("x5",d["zhongshan"]["candidates"][5]["thumb"])],
 "mingxiaoling":[("stone","fp:"+files["stone"]),("wiki",zh["mingxiaoling"])],
 "fuzimiao":[("n6",d["fuzimiao"]["candidates"][6]["thumb"]),("n7",d["fuzimiao"]["candidates"][7]["thumb"])],
 "museum":[("n5",d["museum"]["candidates"][5]["thumb"]),("n4",d["museum"]["candidates"][4]["thumb"])],
 "presidential":[("n0",d["presidential"]["candidates"][0]["thumb"]),("n2",d["presidential"]["candidates"][2]["thumb"])],
 "memorial":[("wiki",zh["memorial"]),("n6",d["memorial"]["candidates"][6]["thumb"])],
 "meiling":[("n0",d["meiling"]["candidates"][0]["thumb"]),("n1",d["meiling"]["candidates"][1]["thumb"])],
 "laomendong":[("n1",d["laomendong"]["candidates"][1]["thumb"]),("n3",d["laomendong"]["candidates"][3]["thumb"])],
 "xuanwu":[("n1",d["xuanwu"]["candidates"][1]["thumb"]),("n4",d["xuanwu"]["candidates"][4]["thumb"])],
 "jiming":[("wiki",zh["jiming"]),("n0",d["jiming"]["candidates"][0]["thumb"])],
 "zhonghua":[("wiki",zh["zhonghua"]),("n5",d["zhonghua"]["candidates"][5]["thumb"])],
 "baoen":[("n3",d["baoen"]["candidates"][3]["thumb"]),("n2",d["baoen"]["candidates"][2]["thumb"])],
 "niushou":[("n0",d["niushou"]["candidates"][0]["thumb"]),("n2",d["niushou"]["candidates"][2]["thumb"])],
 "qixia":[("autumn","fp:"+files["qixia_autumn"]),("temple","fp:"+files["qixia_temple"])],
 "avantgarde":[("n2",d["avantgarde"]["candidates"][2]["thumb"]),("n0",d["avantgarde"]["candidates"][0]["thumb"])],
 "yihe":[("road8","fp:"+files["yihe_road8"]),("zh","fp:"+files["yihe_zh"]),("n4",d["yihe"]["candidates"][4]["thumb"])],
 "yuejiang":[("n3",d["yuejiang"]["candidates"][3]["thumb"]),("n4",d["yuejiang"]["candidates"][4]["thumb"])],
 "eye":[("n0",d["eye"]["candidates"][0]["thumb"]),("n2",d["eye"]["candidates"][2]["thumb"])]
}
UA="NanjingTravelMapBuilder/1.0 (local experiment)"
os.makedirs("nanjing-3d-tour/build/picks",exist_ok=True)
for key,items in sel.items():
    for tag,url in items:
        if url.startswith("fp:"):
            url="https://commons.wikimedia.org/wiki/Special:FilePath/"+urllib.parse.quote(url[3:])+"?width=1200"
        else:
            url=url.split("?")[0]
        ext=".jpg"
        fn=f"nanjing-3d-tour/build/picks/{key}_{tag}{ext}"
        if os.path.exists(fn): continue
        for attempt in range(3):
            try:
                req=urllib.request.Request(url,headers={"User-Agent":UA})
                with urllib.request.urlopen(req,timeout=60) as f, open(fn,"wb") as o:
                    o.write(f.read())
                time.sleep(0.8)
                break
            except Exception as e:
                print("dl err",key,tag,e); time.sleep(5)
        print("ok",key,tag,os.path.getsize(fn) if os.path.exists(fn) else 0,flush=True)
        time.sleep(1.2)
# sheets: 3 POIs per sheet, 3 images max per row
font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",20)
big=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",24)
keys=list(sel.keys())
os.makedirs("nanjing-3d-tour/build/picksheets",exist_ok=True)
for s in range(0,len(keys),3):
    group=keys[s:s+3]
    W,H=1360,1050
    sh=Image.new("RGB",(W,H),(14,16,24)); dr=ImageDraw.Draw(sh)
    dr.text((14,8),f"picks {s+1} · "+", ".join(group),font=big,fill=(255,205,90))
    for gi,key in enumerate(group):
        y=52+gi*330
        dr.text((14,y),key,font=font,fill=(110,220,255))
        for i,(tag,url) in enumerate(sel[key]):
            fn=f"nanjing-3d-tour/build/picks/{key}_{tag}.jpg"
            if not os.path.exists(fn): continue
            im=Image.open(fn).convert("RGB"); im.thumbnail((430,280))
            x=14+i*448; yy=y+28
            sh.paste(im,(x,yy))
            dr.rectangle((x,yy,x+429,yy+279),outline=(55,65,85))
            dr.text((x+4,yy+4),tag,font=big,fill=(255,255,0),stroke_width=2,stroke_fill=(0,0,0))
    out=f"nanjing-3d-tour/build/picksheets/p{s//3+1}.jpg"
    sh.save(out,quality=90); print(out,flush=True)
