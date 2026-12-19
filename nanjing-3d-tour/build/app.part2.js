
const body = document.body;
const els = {};
const tour = { playing: false, index: -1, phase: 'idle', t: 0, fly: 1.7, dwell: 6.3 };
let tourSegments = [];
let pausedToastShown = false;
let raycaster = null;
let pointerState = null;
let pointers = new Map();
let pinchState = null;
const waterLabels = [];

function cacheEls() {
  ['stage','loading','sidebar','sidebarScroll','overviewView','detailView','tourDock','tourPlay','tourIndex','tourName','tourProgress','tourPrev','tourNext','startTourBtn','openCreditsBtn','creditsBtn','creditsModal','closeCredits','creditsList','collapseBtn','sidebarTab','backOverview','detailPrev','detailNext','detailPhoto','detailPhotoCredit','detailTier','detailCategory','detailDistrict','detailName','detailSub','detailTagline','detailMeta','detailIntro','detailHighlights','detailTips','detailTransport','detailSource','detailIndex','toast','compassNeedle','ovIntro','ovDays','ovIndex','ovFood','ovReservations','ovSeason'].forEach(id => { els[id] = document.getElementById(id); });
}

function updateCamera(dt) {
  const k = 1 - Math.pow(0.0012, Math.min(dt, 0.05));
  cameraState.target.lerp(cameraGoal.target, k);
  cameraState.dist = lerp(cameraState.dist, cameraGoal.dist, k);
  cameraState.theta = nearestAngle(cameraState.theta, cameraGoal.theta) * 0 + lerpAngle(cameraState.theta, cameraGoal.theta, k);
  cameraState.phi = lerp(cameraState.phi, cameraGoal.phi, k);
  applyCamera();
}

function lerpAngle(a, b, t) {
  return a + wrapAngle(b - a) * t;
}

function applyCamera() {
  const t = cameraState.target;
  const sp = Math.sin(cameraState.phi), cp = Math.cos(cameraState.phi);
  camera.position.set(
    t.x + Math.sin(cameraState.theta) * sp * cameraState.dist,
    t.y + cp * cameraState.dist,
    t.z + Math.cos(cameraState.theta) * sp * cameraState.dist
  );
  camera.lookAt(t);
  camera.updateMatrixWorld();
  if (compassNeedle) compassNeedle.style.transform = 'rotate(' + cameraState.theta + 'rad)';
}

function clampTarget() {
  const xMax = MAP_W / 2 * 0.94, zMax = MAP_H / 2 * 0.94;
  cameraGoal.target.x = clamp(cameraGoal.target.x, -xMax, xMax);
  cameraGoal.target.z = clamp(cameraGoal.target.z, -zMax, zMax);
  cameraGoal.target.y = clamp(cameraGoal.target.y, 1.3, 4.2);
}

function focusOn(poi) {
  const p = project(poi.lon, poi.lat);
  const safeX = Math.max(2, MAP_W / 2 - 8.0);
  const safeZ = Math.max(2, MAP_H / 2 - 7.0);
  cameraGoal.target.set(clamp(p.x, -safeX, safeX), 3.2, clamp(p.z, -safeZ, safeZ));
  if (window.innerWidth < 760) cameraGoal.target.z += 2.2;
  cameraGoal.dist = poi.tier === 'S' ? 22.6 : poi.tier === 'A' ? 21.8 : 23.4;
  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.52 + ((poi.lat * 10) % 2 - 1) * 0.06);
  cameraGoal.phi = 0.96;
  clampTarget();
}

function setActive(id) {
  activeId = id || null;
  pins.forEach(pin => {
    const active = !!activeId && pin.poi.id === activeId;
    pin.active = active;
    if (pin.labelEl) {
      pin.labelEl.classList.toggle('is-active', active);
      pin.labelEl.classList.toggle('is-dim', !!activeId && !active);
    }
  });
  refreshLeaderOffsets();
}

function setHover(id) {
  hoveredId = id;
  pins.forEach(pin => {
    if (pin.labelEl) pin.labelEl.classList.toggle('is-hover', !!id && pin.poi.id === id);
  });
  if (canvas) canvas.style.cursor = id ? 'pointer' : 'grab';
}

function updatePins(time, dt) {
  pins.forEach(pin => {
    const active = pin.poi.id === activeId;
    const phase = time + pin.phase;
    pin.beam.material.opacity = active ? 0.32 + 0.06 * Math.sin(phase * 2.1) : 0.055;
    pin.halo.material.opacity = active ? 0.62 : 0.24 + 0.05 * Math.sin(phase * 1.2);
    pin.ring.material.opacity = active ? 0.96 : 0.5;
    pin.ring.scale.setScalar(active ? 1.02 + 0.09 * Math.sin(phase * 2.5) : 1);
    pin.orbitMesh.material.opacity = active ? 0.85 : 0.45;
    pin.orbit.rotation.y += dt * (active ? 1.15 : 0.22);
    if (active) {
      pin.halo.scale.setScalar(pin.baseHalo + 0.28 + 0.2 * Math.sin(phase * 3.0));
      pin.gem.scale.setScalar(1 + 0.1 * Math.sin(phase * 2.6));
      pin.gem.material.emissiveIntensity = 1.25 + 0.25 * Math.sin(phase * 2.6);
      pin.stem.material.opacity = 0.9;
    } else {
      pin.halo.scale.setScalar(pin.baseHalo);
      pin.gem.scale.setScalar(1);
      pin.gem.material.emissiveIntensity = 0.9;
      pin.stem.material.opacity = 0.7;
    }
  });
}

function updateRiver(time) {
  const flow = scene.userData.riverFlow;
  if (!flow) return;
  const attr = flow.geometry.getAttribute('position');
  const data = flow.userData.data, pts = flow.userData.curve;
  for (let i = 0; i < data.length; i++) {
    const d = data[i];
    const t = (d.t + time * d.speed) % 1;
    const idx = Math.min(pts.length - 2, Math.floor(t * (pts.length - 1)));
    const local = t * (pts.length - 1) - idx;
    const a = pts[idx], b = pts[idx + 1];
    const x = a.x + (b.x - a.x) * local + d.off * 0.25;
    const z = a.z + (b.z - a.z) * local + d.off * 0.9;
    attr.setXYZ(i, x, 1.2 + Math.sin(time * 2 + i) * 0.05, z);
  }
  attr.needsUpdate = true;
}

function projectLabel(anchor, w, h, offset) {
  const v = anchor.clone().project(camera);
  const visible = v.z > -1 && v.z < 1 && v.x > -1.13 && v.x < 1.13 && v.y > -1.13 && v.y < 1.13;
  if (!visible) return null;
  return {
    x: (v.x * 0.5 + 0.5) * w,
    y: (-v.y * 0.5 + 0.5) * h + (offset || 0)
  };
}

function positionOverlay(el, anchor, w, h, offset, hideClass) {
  const p = projectLabel(anchor, w, h, offset);
  const vis = !!p;
  if (vis) {
    el.style.transform = 'translate(-50%,-100%) translate(' + p.x.toFixed(1) + 'px,' + p.y.toFixed(1) + 'px)';
    el.style.visibility = 'visible';
  } else {
    el.style.visibility = 'hidden';
  }
  if (hideClass) {
    if (el.classList.contains('is-hidden') === vis) el.classList.toggle('is-hidden', !vis);
  }
  return vis;
}

const labelOffsets = {
  mingxiaoling: [-86, -38], meiling: [74, 18], museum: [82, 34], presidential: [-92, 20],
  jiming: [76, -54], xuanwu: [-88, -78], yihe: [-112, -10], avantgarde: [58, -72],
  yuejiang: [-96, 10], eye: [-72, 38], memorial: [86, -78], baoen: [86, 54],
  zhonghua: [-94, -18], laomendong: [64, 66], fuzimiao: [-82, 48], niushou: [64, -8], qixia: [0, -22]
};

function refreshLeaderOffsets() {
  pins.forEach(pin => {
    const o = labelOffsets[pin.poi.id];
    if (pin.labelEl) {
      pin.offsetX = o ? o[0] : 0;
      pin.offsetY = o ? o[1] : 0;
    }
  });
}

function resizeLeaderLayer() {
  const svg = document.getElementById('leaderLayer');
  if (svg && mapArea) svg.setAttribute('viewBox', '0 0 ' + mapArea.clientWidth + ' ' + mapArea.clientHeight);
}

function setLabelVisibility(pin, vis) {
  if (pin.labelVisible === vis) return;
  pin.labelVisible = vis;
  if (pin.labelEl) pin.labelEl.classList.toggle('is-hidden', !vis);
  if (!vis && pin.leaderEl) pin.leaderEl.setAttribute('visibility', 'hidden');
}

function updateLabels() {
  if (!renderer) return;
  const w = mapArea.clientWidth, h = mapArea.clientHeight;
  camera.updateMatrixWorld();
  const areaAlpha = cameraState.dist <= 28 ? 0.7 : clamp((cameraState.dist - 25) / 15, 0.7, 1);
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
    const allow = showAllLabels || pin.poi.tier === 'S' || pin.poi.tier === 'A' || active;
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
