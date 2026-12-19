
import json, os, base64
root="nanjing-3d-tour"
tpl=open(f"{root}/build/template.html",encoding="utf-8").read()
app=open(f"{root}/build/app.js",encoding="utf-8").read()
three=open(f"{root}/build/vendor/three.min.js",encoding="utf-8").read()
pois=open(f"{root}/build/data/pois.json",encoding="utf-8").read()
districts=open(f"{root}/build/data/nanjing-districts.json",encoding="utf-8").read()
noise=base64.b64encode(open(f"{root}/build/assets/noise.png","rb").read()).decode("ascii")
photos={}
for p in json.loads(pois)["pois"]:
    fn=f"{root}/build/photos/final/{p['id']}.jpg"
    b=open(fn,"rb").read()
    photos[p["id"]]="data:image/jpeg;base64,"+base64.b64encode(b).decode("ascii")
    print(p["id"], len(b)//1024, "KB")
def safe(s): return s.replace("</script>","<\\/script>")
photo_json=json.dumps(photos,ensure_ascii=False,separators=(",",":"))
app=app.replace("__POI_DATA__", safe(pois))
app=app.replace("__DISTRICT_DATA__", safe(districts))
app=app.replace("__PHOTO_DATA__", safe(photo_json))
tpl=tpl.replace("__NOISE__", noise)
scripts="<script>"+three+"</script>\n<script>"+app+"</script>"
tpl=tpl.replace("<!--THREE_SCRIPT-->\n<!--APP_SCRIPT-->", scripts)
if "<!--THREE_SCRIPT-->" in tpl or "__POI_DATA__" in tpl or "__NOISE__" in tpl:
    raise SystemExit("unresolved placeholder")
out=f"{root}/南京3D旅行地图.html"
open(out,"w",encoding="utf-8").write(tpl)
open(f"{root}/index.html","w",encoding="utf-8").write(tpl)
print("OUT", out, len(tpl.encode("utf-8"))//1024, "KB")
