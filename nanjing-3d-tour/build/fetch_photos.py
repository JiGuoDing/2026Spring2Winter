
import json, urllib.parse, urllib.request, os, time
pois = [
 ("zhongshan","中山陵", ["Sun Yat-sen Mausoleum","中山陵"]),
 ("mingxiaoling","明孝陵·石象路", ["Ming Xiaoling Mausoleum","Sacred Way Ming Xiaoling","明孝陵 石象路"]),
 ("fuzimiao","夫子庙·秦淮河", ["Qinhuai River Nanjing","Confucius Temple Nanjing","夫子庙 秦淮"]),
 ("museum","南京博物院", ["Nanjing Museum","南京博物院"]),
 ("presidential","总统府", ["Presidential Palace Nanjing","总统府 南京"]),
 ("memorial","侵华日军南京大屠杀遇难同胞纪念馆", ["Nanjing Massacre Memorial Hall","Memorial Hall Victims Nanjing Massacre"]),
 ("meiling","美龄宫", ["Meiling Palace Nanjing","美龄宫"]),
 ("laomendong","老门东", ["Laomendong Nanjing","老门东"]),
 ("xuanwu","玄武湖", ["Xuanwu Lake Nanjing","玄武湖"]),
 ("jiming","鸡鸣寺", ["Jiming Temple Nanjing","鸡鸣寺"]),
 ("zhonghua","中华门瓮城", ["Zhonghua Gate Nanjing","中华门 南京"]),
 ("baoen","大报恩寺遗址", ["Porcelain Tower Nanjing","Grand Baoen Temple Nanjing","大报恩寺"]),
 ("niushou","牛首山·佛顶宫", ["Niushoushan","Foding Palace","牛首山 佛顶宫"]),
 ("qixia","栖霞山", ["Qixia Mountain Nanjing","栖霞山"]),
 ("avantgarde","先锋书店", ["Librairie Avant-Garde","先锋书店"]),
 ("yihe","颐和路", ["Yihe Road Nanjing","颐和路"]),
 ("yuejiang","阅江楼", ["Yuejiang Tower Nanjing","阅江楼 南京"]),
 ("eye","南京眼", ["Nanjing Eye Bridge","南京眼 青奥"]),
]
UA = "NanjingTravelMapBuilder/1.0 (contact: local experiment)"
def api(params):
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as f:
        return json.load(f)
out = {}
for key, name, queries in pois:
    cands = []
    for q in queries:
        params = {"action":"query","format":"json","generator":"search","gsrsearch":q,"gsrnamespace":"6","gsrlimit":"14","prop":"imageinfo","iiprop":"url|size|mime|extmetadata","iiurlwidth":"1400"}
        try:
            data = api(params)
        except Exception as e:
            print("ERR", key, q, e); continue
        pages = (data.get("query") or {}).get("pages") or {}
        for p in pages.values():
            title = p.get("title","")
            ii = (p.get("imageinfo") or [{}])[0]
            if not ii: continue
            meta = ii.get("extmetadata") or {}
            def v(k):
                return (meta.get(k) or {}).get("value","")
            item = {
                "title": title,
                "w": ii.get("width"), "h": ii.get("height"),
                "mime": ii.get("mime"),
                "thumb": ii.get("thumburl"),
                "desc_url": ii.get("descriptionurl"),
                "artist": v("Artist"), "license": v("LicenseShortName"),
                "desc": v("ImageDescription")[:300],
                "q": q
            }
            cands.append(item)
        time.sleep(0.4)
    # dedupe and filter
    seen=set(); filt=[]
    bad = ("map","diagram","plan","logo","seal","locator","chart","coin","stamp","drawing","sketch","poster","cover","signature")
    for c in cands:
        if c["title"] in seen: continue
        seen.add(c["title"])
        if not c["thumb"]: continue
        if (c["w"] or 0) < 1000: continue
        if c["mime"] not in ("image/jpeg","image/png"): continue
        low = c["title"].lower()
        if any(b in low for b in bad): continue
        filt.append(c)
    out[key] = {"name":name, "queries":queries, "candidates":filt}
    print(key, len(filt))
with open("nanjing-3d-tour/build/data/photo-candidates.json","w",encoding="utf-8") as f:
    json.dump(out,f,ensure_ascii=False,indent=1)
