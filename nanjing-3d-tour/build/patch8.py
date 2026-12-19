
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
p3=p3.replace("cameraGoal.target.set(0, 2.2, 0.6);\n    cameraGoal.dist = 104;\n    cameraGoal.phi = 0.86;","cameraGoal.target.set(0, 2.2, 0.6);\n    cameraGoal.dist = 86;\n    cameraGoal.phi = 0.86;",1)
p3=p3.replace("  cameraGoal.target.set(0, 2.2, 0.6);\n  cameraGoal.dist = 104;\n  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);\n  cameraGoal.phi = 0.86;","  cameraGoal.target.set(0, 2.2, 0.6);\n  cameraGoal.dist = 86;\n  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);\n  cameraGoal.phi = 0.86;",1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
old="  .sidebar-tab{right:12px;top:auto;bottom:12px;width:126px;height:38px;transform:none;border-right:1px solid rgba(180,210,240,.16);border-radius:999px;writing-mode:horizontal-tb;letter-spacing:.18em;font-size:10px;box-shadow:0 8px 24px rgba(0,0,0,.35)}"
new="  .sidebar-tab{right:12px;top:88px;bottom:auto;width:112px;height:32px;transform:none;border-right:1px solid rgba(180,210,240,.16);border-radius:999px;writing-mode:horizontal-tb;letter-spacing:.18em;font-size:10px;box-shadow:0 8px 24px rgba(0,0,0,.35)}"
if old not in t: raise SystemExit("mobile tab css missing")
t=t.replace(old,new,1)
open(p,"w",encoding="utf-8").write(t)
print("patch8 done")
