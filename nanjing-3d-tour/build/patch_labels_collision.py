
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
idx=p2.find("function updateLabels() {")
if idx<0: raise SystemExit("updateLabels not found")
head=p2[:idx]
new_func = r"""function setLabelVisibility(pin, vis) {
  if (pin.labelVisible === vis) return;
  pin.labelVisible = vis;
  if (pin.labelEl) pin.labelEl.classList.toggle('is-hidden', !vis);
  if (!vis && pin.leaderEl) pin.leaderEl.setAttribute('visibility', 'hidden');
}

function updateLabels() {
  if (!renderer) return;
  const w = mapArea.clientWidth, h = mapArea.clientHeight;
  camera.updateMatrixWorld();
  const areaAlpha = cameraState.dist <= 28 ? 0.55 : clamp((cameraState.dist - 25) / 15, 0.55, 1);
  areaLabelsEl.style.opacity = areaAlpha.toFixed(2);

  for (let i = 0; i < areaLabelsEl.children.length; i++) {
    const el = areaLabelsEl.children[i];
    const anchor = el.userData && el.userData.anchor;
    if (!anchor) continue;
    const p = projectLabel(anchor, w, h, 0);
    if (p && areaAlpha > 0.02) {
      el.style.display = 'block';
      el.style.transform = 'translate(-50%,-100%) translate(' + p.x.toFixed(1) + 'px,' + p.y.toFixed(1) + 'px)';
    } else {
      el.style.display = 'none';
    }
  }

  const showAllLabels = cameraState.dist <= 40;
  const priority = { S: 1, A: 2, B: 3 };
  const candidates = [];
  const placed = [];
  const uiRects = [
    { l: 0, r: 312, t: 0, b: 158 },
    { l: 10, r: 292, t: 178, b: 400 }
  ];

  pins.forEach(pin => {
    if (!pin.labelEl) return;
    const active = pin.poi.id === activeId;
    const allow = showAllLabels || pin.poi.tier === 'S' || active;
    if (!allow) { setLabelVisibility(pin, false); return; }
    const proj = projectLabel(pin.labelAnchor, w, h, 0);
    if (!proj) { setLabelVisibility(pin, false); return; }
    const x = proj.x + (pin.offsetX || 0);
    const y = proj.y + (pin.offsetY || -7);
    const lw = pin.labelWidth || 96, lh = 26;
    const rect = { l: x - lw / 2, r: x + lw / 2, t: y - lh, b: y };
    const outside = rect.l < 2 || rect.r > w - 2 || rect.t < 2 || rect.b > h - 2;
    const underUI = uiRects.some(u => rect.r > u.l && rect.l < u.r && rect.b > u.t && rect.t < u.b);
    if (!active && (outside || underUI)) { setLabelVisibility(pin, false); return; }
    candidates.push({ pin, active, x, y, proj, rect, tier: pin.poi.tier });
  });

  candidates.sort((a, b) => {
    if (a.active !== b.active) return a.active ? -1 : 1;
    const pa = priority[a.tier] || 4, pb = priority[b.tier] || 4;
    if (pa !== pb) return pa - pb;
    return a.rect.t - b.rect.t;
  });

  candidates.forEach(c => {
    const hit = placed.some(r => c.rect.l < r.r + 4 && c.rect.r > r.l - 4 && c.rect.t < r.b + 4 && c.rect.b > r.t - 4);
    if (hit && !c.active) { setLabelVisibility(c.pin, false); return; }
    placed.push(c.rect);
    setLabelVisibility(c.pin, true);
    c.pin.labelEl.style.transform = 'translate(-50%,-100%) translate(' + c.x.toFixed(1) + 'px,' + c.y.toFixed(1) + 'px)';
    if (c.pin.leaderEl) {
      const dist = Math.hypot(c.x - c.proj.x, c.y - c.proj.y);
      if (dist > 16) {
        c.pin.leaderEl.setAttribute('x1', c.proj.x.toFixed(1));
        c.pin.leaderEl.setAttribute('y1', c.proj.y.toFixed(1));
        c.pin.leaderEl.setAttribute('x2', c.x.toFixed(1));
        c.pin.leaderEl.setAttribute('y2', (c.y - 12).toFixed(1));
        c.pin.leaderEl.setAttribute('visibility', 'visible');
      } else {
        c.pin.leaderEl.setAttribute('visibility', 'hidden');
      }
    }
  });

  waterLabels.forEach(el => {
    const anchor = el.userData && el.userData.anchor;
    if (!anchor) return;
    const p = projectLabel(anchor, w, h, 4);
    if (p) {
      el.style.transform = 'translate(-50%,-100%) translate(' + p.x.toFixed(1) + 'px,' + p.y.toFixed(1) + 'px)';
      el.style.visibility = 'visible';
    } else {
      el.style.visibility = 'hidden';
    }
  });
}
"""
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(head+new_func)
print("updateLabels replaced")

# CSS dim opacity
p="nanjing-3d-tour/build/template.html"
t=open(p,encoding="utf-8").read()
t=t.replace(".poi-label.is-dim{opacity:.62}",".poi-label.is-dim{opacity:.82}")
open(p,"w",encoding="utf-8").write(t)
print("dim opacity patched")
