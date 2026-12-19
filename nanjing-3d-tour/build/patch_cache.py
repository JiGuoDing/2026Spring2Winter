
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
oldc="'toast','compassNeedle','ovIntro','ovDays','ovFood','ovReservations','ovSeason'"
newc="'toast','compassNeedle','ovIntro','ovDays','ovIndex','ovFood','ovReservations','ovSeason'"
if oldc not in p2: raise SystemExit("cache ids not found")
p2=p2.replace(oldc,newc,1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)

p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
old="""    toggleSidebar: () => toggleSidebar(),
    state: () => {"""
new="""    toggleSidebar: () => toggleSidebar(),
    snap: () => {
      cameraState.target.copy(cameraGoal.target);
      cameraState.dist = cameraGoal.dist;
      cameraState.theta = cameraGoal.theta;
      cameraState.phi = cameraGoal.phi;
      applyCamera();
    },
    state: () => {"""
if old not in p3: raise SystemExit("debug api anchor missing")
p3=p3.replace(old,new,1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
print("patched cache + snap")
