
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
# add index section after day list
old='''        <div class="day-list" id="ovDays"></div>
        <div class="section-head"><span>先把肚子交给南京</span><em>EAT</em></div>'''
new='''        <div class="day-list" id="ovDays"></div>
        <div class="section-head"><span>18 站索引</span><em>ALL STOPS</em></div>
        <div class="stop-index" id="ovIndex"></div>
        <div class="section-head"><span>先把肚子交给南京</span><em>EAT</em></div>'''
if old not in t: raise SystemExit("index insertion point missing")
t=t.replace(old,new,1)
# CSS before .food-chips
old=".food-chips{display:flex;flex-wrap:wrap;gap:7px}"
new=""".stop-index{display:grid;grid-template-columns:1fr 1fr;gap:5px}
.stop-chip{display:flex;align-items:center;gap:5px;min-width:0;padding:6px 8px;border:1px solid rgba(180,205,235,.1);border-radius:8px;background:rgba(9,15,26,.45);color:rgba(200,216,232,.85);font-size:9.5px;line-height:1.2;text-align:left;cursor:pointer;transition:border-color .2s,background .2s,color .2s}
.stop-chip:hover{border-color:rgba(244,197,106,.5);background:rgba(24,22,15,.55);color:var(--gold-strong)}
.stop-chip .n{font-family:var(--mono);font-size:7.5px;color:rgba(145,164,189,.6);flex:none}
.stop-chip .d{width:4px;height:4px;border-radius:50%;flex:none;background:var(--c);box-shadow:0 0 5px var(--c)}
.stop-chip .nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.stop-chip.tier-S{--c:var(--gold)}
.stop-chip.tier-A{--c:var(--coral)}
.stop-chip.tier-B{--c:var(--cyan)}
.food-chips{display:flex;flex-wrap:wrap;gap:7px}"""
if old not in t: raise SystemExit("food css missing")
t=t.replace(old,new,1)
open(p,"w",encoding="utf-8").write(t)
print("template index/cs patched")

# JS render index + cache + event
p3=open("nanjing-3d-tour/build/app.part3.js",encoding="utf-8").read()
p3=p3.replace("['stage','mapArea','loading','sidebar'","['stage','mapArea','loading','sidebar'",1)
p3=p3.replace("'ovIntro','ovDays','ovFood','ovReservations','ovSeason'","'ovIntro','ovDays','ovIndex','ovFood','ovReservations','ovSeason'",1)
old_render='''  els.ovFood.innerHTML = DATA.meta.food.map(f => '<span class="food-chip">' + f + '</span>').join('');'''
new_render='''  els.ovIndex.innerHTML = DATA.pois.map((p, i) => '<button type="button" class="stop-chip tier-' + p.tier + '" data-stop="' + p.id + '"><span class="n">' + pad2(i + 1) + '</span><span class="d"></span><span class="nm">' + p.name + '</span></button>').join('');
  els.ovFood.innerHTML = DATA.meta.food.map(f => '<span class="food-chip">' + f + '</span>').join('');'''
if old_render not in p3: raise SystemExit("render food line missing")
p3=p3.replace(old_render,new_render,1)
old_init="  els.creditsModal.querySelectorAll('[data-close]').forEach(el => el.addEventListener('click', closeCredits));"
new_init="""  els.creditsModal.querySelectorAll('[data-close]').forEach(el => el.addEventListener('click', closeCredits));
  els.ovIndex.addEventListener('click', e => {
    const btn = e.target.closest('[data-stop]');
    if (btn) selectPOI(btn.getAttribute('data-stop'), { manual: true });
  });"""
if old_init not in p3: raise SystemExit("init credits line missing")
p3=p3.replace(old_init,new_init,1)
open("nanjing-3d-tour/build/app.part3.js","w",encoding="utf-8").write(p3)
print("js index patched")
