
import xml.etree.ElementTree as ET
def load(k):
    t=ET.parse(f"nanjing-3d-tour/build/data/osm-{k}.xml"); r=t.getroot()
    nodes={n.attrib["id"]:(float(n.attrib["lat"]),float(n.attrib["lon"])) for n in r.findall("node")}
    ways=[]
    for w in r.findall("way"):
        tags={x.attrib["k"]:x.attrib["v"] for x in w.findall("tag")}
        pts=[nodes[nd.attrib["ref"]] for nd in w.findall("nd") if nd.attrib["ref"] in nodes]
        if pts:
            lat=sum(p[0] for p in pts)/len(pts); lon=sum(p[1] for p in pts)/len(pts)
        else: lat=lon=None
        ways.append((w.attrib.get("id"),tags,lat,lon,len(pts)))
    return ways
for k,pat in [("yuejiang",["阅江楼"]),("baoen",["大报恩寺"])]:
    print("==",k)
    for wid,tags,lat,lon,n in load(k):
        nm=tags.get("name","")
        if any(p in nm for p in pat):
            print(wid,nm,lat,lon,n,tags.get("building"),tags.get("tourism"),tags.get("man_made"))
print("== eye bridges")
ways=load("eye")
for wid,tags,lat,lon,n in ways:
    if tags.get("man_made")=="bridge" or "桥" in tags.get("name","") or tags.get("bridge"):
        print(wid,tags.get("name"),lat,lon,n,tags.get("man_made"),tags.get("bridge"))
