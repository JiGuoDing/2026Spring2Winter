
import urllib.request, xml.etree.ElementTree as ET, time
bboxes = {
 "eye": (118.724,32.000,118.744,32.013),
 "yuejiang": (118.740,32.092,118.754,32.103),
 "baoen": (118.774,32.004,118.787,32.014),
 "yihe": (118.757,32.059,118.769,32.070)
}
UA="NanjingTravelMapBuilder/1.0"
for key,b in bboxes.items():
    url=f"https://api.openstreetmap.org/api/0.6/map?bbox={b[0]},{b[1]},{b[2]},{b[3]}"
    try:
        req=urllib.request.Request(url,headers={"User-Agent":UA})
        data=urllib.request.urlopen(req,timeout=90).read()
        open(f"nanjing-3d-tour/build/data/osm-{key}.xml","wb").write(data)
        t=ET.fromstring(data)
        print("==",key,len(data))
        for n in t.iter():
            if n.tag in ("node","way","relation"):
                tags={x.attrib.get("k"):x.attrib.get("v") for x in n if x.tag=="tag"}
                nm=tags.get("name","")
                if any(s in nm for s in ["南京眼","阅江楼","大报恩寺","颐和路","青年奥林匹克","青奥","Eye","Yuejiang","Porcelain","Yihe"]):
                    print(n.tag, n.attrib.get("lat"), n.attrib.get("lon"), nm, tags.get("tourism"), tags.get("historic"), tags.get("man_made"), tags.get("highway"))
    except Exception as e:
        print("ERR",key,e)
    time.sleep(1)
