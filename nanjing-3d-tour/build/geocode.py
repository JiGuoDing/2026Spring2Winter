
import json, urllib.parse, urllib.request, time
names = ["中山陵","明孝陵","夫子庙","南京博物院","南京总统府","侵华日军南京大屠杀遇难同胞纪念馆","美龄宫","老门东","玄武湖","鸡鸣寺","中华门","大报恩寺","牛首山","栖霞山","先锋书店 五台山","颐和路","阅江楼","南京眼"]
UA="NanjingTravelMapBuilder/1.0 (local experiment)"
out={}
for n in names:
    q=n if ("南京" in n or n in ("中山陵","玄武湖","阅江楼")) else n+" 南京"
    url="https://nominatim.openstreetmap.org/search?"+urllib.parse.urlencode({"q":q,"format":"json","limit":"3","addressdetails":"1","accept-language":"zh"})
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA})
        with urllib.request.urlopen(req,timeout=30) as f:
            d=json.load(f)
        out[n]=[{"name":x.get("display_name"),"lat":x.get("lat"),"lon":x.get("lon"),"type":x.get("type"),"class":x.get("class")} for x in d]
        print(n, "->", out[n][0]["name"] if out[n] else "NONE", out[n][0]["lat"] if out[n] else "", out[n][0]["lon"] if out[n] else "",flush=True)
    except Exception as e:
        print("ERR",n,e,flush=True); out[n]=[]
    time.sleep(1.3)
json.dump(out,open("nanjing-3d-tour/build/data/nominatim.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
