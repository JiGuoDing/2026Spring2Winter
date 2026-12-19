
function renderOverview() {
  els.ovIntro.textContent = DATA.meta.intro;
  const days = DATA.meta.threeDay.map(d => '<div class="day-card"><div class="day-top"><span class="day-code">' + d.day + '</span><span class="day-title">' + d.title + '</span></div><p class="day-stops">' + d.stops + '</p></div>').join('');
  els.ovDays.innerHTML = days;
  els.ovIndex.innerHTML = DATA.pois.map((p, i) => '<button type="button" class="stop-chip tier-' + p.tier + '" data-stop="' + p.id + '" title="' + p.name + '"><span class="n">' + pad2(i + 1) + '</span><span class="d"></span><span class="nm">' + p.name + '</span></button>').join('');
  els.ovFood.innerHTML = DATA.meta.food.map(f => '<span class="food-chip">' + f + '</span>').join('');
  els.ovReservations.textContent = DATA.meta.reservations;
  els.ovSeason.textContent = DATA.meta.season + ' ' + DATA.meta.transport;
}

function showOverview() {
  if (els.detailView) els.detailView.style.display = 'none';
  if (els.overviewView) els.overviewView.style.display = 'block';
  if (els.overviewView) els.overviewView.setAttribute('aria-hidden', 'false');
  if (els.detailView) els.detailView.setAttribute('aria-hidden', 'true');
}

let lastDetailId = null;

function renderDetail(poi, index) {
  if (!poi) return;
  els.detailView.style.display = 'block';
  els.overviewView.style.display = 'none';
  els.detailView.setAttribute('aria-hidden', 'false');
  els.overviewView.setAttribute('aria-hidden', 'true');

  els.detailPhoto.src = PHOTOS[poi.id] || '';
  els.detailPhoto.alt = poi.name + ' 实拍';
  els.detailIndex.textContent = pad2(index + 1) + ' / ' + DATA.pois.length;
  els.detailTier.className = 'tier-badge tier-' + poi.tier;
  els.detailTier.textContent = TIER_LABEL[poi.tier];
  els.detailCategory.textContent = poi.category;
  els.detailDistrict.textContent = poi.district;
  els.detailName.textContent = poi.name;
  els.detailSub.textContent = poi.sub;
  els.detailTagline.textContent = poi.tagline;
  els.detailMeta.innerHTML =
    '<div class="meta-cell"><label>建议时长</label><b>' + poi.meta.duration + '</b></div>' +
    '<div class="meta-cell"><label>门票参考</label><b>' + poi.meta.ticket + '</b></div>' +
    '<div class="meta-cell"><label>开放时间</label><b>' + poi.meta.hours + '</b></div>' +
    '<div class="meta-cell"><label>怎么去</label><b>' + poi.meta.transport + '</b></div>';
  els.detailIntro.textContent = poi.intro;
  els.detailHighlights.innerHTML = poi.highlights.map(h => '<li>' + h + '</li>').join('');
  els.detailTips.innerHTML = poi.tips.map(t => '<li>' + t + '</li>').join('');
  els.detailTransport.textContent = poi.meta.transport + ' · ' + poi.meta.hours;

  const credit = '<a href="' + poi.photo.source + '" target="_blank" rel="noopener">' + poi.photo.author + '</a> · Wikimedia Commons · ' + poi.photo.license + ' · ' + poi.photo.note;
  els.detailPhotoCredit.innerHTML = '图：' + credit;
  els.detailSource.innerHTML = '图片来源：' + credit + '<br>坐标：' + poi.lat.toFixed(4) + '°N, ' + poi.lon.toFixed(4) + '°E';

  if (lastDetailId !== poi.id) els.sidebarScroll.scrollTop = 0;
  lastDetailId = poi.id;
  updateTourUI();
}

function openSidebar() {
  body.classList.remove('side-collapsed');
  if (renderer) resize();
}

function collapseSidebar() {
  body.classList.add('side-collapsed');
  if (renderer) resize();
}

function toggleSidebar() {
  if (body.classList.contains('side-collapsed')) openSidebar();
  else collapseSidebar();
}

function selectPOI(id, opts) {
  const idx = DATA.pois.findIndex(p => p.id === id);
  if (idx < 0) return;
  if (tour.playing) pauseTour(false);
  tour.index = idx;
  if (tour.phase !== 'end') tour.phase = 'idle';
  tour.t = 0;
  setActive(id);
  renderDetail(DATA.pois[idx], idx);
  openSidebar();
  focusOn(DATA.pois[idx]);
  updateTourUI();
}

function goOverview() {
  if (tour.playing) pauseTour(false);
  tour.index = -1;
  tour.phase = 'idle';
  tour.t = 0;
  setActive(null);
  showOverview();
  if (window.innerWidth < 760) {
    cameraGoal.target.set(0, 2.2, 0.6);
    cameraGoal.dist = 86;
    cameraGoal.phi = 0.86;
  } else {
    cameraGoal.target.set(0, 2.2, 0);
    cameraGoal.dist = 56;
    cameraGoal.phi = 0.93;
  }
  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);
  updateTourUI();
  els.sidebarScroll.scrollTop = 0;
}

function showStop(index, opts) {
  const n = DATA.pois.length;
  index = clamp(index, 0, n - 1);
  opts = opts || {};
  tour.index = index;
  tour.phase = opts.fly ? 'fly' : 'idle';
  tour.t = 0;
  const poi = DATA.pois[index];
  setActive(poi.id);
  renderDetail(poi, index);
  focusOn(poi);
  if (opts.noSidebar) collapseSidebar();
  else if (opts.fly) {
    if (window.innerWidth < 760) collapseSidebar();
  } else {
    openSidebar();
  }
  updateTourUI();
}

function updateTourUI() {
  const n = DATA.pois.length;
  const has = tour.index >= 0;
  els.tourIndex.textContent = has ? pad2(tour.index + 1) + ' / ' + n : n + ' STOPS';
  els.tourName.textContent = has ? DATA.pois[tour.index].name : '自动导览 · 逐站飞行';
  els.tourDock.classList.toggle('is-playing', tour.playing);
  els.tourPlay.setAttribute('aria-label', tour.playing ? '暂停自动导览' : '播放自动导览');
  tourSegments.forEach((s, i) => {
    const done = has && (i < tour.index || (tour.phase === 'end' && i <= tour.index));
    s.classList.toggle('done', done);
    s.classList.toggle('current', has && i === tour.index && tour.phase !== 'end');
    if (!has || i !== tour.index) s.style.setProperty('--fill', done ? '100%' : '0%');
  });
  updateTourProgress();
}

function updateTourProgress() {
  if (tour.index < 0) return;
  const seg = tourSegments[tour.index];
  if (!seg) return;
  let p = 0;
  if (tour.phase === 'dwell') p = clamp(tour.t / tour.dwell, 0, 1);
  else if (tour.phase === 'end') p = 1;
  seg.style.setProperty('--fill', (p * 100).toFixed(1) + '%');
}

function startTour(index) {
  tour.playing = true;
  showStop(typeof index === 'number' ? index : 0, { fly: true });
  if (window.innerWidth < 760) collapseSidebar();
  toast('自动导览开始 · 拖拽或滚轮可暂停');
}

function gotoTour(index) {
  tour.phase = 'fly';
  tour.t = 0;
  showStop(index, { fly: true });
}

function pauseTour(showToast) {
  if (!tour.playing) return;
  tour.playing = false;
  updateTourUI();
  if (showToast) toast('已暂停 · 可慢看地图或继续导览');
}

function resumeTour() {
  if (tour.phase === 'end' || tour.index < 0) {
    startTour(0);
    return;
  }
  if (!tour.playing) {
    tour.playing = true;
    if (tour.phase === 'idle') {
      tour.phase = 'dwell';
      tour.t = 0;
    }
    updateTourUI();
    toast('继续自动导览');
  }
}

function endTour() {
  tour.playing = false;
  tour.phase = 'end';
  tour.t = 0;
  updateTourUI();
  toast('导览完成 · 可自由探索或重播');
}

function tourTick(dt) {
  if (!tour.playing) return;
  tour.t += dt;
  if (tour.phase === 'fly' && tour.t >= tour.fly) {
    tour.phase = 'dwell';
    tour.t = 0;
  } else if (tour.phase === 'dwell' && tour.t >= tour.dwell) {
    if (tour.index >= DATA.pois.length - 1) endTour();
    else showStop(tour.index + 1, { fly: true });
  }
  updateTourProgress();
}

function stepTour(delta) {
  const n = DATA.pois.length;
  let next;
  if (tour.index < 0) next = delta > 0 ? 0 : n - 1;
  else next = (tour.index + delta + n) % n;
  if (tour.playing) showStop(next, { fly: true });
  else showStop(next, { fly: false });
}

function pauseForUser() {
  if (!tour.playing) return;
  pauseTour(false);
  if (!pausedToastShown) {
    pausedToastShown = true;
    toast('已暂停导览 · 可自由探索地图');
    setTimeout(() => { pausedToastShown = false; }, 4500);
  }
}

let toastTimer = null;
function toast(msg) {
  if (!els.toast) return;
  els.toast.textContent = msg;
  els.toast.classList.add('is-show');
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => els.toast.classList.remove('is-show'), 2400);
}

function renderCredits() {
  els.creditsList.innerHTML = DATA.pois.map((p, i) => {
    return '<a href="' + p.photo.source + '" target="_blank" rel="noopener">' +
      '<span class="num">' + pad2(i + 1) + '</span><b>' + p.name + '</b>' +
      '<span>' + p.photo.author + ' · ' + p.photo.license + '</span></a>';
  }).join('');
}

function openCredits() {
  els.creditsModal.setAttribute('aria-hidden', 'false');
}
function closeCredits() {
  els.creditsModal.setAttribute('aria-hidden', 'true');
}

function preloadPhotos() {
  DATA.pois.forEach(p => {
    if (PHOTOS[p.id]) {
      const img = new Image();
      img.src = PHOTOS[p.id];
    }
  });
}

function raycastAt(clientX, clientY) {
  if (!raycaster) raycaster = new THREE.Raycaster();
  const rect = canvas.getBoundingClientRect();
  const ndc = new THREE.Vector2(
    ((clientX - rect.left) / rect.width) * 2 - 1,
    -((clientY - rect.top) / rect.height) * 2 + 1
  );
  raycaster.setFromCamera(ndc, camera);
  const hits = raycaster.intersectObjects(pickables, false);
  return hits.length ? hits[0].object.userData.poiId : null;
}

function hoverPick(e) {
  if (e.pointerType !== 'mouse') return;
  const id = raycastAt(e.clientX, e.clientY);
  setHover(id);
}

function pointerDistance(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

function panBy(dx, dy) {
  const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
  right.y = 0;
  right.normalize();
  const fwd = new THREE.Vector3();
  camera.getWorldDirection(fwd);
  fwd.y = 0;
  fwd.normalize();
  const k = cameraGoal.dist / Math.max(480, mapArea.clientHeight) * 1.35;
  cameraGoal.target.addScaledVector(right, -dx * k);
  cameraGoal.target.addScaledVector(fwd, dy * k);
  clampTarget();
}

function initControls() {
  canvas.addEventListener('pointerdown', e => {
    if (e.pointerType === 'mouse' && e.button === 2) {
      // right drag pans
    } else if (e.pointerType === 'mouse' && e.button !== 0) {
      return;
    }
    pauseForUser();
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size >= 2) {
      const arr = Array.from(pointers.values());
      pinchState = {
        d0: pointerDistance(arr[0], arr[1]),
        startDist: cameraGoal.dist,
        midX: (arr[0].x + arr[1].x) / 2,
        midY: (arr[0].y + arr[1].y) / 2
      };
      pointerState = null;
    } else {
      pointerState = {
        mode: (e.pointerType === 'mouse' && (e.button === 2 || e.shiftKey)) ? 'pan' : 'rotate',
        x: e.clientX, y: e.clientY, moved: 0
      };
    }
    canvas.classList.add('is-dragging');
    e.preventDefault();
  }, { passive: false });

  canvas.addEventListener('pointermove', e => {
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinchState && pointers.size >= 2) {
      const arr = Array.from(pointers.values());
      const d = pointerDistance(arr[0], arr[1]);
      const mx = (arr[0].x + arr[1].x) / 2, my = (arr[0].y + arr[1].y) / 2;
      if (d > 1) cameraGoal.dist = clamp(pinchState.startDist * (pinchState.d0 / d), 8.5, 100);
      panBy(mx - pinchState.midX, my - pinchState.midY);
      pinchState.midX = mx;
      pinchState.midY = my;
      return;
    }
    if (!pointerState) {
      hoverPick(e);
      return;
    }
    const dx = e.clientX - pointerState.x;
    const dy = e.clientY - pointerState.y;
    pointerState.moved += Math.abs(dx) + Math.abs(dy);
    if (pointerState.mode === 'rotate') {
      cameraGoal.theta -= dx * 0.0058;
      cameraGoal.phi = clamp(cameraGoal.phi - dy * 0.0048, 0.22, 1.34);
    } else {
      panBy(dx, dy);
    }
    pointerState.x = e.clientX;
    pointerState.y = e.clientY;
  });

  const finishPointer = e => {
    const click = pointerState && pointerState.moved < 7 && e.pointerType === 'mouse' && e.button === 0;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinchState = null;
    pointerState = null;
    if (pointers.size === 0) canvas.classList.remove('is-dragging');
    if (click) {
      const id = raycastAt(e.clientX, e.clientY);
      if (id) selectPOI(id, { manual: true });
    }
  };
  canvas.addEventListener('pointerup', finishPointer);
  canvas.addEventListener('pointercancel', e => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinchState = null;
    pointerState = null;
    canvas.classList.remove('is-dragging');
  });
  canvas.addEventListener('pointerleave', () => {
    if (!pointerState && !pinchState) setHover(null);
  });
  canvas.addEventListener('contextmenu', e => e.preventDefault());
  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    pauseForUser();
    cameraGoal.dist = clamp(cameraGoal.dist * Math.exp(e.deltaY * 0.00105), 8.5, 100);
  }, { passive: false });

  window.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      closeCredits();
      return;
    }
    if (e.code === 'Space') {
      e.preventDefault();
      if (tour.playing) pauseTour(true);
      else if (tour.phase === 'end' || tour.index < 0) startTour(0);
      else resumeTour();
      return;
    }
    if (e.key === 'ArrowLeft') { e.preventDefault(); stepTour(-1); }
    if (e.key === 'ArrowRight') { e.preventDefault(); stepTour(1); }
    if (e.key === '+' || e.key === '=') cameraGoal.dist = clamp(cameraGoal.dist * 0.9, 8.5, 100);
    if (e.key === '-') cameraGoal.dist = clamp(cameraGoal.dist * 1.1, 8.5, 100);
  });
}

function resize() {
  if (!renderer) return;
  const w = mapArea.clientWidth, h = mapArea.clientHeight;
  if (w < 2 || h < 2) return;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  resizeLeaderLayer();
}

let resizeTimer = null;
function onResize() {
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeTimer = setTimeout(resize, 80);
}

function fitMobileOverview() {
  cameraGoal.target.set(0, 2.2, 0.6);
  cameraGoal.dist = 86;
  cameraGoal.theta = nearestAngle(cameraGoal.theta, 0.46);
  cameraGoal.phi = 0.86;
  cameraState.target.copy(cameraGoal.target);
  cameraState.dist = cameraGoal.dist;
  cameraState.theta = cameraGoal.theta;
  cameraState.phi = cameraGoal.phi;
  applyCamera();
}

function initUI() {
  tourSegments = Array.from(document.querySelectorAll('#tourProgress .tseg'));
  renderCredits();
  refreshLeaderOffsets();
  showOverview();
  updateTourUI();
  if (window.innerWidth < 760) {
    collapseSidebar();
    fitMobileOverview();
  }

  els.startTourBtn.addEventListener('click', () => startTour(0));
  els.tourPlay.addEventListener('click', () => {
    if (tour.playing) pauseTour(true);
    else if (tour.phase === 'end' || tour.index < 0) startTour(0);
    else resumeTour();
  });
  els.tourPrev.addEventListener('click', () => stepTour(-1));
  els.tourNext.addEventListener('click', () => stepTour(1));
  els.collapseBtn.addEventListener('click', collapseSidebar);
  els.sidebarTab.addEventListener('click', openSidebar);
  els.backOverview.addEventListener('click', goOverview);
  els.detailPrev.addEventListener('click', () => stepTour(-1));
  els.detailNext.addEventListener('click', () => stepTour(1));
  els.creditsBtn.addEventListener('click', openCredits);
  els.openCreditsBtn.addEventListener('click', openCredits);
  els.closeCredits.addEventListener('click', closeCredits);
  els.creditsModal.querySelectorAll('[data-close]').forEach(el => el.addEventListener('click', closeCredits));
  els.ovIndex.addEventListener('click', e => {
    const btn = e.target.closest('[data-stop]');
    if (btn) selectPOI(btn.getAttribute('data-stop'), { manual: true });
  });

  if ('ResizeObserver' in window) {
    const ro = new ResizeObserver(onResize);
    ro.observe(mapArea);
  }
  window.addEventListener('resize', onResize);
}

const clock = new THREE.Clock();

function loop() {
  requestAnimationFrame(loop);
  const dt = Math.min(0.05, clock.getDelta());
  const time = clock.elapsedTime;
  updateCamera(dt);
  updatePins(time, dt);
  updateRiver(time);
  updateLabels();
  tourTick(dt);
  renderer.render(scene, camera);
}

function init() {
  cacheEls();
  if (typeof THREE === 'undefined') {
    showWebGLFallback();
    return;
  }
  if (!initThree()) return;
  renderOverview();
  initUI();
  preloadPhotos();
  initControls();
  resize();
  requestAnimationFrame(loop);

  setTimeout(() => {
    if (!els.loading) return;
    els.loading.classList.add('is-hidden');
    setTimeout(() => { if (els.loading) els.loading.style.display = 'none'; }, 900);
  }, 850);

  window.__nanjing = {
    list: DATA.pois.map((p, i) => ({ i, id: p.id, name: p.name, tier: p.tier, lat: p.lat, lon: p.lon, photo: !!(PHOTOS[p.id]) })),
    goto: i => {
      let idx = typeof i === 'number' ? i : DATA.pois.findIndex(p => p.id === i);
      if (idx >= 0) showStop(idx, { fly: false });
    },
    select: id => selectPOI(id, { manual: true }),
    start: i => startTour(typeof i === 'number' ? i : 0),
    pause: () => pauseTour(false),
    resume: () => resumeTour(),
    next: () => stepTour(1),
    prev: () => stepTour(-1),
    overview: () => goOverview(),
    toggleSidebar: () => toggleSidebar(),
    snap: () => {
      cameraState.target.copy(cameraGoal.target);
      cameraState.dist = cameraGoal.dist;
      cameraState.theta = cameraGoal.theta;
      cameraState.phi = cameraGoal.phi;
      applyCamera();
    },
    advance: dt => { tourTick(typeof dt === 'number' ? dt : 1.0); },
    state: () => {
      const activePin = pins.find(p => p.poi.id === activeId);
      return {
        activeId,
        activeIndex: tour.index,
        phase: tour.phase,
        playing: tour.playing,
        camera: {
          target: [cameraState.target.x.toFixed(2), cameraState.target.y.toFixed(2), cameraState.target.z.toFixed(2)],
          dist: cameraState.dist.toFixed(2),
          theta: cameraState.theta.toFixed(3),
          phi: cameraState.phi.toFixed(3)
        },
        goal: {
          target: [cameraGoal.target.x.toFixed(2), cameraGoal.target.y.toFixed(2), cameraGoal.target.z.toFixed(2)],
          dist: cameraGoal.dist.toFixed(2),
          theta: cameraGoal.theta.toFixed(3),
          phi: cameraGoal.phi.toFixed(3)
        },
        sidebarCollapsed: body.classList.contains('side-collapsed'),
        detailVisible: els.detailView.style.display !== 'none',
        photoLoaded: els.detailPhoto.complete && els.detailPhoto.naturalWidth > 0,
        activePinPosition: activePin ? [activePin.group.position.x.toFixed(2), activePin.group.position.z.toFixed(2)] : null,
        highlight: activePin ? {
          haloOpacity: activePin.halo.material.opacity.toFixed(3),
          haloScale: activePin.halo.scale.x.toFixed(2),
          gemEmissive: activePin.gem.material.emissiveIntensity.toFixed(2),
          beamOpacity: activePin.beam.material.opacity.toFixed(3)
        } : null,
        labelsVisible: pins.filter(p => p.labelVisible).length,
        pinCount: pins.length
      };
    }
  };
}

try {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
} catch (err) {
  console.error(err);
  showWebGLFallback();
}
