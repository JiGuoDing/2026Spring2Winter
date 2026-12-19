
import json, urllib.parse, urllib.request, os, time, random
with open("nanjing-3d-tour/build/data/photo-candidates.json",encoding="utf-8") as f:
    out = json.load(f)
pois = [
 ("presidential","总统府", ["Presidential Palace Nanjing"]),
 ("memorial","侵华日军南京大屠杀遇难同胞纪念馆", ["Nanjing Massacre Memorial Hall"]),
 ("meiling","美龄宫", ["Meiling Palace Nanjing"]),
 ("laomendong","老门东", ["Laomendong Nanjing"]),
 ("xuanwu","玄武湖", ["Xuanwu Lake Nanjing"]),
 ("jiming","鸡鸣寺", ["Jiming Temple Nanjing"]),
 ("zhonghua","中华门瓮城", ["Zhonghua Gate Nanjing"]),
 ("baoen","大报恩寺遗址", ["Porcelain Tower Nanjing"]),
 ("niushou","牛首山·佛顶宫", ["Niushoushan Nanjing"]),
 ("qixia","栖霞山", ["Qixia Mountain Nanjing"]),
 ("avantgarde","先锋书店", ["Librairie Avant-Garde Nanjing"]),
 ("yihe","颐和路", ["Yihe Road Nanjing"]),
 ("yuejiang","阅江楼", ["Yuejiang Tower Nanjing"]),
 ("eye","南京眼", ["Nanjing Eye Bridge"]),
]
UA = "NanjingTravelMapBuilder/1.0 (local experiment; contact: user)"
def api(params):
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as f:
        return json.load(f)
for i,(key,name,queries) in enumerate(pois):
    if key in out and out[key].get("candidates"): continue
    cands=[]
    for q in queries:
        params = {"action":"query","format":"json","generator":"search","gsrsearch":q,"gsrnamespace":"6","gsrlimit":"16","prop":"imageinfo","iiprop":"url|size|mime|extmetadata","iiurlwidth":"1400"}
        for attempt in range(3):
            try:
                data = api(params); break
            except Exception as e:
                print("ERR",key,q,attempt,e); time.sleep(25+attempt*15); data=None
        if not data: continue
        pages = (data.get("query") or {}).get("pages") or {}
        for p in pages.values():
            title=p.get("title",""); ii=(p.get("imageinfo") or [{}])[0]
            if not ii: continue
            meta=ii.get("extmetadata") or {}
            def v(k): return (meta.get(k) or {}).get("value","")
            cands.append({"title":title,"w":ii.get("width"),"h":ii.get("height"),"mime":ii.get("mime"),
                "thumb":ii.get("thumburl"),"desc_url":ii.get("descriptionurl"),
                "artist":v("Artist"),"license":v("LicenseShortName"),"desc":v("ImageDescription")[:300],"q":q})
        time.sleep(7)
    seen=set(); filt=[]
    bad=("map","diagram","plan","logo","seal","locator","chart","coin","stamp","drawing","sketch","poster","cover","signature")
    for c in cands:
        if c["title"] in seen: continue
        seen.add(c["title"])
        if not c["thumb"] or (c["w"] or 0)<1000 or c["mime"] not in ("image/jpeg","image/png"): continue
        if any(b in c["title"].lower() for b in bad): continue
        filt.append(c)
    out[key]={"name":name,"queries":queries,"candidates":filt}
    print(key,len(filt),flush=True)
    time.sleep(8)
with open("nanjing-3d-tour/build/data/photo-candidates.json","w",encoding="utf-8") as f:
    json.dump(out,f,ensure_ascii=False,indent=1)
