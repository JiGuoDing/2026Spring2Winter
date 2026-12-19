
# ---------- part1: leader lines + remove stray waterLabels ----------
p1=open("nanjing-3d-tour/build/app.part1.js",encoding="utf-8").read()
old_end="""    pin.labelEl = el;
    poiLabelsEl.appendChild(el);
  });
}

const waterLabels = [];"""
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
if old_end not in p1: raise SystemExit("part1 buildLabels end not found")
p1=p1.replace(old_end,new_end,1)
open("nanjing-3d-tour/build/app.part1.js","w",encoding="utf-8").write(p1)

# ---------- part2 ----------
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
old="cameraGoal.dist = poi.tier === 'S' ? 19.4 : poi.tier === 'A' ? 18.8 : 20.2;"
if old not in p2: raise SystemExit("focus dist not found")
p2=p2.replace(old,"cameraGoal.dist = poi.tier === 'S' ? 18.8 : poi.tier === 'A' ? 18.2 : 19.6;",1)
p2=p2.replace("cameraGoal.phi = 1.01;","cameraGoal.phi = 0.96;",1)
old_off="""const labelOffsets = {
  mingxiaoling: [-48, 8], meiling: [44, 2], museum: [48, -6], presidential: [-44, 6],
  jiming: [40, -6], xuanwu: [-36, -2], yihe: [-34, 4], avantgarde: [34, 6],
  yuejiang: [-30, 4], eye: [-40, 8], memorial: [42, 8], baoen: [40, 10],
  zhonghua: [-44, 10], laomendong: [38, 16], fuzimiao: [-34, 12], niushou: [34, -4], qixia: [0, -8]
};"""
new_off="""const labelOffsets = {
  mingxiaoling: [-86, -38], meiling: [74, 18], museum: [82, 34], presidential: [-92, 20],
  jiming: [76, -54], xuanwu: [-88, -78], yihe: [-112, -10], avantgarde: [58, -72],
  yuejiang: [-96, 10], eye: [-72, 38], memorial: [62, -42], baoen: [86, 54],
  zhonghua: [-94, -18], laomendong: [64, 66], fuzimiao: [-82, 48], niushou: [64, -8], qixia: [0, -22]
};"""
if old_off not in p2: raise SystemExit("offsets not found")
p2=p2.replace(old_off,new_off,1)
p2=p2.replace("  const w = stage.clientWidth, h = stage.clientHeight;","  const w = mapArea.clientWidth, h = mapArea.clientHeight;",1)
old_null="""    const p = projectLabel(pin.labelEl.userData ? pin.labelEl.userData.anchor : null, w, h, 0);
    // anchor stored separately below
    const anchor = pin.labelAnchor;"""
if old_null not in p2: raise SystemExit("null label line not found")
p2=p2.replace(old_null,"    const anchor = pin.labelAnchor;",1)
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
if old_poi not in p2: raise SystemExit("poi block not found")
p2=p2.replace(old_poi,new_poi,1)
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
if old_hide not in p2: raise SystemExit("hide block not found")
p2=p2.replace(old_hide,new_hide,1)
p2=p2.replace("function updateLabels() {","function resizeLeaderLayer() {\n  const svg = document.getElementById('leaderLayer');\n  if (svg && mapArea) svg.setAttribute('viewBox', '0 0 ' + mapArea.clientWidth + ' ' + mapArea.clientHeight);\n}\n\nfunction updateLabels() {",1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)

# ---------- part3 ----------
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
p3=p3.replace("['stage','loading','sidebar'","['stage','mapArea','loading','sidebar'",1)
p3=p3.replace("cameraGoal.dist = 63;","cameraGoal.dist = 56;",1)
p3=p3.replace("cameraGoal.phi = 1.02;","cameraGoal.phi = 0.93;",1)
p3=p3.replace("cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.52);","cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);",1)
p3=p3.replace("const k = cameraGoal.dist / Math.max(480, stage.clientHeight) * 1.35;","const k = cameraGoal.dist / Math.max(480, mapArea.clientHeight) * 1.35;",1)
p3=p3.replace("  const w = stage.clientWidth, h = stage.clientHeight;","  const w = mapArea.clientWidth, h = mapArea.clientHeight;",1)
p3=p3.replace("  renderer.setSize(w, h, false);\n  camera.aspect = w / h;\n  camera.updateProjectionMatrix();","  renderer.setSize(w, h, false);\n  camera.aspect = w / h;\n  camera.updateProjectionMatrix();\n  resizeLeaderLayer();",1)
p3=p3.replace("    const ro = new ResizeObserver(onResize);\n    ro.observe(stage);","    const ro = new ResizeObserver(onResize);\n    ro.observe(mapArea);",1)
p3=p3.replace("function openSidebar() {\n  body.classList.remove('side-collapsed');\n}","function openSidebar() {\n  body.classList.remove('side-collapsed');\n  if (renderer) resize();\n}",1)
p3=p3.replace("function collapseSidebar() {\n  body.classList.add('side-collapsed');\n}","function collapseSidebar() {\n  body.classList.add('side-collapsed');\n  if (renderer) resize();\n}",1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
print("all patched")
