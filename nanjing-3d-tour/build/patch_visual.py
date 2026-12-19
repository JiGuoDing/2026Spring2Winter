
import re
# ---------- part1 ----------
p1=open("nanjing-3d-tour/build/app.part1.js",encoding="utf-8").read()
p1=p1.replace("let scene, camera, renderer, mapRoot, pinRoot;", "let scene, camera, renderer, mapRoot, pinRoot, mapArea;")
p1=p1.replace("const cameraState = { target: new THREE.Vector3(0, 2, 0), dist: 76, theta: 0.52, phi: 1.02 };", "const cameraState = { target: new THREE.Vector3(0, 2.1, 0), dist: 70, theta: 0.46, phi: 0.93 };")
p1=p1.replace("const cameraGoal = { target: new THREE.Vector3(0, 2, 0), dist: 63, theta: 0.52, phi: 1.02 };", "const cameraGoal = { target: new THREE.Vector3(0, 2.1, 0), dist: 56, theta: 0.46, phi: 0.93 };")
p1=p1.replace("'玄武区': 0x1b2e4a, '秦淮区': 0x1e3352, '鼓楼区': 0x192c46, '建邺区': 0x15253d,\n  '雨花台区': 0x172944, '栖霞区': 0x122033, '江宁区': 0x101e32, '浦口区': 0x132134,\n  '六合区': 0x0e1929, '溧水区': 0x0b1525, '高淳区': 0x0b1525",
"'玄武区': 0x102033, '秦淮区': 0x12253a, '鼓楼区': 0x0f1d2f, '建邺区': 0x0c1929,\n  '雨花台区': 0x0d1b2c, '栖霞区': 0x0a1625, '江宁区': 0x091421, '浦口区': 0x0a1624,\n  '六合区': 0x08121f, '溧水区': 0x07101b, '高淳区': 0x07101b")
p1=p1.replace("  stage = document.getElementById('stage');\n  canvas = document.getElementById('gl');", "  stage = document.getElementById('stage');\n  mapArea = document.getElementById('mapArea');\n  canvas = document.getElementById('gl');")
p1=p1.replace("renderer.setSize(stage.clientWidth, stage.clientHeight, false);", "renderer.setSize(mapArea.clientWidth, mapArea.clientHeight, false);")
p1=p1.replace("renderer.toneMappingExposure = 1.04;", "renderer.toneMappingExposure = 0.9;")
p1=p1.replace("camera = new THREE.PerspectiveCamera(42, stage.clientWidth / Math.max(1, stage.clientHeight), 0.1, 600);", "camera = new THREE.PerspectiveCamera(42, mapArea.clientWidth / Math.max(1, mapArea.clientHeight), 0.1, 600);")
p1=p1.replace("scene.fog = new THREE.FogExp2(0x060912, 0.0034);", "scene.fog = new THREE.FogExp2(0x060912, 0.0028);")
p1=p1.replace("const hemi = new THREE.HemisphereLight(0x9dc8ff, 0x07101c, 0.72);", "const hemi = new THREE.HemisphereLight(0x9dc8ff, 0x07101c, 0.34);")
p1=p1.replace("const key = new THREE.DirectionalLight(0xffe1b0, 1.15);", "const key = new THREE.DirectionalLight(0xffe1b0, 0.7);")
p1=p1.replace("const rim = new THREE.DirectionalLight(0x4a8fe0, 0.62);", "const rim = new THREE.DirectionalLight(0x4a8fe0, 0.34);")
p1=p1.replace("const fill = new THREE.AmbientLight(0x223b59, 0.55);", "const fill = new THREE.AmbientLight(0x223b59, 0.26);")
p1=p1.replace("color: 0x1e6675, transparent: true, opacity: 0.32,", "color: 0x1e6675, transparent: true, opacity: 0.18,")
p1=p1.replace("color: 0x754a26, transparent: true, opacity: 0.16,", "color: 0x754a26, transparent: true, opacity: 0.07,")
p1=p1.replace("color: c, roughness: 0.76, metalness: 0.18,\n        emissive: new THREE.Color(0x0a1b2c), emissiveIntensity: 0.7", "color: c, roughness: 0.87, metalness: 0.1,\n        emissive: new THREE.Color(0x030d17), emissiveIntensity: 0.45")
p1=p1.replace("color: c.clone().multiplyScalar(0.42), roughness: 0.92, metalness: 0.08", "color: c.clone().multiplyScalar(0.5), roughness: 0.95, metalness: 0.04")
p1=p1.replace("color: name === '玄武区' || name === '秦淮区' ? 0x7db4ce : 0x5c94ae,\n        transparent: true, opacity: 0.3", "color: name === '玄武区' || name === '秦淮区' ? 0x5b9ab8 : 0x437c96,\n        transparent: true, opacity: 0.4")
p1=p1.replace("makeRibbon(yangtze, 1.55, 0x0d4f68, 0.92, 1.13, true);", "makeRibbon(yangtze, 1.55, 0x083b4f, 0.78, 1.13, true);")
p1=p1.replace("makeRibbon(jiajiang, 0.34, 0x0e5a72, 0.72, 1.135, false);", "makeRibbon(jiajiang, 0.34, 0x0a4a5e, 0.62, 1.135, false);")
p1=p1.replace("makeRibbon(qinhuai, 0.11, 0x2d8b95, 0.82, 1.17, false);", "makeRibbon(qinhuai, 0.11, 0x217a84, 0.72, 1.17, false);")
p1=p1.replace("color: 0x0d566b, transparent: true, opacity: 0.9", "color: 0x0a4558, transparent: true, opacity: 0.76")
p1=p1.replace("map: glowTex, color: 0x2aafb5, transparent: true, opacity: 0.16,", "map: glowTex, color: 0x2aafb5, transparent: true, opacity: 0.1,")
# pins bigger
p1=p1.replace("new THREE.RingGeometry(0.36, 0.52, 40)", "new THREE.RingGeometry(0.42, 0.6, 40)")
p1=p1.replace("new THREE.OctahedronGeometry(poi.tier === 'S' ? 0.29 : poi.tier === 'A' ? 0.25 : 0.22, 0)", "new THREE.OctahedronGeometry(poi.tier === 'S' ? 0.34 : poi.tier === 'A' ? 0.3 : 0.26, 0)")
p1=p1.replace("poi.tier === 'S' ? 1.5 : 1.05, h + 0.8", "poi.tier === 'S' ? 1.7 : 1.2, h + 0.8")
p1=p1.replace("const baseHalo = poi.tier === 'S' ? 1.65 : poi.tier === 'A' ? 1.35 : 1.1;", "const baseHalo = poi.tier === 'S' ? 2.0 : poi.tier === 'A' ? 1.6 : 1.35;")
p1=p1.replace("new THREE.CylinderGeometry(0.022, 0.022, h, 6, 1, true)", "new THREE.CylinderGeometry(0.026, 0.026, h, 6, 1, true)")
open("nanjing-3d-tour/build/app.part1.js","w",encoding="utf-8").write(p1)

# ---------- part2 ----------
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
p2=p2.replace("const w = stage.clientWidth, h = stage.clientHeight;", "const w = mapArea.clientWidth, h = mapArea.clientHeight;")
p2=p2.replace("cameraGoal.dist = poi.tier === 'S' ? 19.4 : poi.tier === 'A' ? 18.8 : 20.2;", "cameraGoal.dist = poi.tier === 'S' ? 18.8 : poi.tier === 'A' ? 18.2 : 19.6;")
p2=p2.replace("cameraGoal.phi = 1.01;", "cameraGoal.phi = 0.96;")
# more separation offsets
old_offsets="""const labelOffsets = {
  mingxiaoling: [-48, 8], meiling: [44, 2], museum: [48, -6], presidential: [-44, 6],
  jiming: [40, -6], xuanwu: [-36, -2], yihe: [-34, 4], avantgarde: [34, 6],
  yuejiang: [-30, 4], eye: [-40, 8], memorial: [42, 8], baoen: [40, 10],
  zhonghua: [-44, 10], laomendong: [38, 16], fuzimiao: [-34, 12], niushou: [34, -4], qixia: [0, -8]
};"""
new_offsets="""const labelOffsets = {
  mingxiaoling: [-86, -38], meiling: [74, 18], museum: [82, 34], presidential: [-92, 20],
  jiming: [76, -54], xuanwu: [-88, -78], yihe: [-112, -10], avantgarde: [58, -72],
  yuejiang: [-96, 10], eye: [-72, 38], memorial: [62, -42], baoen: [86, 54],
  zhonghua: [-94, -18], laomendong: [64, 66], fuzimiao: [-82, 48], niushou: [64, -8], qixia: [0, -22]
};"""
if old_offsets not in p2: raise SystemExit("offsets not found")
p2=p2.replace(old_offsets,new_offsets,1)
# add leader line creation at end of buildLabels
old_end="""    pin.labelEl = el;
    poiLabelsEl.appendChild(el);
  });
}"""
new_end="""    pin.labelEl = el;
    poiLabelsEl.appendChild(el);
  });

  const svg = document.getElementById('leaderLayer');
  if (svg) {
    svg.setAttribute('viewBox', '0 0 ' + mapArea.clientWidth + ' ' + mapArea.clientHeight);
    pins.forEach(pin => {
      const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
      line.setAttribute('stroke', pin.poi.tier === 'S' ? 'rgba(244,197,106,.5)' : pin.poi.tier === 'A' ? 'rgba(255,123,114,.46)' : 'rgba(95,227,210,.4)');
      line.setAttribute('stroke-width', '1');
      line.setAttribute('stroke-dasharray', '2 4');
      line.setAttribute('visibility', 'hidden');
      svg.appendChild(line);
      pin.leaderEl = line;
    });
  }
}"""
if old_end not in p2: raise SystemExit("buildLabels end not found")
p2=p2.replace(old_end,new_end,1)
# update updateLabels to draw leaders
old_poi="""    const x = proj.x + (pin.offsetX || 0);
    const y = proj.y + (pin.offsetY || -7);
    pin.labelEl.style.transform = 'translate(-50%,-100%) translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';
    if (pin.labelVisible !== true) {
      pin.labelVisible = true;
      pin.labelEl.classList.remove('is-hidden');
    }"""
new_poi="""    const x = proj.x + (pin.offsetX || 0);
    const y = proj.y + (pin.offsetY || -7);
    pin.labelEl.style.transform = 'translate(-50%,-100%) translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';
    if (pin.labelVisible !== true) {
      pin.labelVisible = true;
      pin.labelEl.classList.remove('is-hidden');
    }
    if (pin.leaderEl) {
      const dist = Math.hypot(x - proj.x, y - proj.y);
      if (dist > 16) {
        pin.leaderEl.setAttribute('x1', proj.x.toFixed(1));
        pin.leaderEl.setAttribute('y1', proj.y.toFixed(1));
        pin.leaderEl.setAttribute('x2', x.toFixed(1));
        pin.leaderEl.setAttribute('y2', (y - 12).toFixed(1));
        pin.leaderEl.setAttribute('visibility', 'visible');
      } else {
        pin.leaderEl.setAttribute('visibility', 'hidden');
      }
    }"""
if old_poi not in p2: raise SystemExit("poi label block not found")
p2=p2.replace(old_poi,new_poi,1)
# hide leader when label hidden
old_hide="""      if (pin.labelVisible !== false) {
        pin.labelVisible = false;
        pin.labelEl.classList.add('is-hidden');
      }
      return;"""
new_hide="""      if (pin.labelVisible !== false) {
        pin.labelVisible = false;
        pin.labelEl.classList.add('is-hidden');
      }
      if (pin.leaderEl) pin.leaderEl.setAttribute('visibility', 'hidden');
      return;"""
p2=p2.replace(old_hide,new_hide,1)
# add leader svg resize function
p2=p2.replace("function updateLabels() {", "function resizeLeaderLayer() {\n  const svg = document.getElementById('leaderLayer');\n  if (svg && mapArea) svg.setAttribute('viewBox', '0 0 ' + mapArea.clientWidth + ' ' + mapArea.clientHeight);\n}\n\nfunction updateLabels() {")
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)

# ---------- part3 ----------
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
p3=p3.replace("['stage','loading','sidebar'", "['stage','mapArea','loading','sidebar'")
p3=p3.replace("cameraGoal.dist = 63;", "cameraGoal.dist = 56;")
p3=p3.replace("cameraGoal.phi = 1.02;", "cameraGoal.phi = 0.93;")
p3=p3.replace("cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.52);", "cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);")
p3=p3.replace("const k = cameraGoal.dist / Math.max(480, stage.clientHeight) * 1.35;", "const k = cameraGoal.dist / Math.max(480, mapArea.clientHeight) * 1.35;")
p3=p3.replace("  const w = stage.clientWidth, h = stage.clientHeight;", "  const w = mapArea.clientWidth, h = mapArea.clientHeight;")
p3=p3.replace("  renderer.setSize(w, h, false);\n  camera.aspect = w / h;\n  camera.updateProjectionMatrix();", "  renderer.setSize(w, h, false);\n  camera.aspect = w / h;\n  camera.updateProjectionMatrix();\n  resizeLeaderLayer();")
p3=p3.replace("    const ro = new ResizeObserver(onResize);\n    ro.observe(stage);", "    const ro = new ResizeObserver(onResize);\n    ro.observe(mapArea);")
p3=p3.replace("function openSidebar() {\n  body.classList.remove('side-collapsed');\n}", "function openSidebar() {\n  body.classList.remove('side-collapsed');\n  if (renderer) resize();\n}")
p3=p3.replace("function collapseSidebar() {\n  body.classList.add('side-collapsed');\n}", "function collapseSidebar() {\n  body.classList.add('side-collapsed');\n  if (renderer) resize();\n}")
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
print("js patched")
