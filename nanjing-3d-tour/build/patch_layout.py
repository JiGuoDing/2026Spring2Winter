
import re
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
old='''<div id="stage">
  <div class="bg-grid"></div>
  <div class="grain"></div>
  <canvas id="gl" aria-label="南京 3D 景点地图"></canvas>
  <div class="vignette"></div>
  <div id="areaLabels" class="label-layer"></div>
  <div id="poiLabels" class="label-layer"></div>'''
new='''<div id="stage">
  <div class="bg-grid"></div>
  <div class="grain"></div>
  <div id="mapArea">
    <canvas id="gl" aria-label="南京 3D 景点地图"></canvas>
    <div class="vignette"></div>
    <svg id="leaderLayer" class="leader-layer" aria-hidden="true"></svg>
    <div id="areaLabels" class="label-layer"></div>
    <div id="poiLabels" class="label-layer"></div>'''
if old not in t: raise SystemExit("stage header not found")
t=t.replace(old,new,1)
old2='''  </div>
  <button class="sidebar-tab" id="sidebarTab" aria-label="展开详情"><span>展开详情</span></button>'''
new2='''  </div>
  </div>
  <button class="sidebar-tab" id="sidebarTab" aria-label="展开详情"><span>展开详情</span></button>'''
# The first occurrence of '  </div>\n  <button class="sidebar-tab"' is the close of tour-dock? Let's target the block after aside close.
# Find the aside closing right before sidebar-tab: use the exact sequence of aside close.
old3='''    </div>
  </aside>
  <button class="sidebar-tab" id="sidebarTab" aria-label="展开详情"><span>展开详情</span></button>'''
new3='''    </div>
  </aside>
  </div>
  <button class="sidebar-tab" id="sidebarTab" aria-label="展开详情"><span>展开详情</span></button>'''
if old3 not in t: raise SystemExit("aside close not found")
t=t.replace(old3,new3,1)
open(p,"w",encoding="utf-8").write(t)
print("markup patched")
