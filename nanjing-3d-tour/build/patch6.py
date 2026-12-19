
# part2 focus clamp
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
old="""  const p = project(poi.lon, poi.lat);
  cameraGoal.target.set(p.x, 3.2, p.z);
  if (window.innerWidth < 760) cameraGoal.target.z += 2.2;"""
new="""  const p = project(poi.lon, poi.lat);
  const safeX = Math.max(2, MAP_W / 2 - 8.0);
  const safeZ = Math.max(2, MAP_H / 2 - 7.0);
  cameraGoal.target.set(clamp(p.x, -safeX, safeX), 3.2, clamp(p.z, -safeZ, safeZ));
  if (window.innerWidth < 760) cameraGoal.target.z += 2.2;"""
if old not in p2: raise SystemExit("focus block missing")
p2=p2.replace(old,new,1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)

# part3 no auto-open on tour, mobile default collapsed, activePinPosition
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
p3=p3.replace("  lastDetailId = poi.id;\n  openSidebar();\n  updateTourUI();","  lastDetailId = poi.id;\n  updateTourUI();",1)
old="""  if (opts.noSidebar || (opts.fly && window.innerWidth < 760)) collapseSidebar();
  else openSidebar();"""
new="""  if (opts.fly) {
    if (window.innerWidth < 760) collapseSidebar();
m  } else {
    openSidebar();
  }"""
# fix accidental m
new=new.replace("m  }","  }")
if old not in p3: raise SystemExit("showStop sidebar block missing")
p3=p3.replace(old,new,1)
# mobile default collapsed after init UI
old2="""  renderCredits();
  refreshLeaderOffsets();
  showOverview();
  updateTourUI();"""
new2="""  renderCredits();
  refreshLeaderOffsets();
  showOverview();
  updateTourUI();
  if (window.innerWidth < 760) collapseSidebar();"""
if old2 not in p3: raise SystemExit("initUI block missing")
p3=p3.replace(old2,new2,1)
# active pin position in state
old3="""        highlight: activePin ? {
          haloOpacity: activePin.halo.material.opacity.toFixed(3),"""
new3="""        activePinPosition: activePin ? [activePin.group.position.x.toFixed(2), activePin.group.position.z.toFixed(2)] : null,
        highlight: activePin ? {
          haloOpacity: activePin.halo.material.opacity.toFixed(3),"""
if old3 not in p3: raise SystemExit("highlight state block missing")
p3=p3.replace(old3,new3,1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
print("patch6 done")
