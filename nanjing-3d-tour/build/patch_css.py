
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
# add mapArea
old="#stage{position:fixed;inset:0;overflow:hidden;isolation:isolate}"
new="#stage{position:fixed;inset:0;overflow:hidden;isolation:isolate}\n#mapArea{position:absolute;inset:0;right:var(--side);overflow:hidden}\nbody.side-collapsed{--side:0px}"
t=t.replace(old,new,1)
# leader layer
old=".label-layer{position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:12}"
new=".label-layer{position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:12}\n.leader-layer{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:11;overflow:visible}"
t=t.replace(old,new,1)
# tour dock
old=".tour-dock{position:absolute;left:calc((100vw - var(--side)) / 2);bottom:24px;transform:translateX(-50%);width:min(556px,calc(100vw - var(--side) - 66px));height:70px;"
new=".tour-dock{position:absolute;left:50%;bottom:24px;transform:translateX(-50%);width:min(556px,calc(100% - 66px));height:70px;"
t=t.replace(old,new,1)
# compass / credits
t=t.replace(".compass{position:absolute;right:calc(var(--side) + 26px);", ".compass{position:absolute;right:26px;")
t=t.replace(".credits-btn{position:absolute;right:calc(var(--side) + 26px);", ".credits-btn{position:absolute;right:26px;")
# media 980
t=t.replace("  .tour-dock{left:50%;width:min(540px,calc(100vw - 44px))}", "  .tour-dock{left:50%;width:min(540px,calc(100% - 44px))}")
# remove now-unneeded left transition mention (harmless)
open(p,"w",encoding="utf-8").write(t)
print("css patched")
