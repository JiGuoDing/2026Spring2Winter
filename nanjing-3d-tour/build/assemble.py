
import re, json
p1=open("nanjing-3d-tour/build/app.part1.js",encoding="utf-8").read()
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
# remove duplicate / misplaced waterLabels declaration in part1
p1=p1.replace("\nconst waterLabels = [];\n", "\n")
# add labelAnchor to pin
p1=p1.replace(
"const pin = { poi, index, group: g, gem, halo, beam, ring, orbit, orbitMesh, stem, baseHalo, labelEl: null, labelVisible: null, phase: index * 0.63 };",
"const pin = { poi, index, group: g, gem, halo, beam, ring, orbit, orbitMesh, stem, baseHalo, labelAnchor, labelEl: null, labelVisible: null, phase: index * 0.63 };")
# simplify updateCamera
p2=p2.replace(
"  cameraState.theta = nearestAngle(cameraState.theta, cameraGoal.theta) * 0 + lerpAngle(cameraState.theta, cameraGoal.theta, k);",
"  cameraState.theta = lerpAngle(cameraState.theta, cameraGoal.theta, k);")
# remove bogus null projectLabel line in updateLabels
p2=p2.replace(
"    const p = projectLabel(pin.labelEl.userData ? pin.labelEl.userData.anchor : null, w, h, 0);\n    // anchor stored separately below\n    const anchor = pin.labelAnchor;",
"    const anchor = pin.labelAnchor;")
# mobile tour sidebar behavior
p3=p3.replace(
"  if (opts.noSidebar) collapseSidebar();\n  else openSidebar();",
"  if (opts.noSidebar || (opts.fly && window.innerWidth < 760)) collapseSidebar();\n  else openSidebar();")
app=p1+p2+p3
open("nanjing-3d-tour/build/app.js","w",encoding="utf-8").write(app)
print("bytes",len(app))
print("waterLabels decls", app.count("const waterLabels"))
print("labelAnchor pin", "labelAnchor, labelEl" in app)
print("null project", "pin.labelEl.userData ?" in app)
