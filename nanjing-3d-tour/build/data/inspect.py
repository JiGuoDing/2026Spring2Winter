
import json
d=json.load(open("nanjing-3d-tour/build/data/nanjing-districts.json",encoding="utf-8"))
print(d.get("type"), len(d.get("features",[])))
for f in d["features"]:
    p=f["properties"]
    print(p.get("name"), p.get("adcode"), p.get("center"), p.get("centroid"), f["geometry"]["type"], len(str(f["geometry"])))
