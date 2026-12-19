
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
old='''      <button id="tourNext" aria-label="下一站">›</button>
    </div>
  </div>

  <aside class="sidebar" id="sidebar">'''
new='''      <button id="tourNext" aria-label="下一站">›</button>
    </div>
  </div>
  </div>

  <aside class="sidebar" id="sidebar">'''
if old not in t: raise SystemExit("tour close not found")
t=t.replace(old,new,1)
old2='''  </aside>
  </div>
  <button class="sidebar-tab" id="sidebarTab"'''
new2='''  </aside>
  <button class="sidebar-tab" id="sidebarTab"'''
if old2 not in t: raise SystemExit("aside close not found")
t=t.replace(old2,new2,1)
open(p,"w",encoding="utf-8").write(t)
print("fixed nesting")
