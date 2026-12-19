
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
old="const areaAlpha = clamp((cameraState.dist - 25) / 15, 0, 1);"
new="const areaAlpha = cameraState.dist <= 28 ? 0.55 : clamp((cameraState.dist - 25) / 15, 0.55, 1);"
if old not in p2: raise SystemExit("area alpha missing")
p2=p2.replace(old,new,1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)
print("area alpha patched")
