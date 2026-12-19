
import json, urllib.parse, urllib.request, time
qs=["中山陵 南京","南京总统府 南京","侵华日军南京大屠杀遇难同胞纪念馆 南京","大报恩寺遗址公园 南京","先锋书店 广州路173号 南京","阅江楼 南京 狮子山","南京眼 步行桥 南京","佛顶宫 牛首山 南京","鸡鸣寺 南京","玄武湖 南京","中华门瓮城 南京","颐和路公馆区 南京"]
UA="NanjingTravelMapBuilder/1.0 (local experiment)"
out={}
for q in qs:
    url="https://nominatim.openstreetmap.org/search?"+urllib.parse.urlencode({"q":q,"format":"json","limit":"3","addressdetails":"1","accept-language":"zh"})
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA})
        with urllib.request.urlopen(req,timeout=30) as f: d=json.load(f)
        out[q]=[{"name":x.get("display_name"),"lat":x.get("lat"),"lon":x.get("lon"),"type":x.get("type"),"class":x.get("class")} for x in d]
        print(q,"->",(out[q][0]["name"] if out[q] else "NONE"),(out[q][0]["lat"] if out[q] else ""),(out[q][0]["lon"] if out[q] else ""),flush=True)
    except Exception as e:
        print("ERR",q,e,flush=True); out[q]=[]
    time.sleep(1.3)
json.dump(out,open("nanjing-3d-tour/build/data/nominatim2.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
