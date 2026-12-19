
# part1 geo labels + roads
p1=open("nanjing-3d-tour/build/app.part1.js",encoding="utf-8").read()
old="""  pins.forEach((pin, i) => {
    const el = document.createElement('button');"""
new="""  const geoLabels = [
    { text: '明城墙', lon: 118.757, lat: 32.033, cls: 'heritage' },
    { text: '紫金山', lon: 118.872, lat: 32.083, cls: 'nature' }
  ];
  geoLabels.forEach(g => {
    const el = document.createElement('div');
    el.className = 'area-label ' + g.cls;
    el.textContent = g.text;
    el.userData = { anchor: new THREE.Vector3(project(g.lon, g.lat).x, 1.38, project(g.lon, g.lat).z) };
    areaLabelsEl.appendChild(el);
  });

  pins.forEach((pin, i) => {
    const el = document.createElement('button');"""
if old not in p1: raise SystemExit("buildLabels pins anchor missing")
p1=p1.replace(old,new,1)
p1=p1.replace("makeRibbon(r, 0.065, 0x3a6982, 0.4, 1.2, false);","makeRibbon(r, 0.075, 0x3a6982, 0.5, 1.2, false);",1)
open("nanjing-3d-tour/build/app.part1.js","w",encoding="utf-8").write(p1)

# part2 allow A at overview, area alpha
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
p2=p2.replace("const allow = showAllLabels || pin.poi.tier === 'S' || active;","const allow = showAllLabels || pin.poi.tier === 'S' || pin.poi.tier === 'A' || active;",1)
p2=p2.replace("const areaAlpha = cameraState.dist <= 28 ? 0.55 : clamp((cameraState.dist - 25) / 15, 0.55, 1);","const areaAlpha = cameraState.dist <= 28 ? 0.7 : clamp((cameraState.dist - 25) / 15, 0.7, 1);",1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)

# template css geo labels
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
t=t.replace(".area-label::before{",".area-label.heritage{color:rgba(244,197,106,.8);letter-spacing:.2em}\n.area-label.nature{color:rgba(120,210,170,.7);letter-spacing:.2em}\n.area-label::before{")
open(p,"w",encoding="utf-8").write(t)

# part3 debug goal/advance + index title
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
p3=p3.replace("'<button type=\"button\" class=\"stop-chip tier-' + p.tier + '\" data-stop=\"' + p.id + '\">","'<button type=\"button\" class=\"stop-chip tier-' + p.tier + '\" data-stop=\"' + p.id + '\" title=\"' + p.name + '\">",1)
old="""    snap: () => {
      cameraState.target.copy(cameraGoal.target);
      cameraState.dist = cameraGoal.dist;
      cameraState.theta = cameraGoal.theta;
      cameraState.phi = cameraGoal.phi;
      applyCamera();
    },
    state: () => {"""
new="""    snap: () => {
      cameraState.target.copy(cameraGoal.target);
      cameraState.dist = cameraGoal.dist;
      cameraState.theta = cameraGoal.theta;
      cameraState.phi = cameraGoal.phi;
      applyCamera();
    },
    advance: dt => { tourTick(typeof dt === 'number' ? dt : 1.0); },
    state: () => {"""
if old not in p3: raise SystemExit("debug api missing")
p3=p3.replace(old,new,1)
old_state="""        camera: {
          target: [cameraState.target.x.toFixed(2), cameraState.target.y.toFixed(2), cameraState.target.z.toFixed(2)],
          dist: cameraState.dist.toFixed(2),
          theta: cameraState.theta.toFixed(3),
          phi: cameraState.phi.toFixed(3)
        },"""
new_state="""        camera: {
          target: [cameraState.target.x.toFixed(2), cameraState.target.y.toFixed(2), cameraState.target.z.toFixed(2)],
          dist: cameraState.dist.toFixed(2),
          theta: cameraState.theta.toFixed(3),
          phi: cameraState.phi.toFixed(3)
        },
        goal: {
          target: [cameraGoal.target.x.toFixed(2), cameraGoal.target.y.toFixed(2), cameraGoal.target.z.toFixed(2)],
          dist: cameraGoal.dist.toFixed(2),
          theta: cameraGoal.theta.toFixed(3),
          phi: cameraGoal.phi.toFixed(3)
        },"""
if old_state not in p3: raise SystemExit("state camera block missing")
p3=p3.replace(old_state,new_state,1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
print("patch5 done")
