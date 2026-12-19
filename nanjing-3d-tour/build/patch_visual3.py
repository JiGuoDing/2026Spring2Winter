
# part1
p1=open("nanjing-3d-tour/build/app.part1.js",encoding="utf-8").read()
p1=p1.replace("color, transparent: true, opacity: 0.5, side: THREE.DoubleSide,\n      blending: THREE.AdditiveBlending, depthWrite: false","color, transparent: true, opacity: 0.5, side: THREE.DoubleSide,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false")
p1=p1.replace("color, transparent: true, opacity: 0.48, blending: THREE.AdditiveBlending, depthWrite: false","color, transparent: true, opacity: 0.48, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false")
p1=p1.replace("map: beamTex, color, transparent: true, opacity: 0.1,\n      blending: THREE.AdditiveBlending, depthWrite: false","map: beamTex, color, transparent: true, opacity: 0.1,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false")
p1=p1.replace("color, transparent: true, opacity: 0.35, side: THREE.DoubleSide,\n      blending: THREE.AdditiveBlending, depthWrite: false","color, transparent: true, opacity: 0.35, side: THREE.DoubleSide,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false")
p1=p1.replace("map: glowTex, color, transparent: true, opacity: 0.35,\n      blending: THREE.AdditiveBlending, depthWrite: false","map: glowTex, color, transparent: true, opacity: 0.35,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false")
p1=p1.replace("renderer.toneMappingExposure = 0.9;","renderer.toneMappingExposure = 0.86;")
p1=p1.replace("const hemi = new THREE.HemisphereLight(0x9dc8ff, 0x07101c, 0.34);","const hemi = new THREE.HemisphereLight(0x9dc8ff, 0x07101c, 0.24);")
p1=p1.replace("const key = new THREE.DirectionalLight(0xffe1b0, 0.7);","const key = new THREE.DirectionalLight(0xffe1b0, 0.55);")
p1=p1.replace("const rim = new THREE.DirectionalLight(0x4a8fe0, 0.34);","const rim = new THREE.DirectionalLight(0x4a8fe0, 0.28);")
p1=p1.replace("const fill = new THREE.AmbientLight(0x223b59, 0.26);","const fill = new THREE.AmbientLight(0x223b59, 0.18);")
p1=p1.replace("'玄武区': 0x102033, '秦淮区': 0x12253a, '鼓楼区': 0x0f1d2f, '建邺区': 0x0c1929,\n  '雨花台区': 0x0d1b2c, '栖霞区': 0x0a1625, '江宁区': 0x091421, '浦口区': 0x0a1624,\n  '六合区': 0x08121f, '溧水区': 0x07101b, '高淳区': 0x07101b","'玄武区': 0x0c1b2c, '秦淮区': 0x0e2033, '鼓楼区': 0x0b1828, '建邺区': 0x091624,\n  '雨花台区': 0x0a1726, '栖霞区': 0x081421, '江宁区': 0x07121d, '浦口区': 0x081420,\n  '六合区': 0x06101b, '溧水区': 0x060f19, '高淳区': 0x060f19")
p1=p1.replace("color: name === '玄武区' || name === '秦淮区' ? 0x5b9ab8 : 0x437c96,\n        transparent: true, opacity: 0.4","color: name === '玄武区' || name === '秦淮区' ? 0x5b9ab8 : 0x437c96,\n        transparent: true, opacity: 0.52")
p1=p1.replace("makeRibbon(yangtze, 1.55, 0x083b4f, 0.78, 1.13, true);","makeRibbon(yangtze, 1.55, 0x073546, 0.68, 1.13, true);")
p1=p1.replace("makeRibbon(jiajiang, 0.34, 0x0a4a5e, 0.62, 1.135, false);","makeRibbon(jiajiang, 0.34, 0x084050, 0.55, 1.135, false);")
p1=p1.replace("makeRibbon(qinhuai, 0.11, 0x217a84, 0.72, 1.17, false);","makeRibbon(qinhuai, 0.11, 0x1b6b75, 0.62, 1.17, false);")
p1=p1.replace("color: 0x0a4558, transparent: true, opacity: 0.76","color: 0x073a4c, transparent: true, opacity: 0.7")
p1=p1.replace("const mat = new THREE.LineBasicMaterial({ color: 0x3b6a85, transparent: true, opacity: 0.28 });","const mat = new THREE.LineBasicMaterial({ color: 0x3b6a85, transparent: true, opacity: 0.38 });")
old="""    pin.labelEl = el;
    poiLabelsEl.appendChild(el);
  });"""
new="""    pin.labelEl = el;
    poiLabelsEl.appendChild(el);
    pin.labelWidth = el.offsetWidth || (pin.poi.name.length * 11 + 44);
  });"""
if old not in p1: raise SystemExit("label append block missing")
p1=p1.replace(old,new,1)
open("nanjing-3d-tour/build/app.part1.js","w",encoding="utf-8").write(p1)

# part2
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
p2=p2.replace("cameraGoal.target.set(p.x, 2.25, p.z);","cameraGoal.target.set(p.x, 3.2, p.z);",1)
p2=p2.replace("memorial: [62, -42], baoen: [86, 54]","memorial: [86, -78], baoen: [86, 54]",1)
old_loop="""  pins.forEach(pin => {
    if (!pin.labelEl) return;
    const anchor = pin.labelAnchor;
    const proj = projectLabel(anchor, w, h, 0);
    if (!proj) {"""
new_loop="""  const showAllLabels = cameraState.dist <= 40;
  pins.forEach(pin => {
    if (!pin.labelEl) return;
    const active = pin.poi.id === activeId;
    const allow = showAllLabels || pin.poi.tier === 'S' || active;
    if (!allow) {
      if (pin.labelVisible !== false) {
        pin.labelVisible = false;
        pin.labelEl.classList.add('is-hidden');
      }
      if (pin.leaderEl) pin.leaderEl.setAttribute('visibility', 'hidden');
      return;
    }
    const anchor = pin.labelAnchor;
    const proj = projectLabel(anchor, w, h, 0);
    if (!proj && !active) {"""
if old_loop not in p2: raise SystemExit("label loop start missing")
p2=p2.replace(old_loop,new_loop,1)
old_xy="""    const x = proj.x + (pin.offsetX || 0);
    const y = proj.y + (pin.offsetY || -7);
    pin.labelEl.style.transform = 'translate(-50%,-100%) translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';"""
new_xy="""    const x = proj.x + (pin.offsetX || 0);
    const y = proj.y + (pin.offsetY || -7);
    const lw = pin.labelWidth || 96, lh = 26;
    const labelLeft = x - lw / 2, labelRight = x + lw / 2, labelTop = y - lh, labelBottom = y;
    const outside = labelLeft < 2 || labelRight > w - 2 || labelTop < 2 || labelBottom > h - 2;
    const underHud = labelRight > 0 && labelLeft < 300 && labelBottom < 152;
    const underLegend = labelRight > 12 && labelLeft < 284 && labelTop < 392 && labelBottom > 178;
    if (!active && (outside || underHud || underLegend)) {
      if (pin.labelVisible !== false) {
        pin.labelVisible = false;
        pin.labelEl.classList.add('is-hidden');
      }
      if (pin.leaderEl) pin.leaderEl.setAttribute('visibility', 'hidden');
      return;
    }
    pin.labelEl.style.transform = 'translate(-50%,-100%) translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';"""
if old_xy not in p2: raise SystemExit("xy block missing")
p2=p2.replace(old_xy,new_xy,1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)
print("visual3 patched")
