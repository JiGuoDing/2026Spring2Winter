
# part3 mobile fit + goOverview
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
old="""  cameraGoal.target.set(0, 2.2, 0);
  cameraGoal.dist = 56;
  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);
  cameraGoal.phi = 0.93;"""
new="""  if (window.innerWidth < 760) {
    cameraGoal.target.set(0, 2.2, 0.6);
    cameraGoal.dist = 104;
    cameraGoal.phi = 0.86;
  } else {
    cameraGoal.target.set(0, 2.2, 0);
    cameraGoal.dist = 56;
    cameraGoal.phi = 0.93;
  }
  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);"""
if old not in p3: raise SystemExit("goOverview camera missing")
p3=p3.replace(old,new,1)
# add fitMobileOverview function before initUI
old2="function initUI() {"
new2="""function fitMobileOverview() {
  cameraGoal.target.set(0, 2.2, 0.6);
  cameraGoal.dist = 104;
  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);
  cameraGoal.phi = 0.86;
  cameraState.target.copy(cameraGoal.target);
  cameraState.dist = cameraGoal.dist;
  cameraState.theta = cameraGoal.theta;
  cameraState.phi = cameraGoal.phi;
  applyCamera();
}

function initUI() {"""
if old2 not in p3: raise SystemExit("initUI start missing")
p3=p3.replace(old2,new2,1)
old3="""  updateTourUI();
  if (window.innerWidth < 760) collapseSidebar();"""
new3="""  updateTourUI();
  if (window.innerWidth < 760) {
    collapseSidebar();
    fitMobileOverview();
  }"""
if old3 not in p3: raise SystemExit("initUI mobile block missing")
p3=p3.replace(old3,new3,1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)

# CSS hide dock when mobile sidebar open
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
old="  .tour-dock{left:12px;right:12px;width:auto;transform:none;bottom:12px;height:64px;border-radius:18px}\n  body:not(.side-collapsed) .tour-dock{bottom:calc(58vh + 18px)}"
new="  .tour-dock{left:12px;right:12px;width:auto;transform:none;bottom:12px;height:64px;border-radius:18px}\n  body:not(.side-collapsed) .tour-dock{opacity:0;pointer-events:none}"
if old not in t: raise SystemExit("mobile dock css missing")
t=t.replace(old,new,1)
t=t.replace(".tour-dock{position:absolute;left:50%;bottom:24px;transform:translateX(-50%);width:min(556px,calc(100% - 66px));height:70px;",".tour-dock{position:absolute;left:50%;bottom:24px;transform:translateX(-50%);width:min(556px,calc(100% - 66px));height:70px;transition:left .5s cubic-bezier(.16,1,.3,1),width .5s cubic-bezier(.16,1,.3,1),bottom .4s ease,opacity .2s ease;")
open(p,"w",encoding="utf-8").write(t)
print("patch7 done")
