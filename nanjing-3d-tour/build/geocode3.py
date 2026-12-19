
import json, urllib.parse, urllib.request, time
qs=["Sun Yat-sen Mausoleum, Nanjing","Nanjing Eye, Nanjing","Librairie Avant-Garde, Nanjing","Foding Palace, Nanjing","Yuejiang Tower, Nanjing","Presidential Palace, Nanjing","Memorial Hall of the Victims in Nanjing Massacre","Porcelain Tower, Nanjing"]
UA="NanjingTravelMapBuilder/1.0 (local experiment)"
out={}
for q in qs:
    url="https://nominatim.openstreetmap.org/search?"+urllib.parse.urlencode({"q":q,"format":"json","limit":"3","addressdetails":"1","countrycodes":"cn"})
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA})
        with urllib.request.urlopen(req,timeout=30) as f: d=json.load(f)
        out[q]=[{"name":x.get("display_name"),"lat":x.get("lat"),"lon":x.get("lon"),"type":x.get("type"),"class":x.get("class")} for x in d]
        print(q,"->",(out[q][0]["name"] if out[q] else "NONE"),(out[q][0]["lat"] if out[q] else ""),(out[q][0]["lon"] if out[q] else ""),flush=True)
    except Exception as e:
        print("ERR",q,e,flush=True); out[q]=[]
    time.sleep(1.4)
json.dump(out,open("nanjing-3d-tour/build/data/nominatim3.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
