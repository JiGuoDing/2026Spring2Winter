
# ---------- part1 map materials ----------
p1=open("nanjing-3d-tour/build/app.part1.js",encoding="utf-8").read()
old_side="""      const sideMat = new THREE.MeshStandardMaterial({
        color: c.clone().multiplyScalar(0.68), roughness: 0.95, metalness: 0.04
      });"""
new_side="""      const sideMat = new THREE.MeshBasicMaterial({
        color: 0x12394d, transparent: true, opacity: 0.62
      });"""
if old_side not in p1: raise SystemExit("sideMat missing")
p1=p1.replace(old_side,new_side,1)
# add base edge line after the top edge line creation (use edgePts block end)
old_base="""      const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(edgePts), new THREE.LineBasicMaterial({
        color: name === '玄武区' || name === '秦淮区' ? 0x5b9ab8 : 0x437c96,
        transparent: true, opacity: 0.52
      }));
      edge.renderOrder = 1;
      mapRoot.add(edge);"""
new_base="""      const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(edgePts), new THREE.LineBasicMaterial({
        color: name === '玄武区' || name === '秦淮区' ? 0x5b9ab8 : 0x437c96,
        transparent: true, opacity: 0.52
      }));
      edge.renderOrder = 1;
      mapRoot.add(edge);
      const basePts = pts.map(p => new THREE.Vector3(p.x, 0.04, p.z));
      const baseEdge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(basePts), new THREE.LineBasicMaterial({
        color: 0x2e6f86, transparent: true, opacity: 0.4
      }));
      baseEdge.renderOrder = 1;
      mapRoot.add(baseEdge);"""
if old_base not in p1: raise SystemExit("edge block missing")
p1=p1.replace(old_base,new_base,1)
# wall color
p1=p1.replace("makeRibbon(wall, 0.11, 0x8a6435, 0.56, 1.23, false);","makeRibbon(wall, 0.16, 0xd1a45b, 0.72, 1.27, false);",1)
p1=p1.replace("color: 0xf4c56a, dashSize: 0.46, gapSize: 0.32, transparent: true, opacity: 0.46","color: 0xffd98a, dashSize: 0.46, gapSize: 0.32, transparent: true, opacity: 0.72",1)
p1=p1.replace("color: 0xa37a3d, emissive: 0x6b4314, emissiveIntensity: 0.8","color: 0xc79a4e, emissive: 0x9c6a20, emissiveIntensity: 1.0",1)
# roads -> ribbons
old_roads_block="""  const mat = new THREE.LineBasicMaterial({ color: 0x4b7f9b, transparent: true, opacity: 0.5 });
  roads.forEach(r => {
    const pts = r.map(p => {
      const w = project(p[0], p[1], 0);
      return new THREE.Vector3(w.x, 1.21, w.z);
    });
    mapRoot.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), mat));
  });"""
new_roads_block="""  roads.forEach(r => {
    makeRibbon(r, 0.065, 0x3a6982, 0.4, 1.2, false);
  });"""
if old_roads_block not in p1: raise SystemExit("roads block missing")
p1=p1.replace(old_roads_block,new_roads_block,1)
# water label and area label CSS later; JS no
open("nanjing-3d-tour/build/app.part1.js","w",encoding="utf-8").write(p1)
print("map materials patched")

# ---------- template: CSS labels, index reorder ----------
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
t=t.replace(".area-label{position:absolute;left:0;top:0;pointer-events:none;font-size:9px;letter-spacing:.24em;color:rgba(157,184,210,.6);",".area-label{position:absolute;left:0;top:0;pointer-events:none;font-size:10px;letter-spacing:.2em;color:rgba(170,198,222,.72);")
t=t.replace(".water-label{position:absolute;left:0;top:0;pointer-events:none;font-family:var(--serif);font-size:11px;letter-spacing:.32em;color:rgba(107,214,209,.62);",".water-label{position:absolute;left:0;top:0;pointer-events:none;font-family:var(--serif);font-size:12px;letter-spacing:.3em;color:rgba(120,225,215,.78);")
# move index block after ov-actions
idx_block="""        <div class="section-head"><span>18 站索引</span><em>ALL STOPS</em></div>
        <div class="stop-index" id="ovIndex"></div>"""
if idx_block not in t: raise SystemExit("index block missing")
t=t.replace(idx_block,"",1)
anchor="""        <div class="ov-actions">
          <button class="primary-btn" id="startTourBtn"><span>开始 3D 导览</span><i>→</i></button>
          <button class="ghost-btn" id="openCreditsBtn">数据与图片来源</button>
        </div>
        <div class="ov-foot">"""
if anchor not in t: raise SystemExit("ov actions anchor missing")
t=t.replace(anchor,"""        <div class="ov-actions">
          <button class="primary-btn" id="startTourBtn"><span>开始 3D 导览</span><i>→</i></button>
          <button class="ghost-btn" id="openCreditsBtn">数据与图片来源</button>
        </div>
        <div class="section-head"><span>18 站索引</span><em>ALL STOPS</em></div>
        <div class="stop-index" id="ovIndex"></div>
        <div class="ov-foot">""",1)
open(p,"w",encoding="utf-8").write(t)
print("template labels/index patched")
