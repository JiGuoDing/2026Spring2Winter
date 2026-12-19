
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
# remove openSidebar from renderDetail
old="  lastDetailId = poi.id;\n  openSidebar();\n  updateTourUI();"
new="  lastDetailId = poi.id;\n  updateTourUI();"
if old not in p3: raise SystemExit("renderDetail open missing")
p3=p3.replace(old,new,1)
# showStop state-aware sidebar
old2="  if (opts.noSidebar) collapseSidebar();\n  else openSidebar();"
new2="""  if (opts.noSidebar) collapseSidebar();
  else if (opts.fly) {
    if (window.innerWidth < 760) collapseSidebar();
  } else {
    openSidebar();
  }"""
if old2 not in p3: raise SystemExit("showStop sidebar missing")
p3=p3.replace(old2,new2,1)
# initUI mobile default collapse
old3="""  renderCredits();
  refreshLeaderOffsets();
  showOverview();
  updateTourUI();"""
new3="""  renderCredits();
  refreshLeaderOffsets();
  showOverview();
  updateTourUI();
  if (window.innerWidth < 760) collapseSidebar();"""
if old3 not in p3: raise SystemExit("initUI anchor missing")
p3=p3.replace(old3,new3,1)
# activePinPosition
old4="""        activePinPosition: activePin ? [activePin.group.position.x.toFixed(2), activePin.group.position.z.toFixed(2)] : null,"""
if old4 not in p3:
    old4="""        highlight: activePin ? {
          haloOpacity: activePin.halo.material.opacity.toFixed(3),"""
    new4="""        activePinPosition: activePin ? [activePin.group.position.x.toFixed(2), activePin.group.position.z.toFixed(2)] : null,
        highlight: activePin ? {
          haloOpacity: activePin.halo.material.opacity.toFixed(3),"""
    if old4 not in p3: raise SystemExit("highlight anchor missing")
    p3=p3.replace(old4,new4,1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
print("patch6b done")
