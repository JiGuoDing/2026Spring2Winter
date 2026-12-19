/* global THREE */
'use strict';

const DATA = __POI_DATA__;
const DISTRICT_GEO = __DISTRICT_DATA__;
const PHOTOS = __PHOTO_DATA__;

const PIN_HEIGHT = { S: 4.8, A: 3.7, B: 2.8 };
const TIER_LABEL = { S: 'S · 城市封面', A: 'A · 经典必游', B: 'B · 特色体验' };
const BBOX = { lon0: 118.60, lon1: 119.00, lat0: 31.88, lat1: 32.20 };
const LAT_MID = (BBOX.lat0 + BBOX.lat1) / 2;
const KM_LON = 111.32 * Math.cos(LAT_MID * Math.PI / 180);
const MAP_W = (BBOX.lon1 - BBOX.lon0) * KM_LON;
const MAP_H = (BBOX.lat1 - BBOX.lat0) * 111.32;
const GROUND_Y = 1.18;

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const pad2 = n => String(n).padStart(2, '0');
const wrapAngle = a => ((a + Math.PI) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2) - Math.PI;
const nearestAngle = (from, to) => from + wrapAngle(to - from);
const easeInOut = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

function project(lon, lat, y) {
  return new THREE.Vector3(
    (lon - BBOX.lon0) * KM_LON - MAP_W / 2,
    y || 0,
    -(lat - BBOX.lat0) * 111.32 + MAP_H / 2
  );
}

function makeGlowTexture() {
  const size = 128, c = document.createElement('canvas');
  c.width = c.height = size;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, 'rgba(255,255,255,1)');
  g.addColorStop(0.14, 'rgba(255,255,255,.95)');
  g.addColorStop(0.38, 'rgba(255,255,255,.4)');
  g.addColorStop(0.66, 'rgba(255,255,255,.075)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(c);
  t.encoding = THREE.sRGBEncoding;
  t.minFilter = THREE.LinearFilter;
  return t;
}

function makeBeamTexture() {
  const w = 96, h = 320, c = document.createElement('canvas');
  c.width = w; c.height = h;
  const ctx = c.getContext('2d');
  const g = ctx.createLinearGradient(0, h, 0, 0);
  g.addColorStop(0, 'rgba(255,255,255,.95)');
  g.addColorStop(.18, 'rgba(255,255,255,.5)');
  g.addColorStop(.58, 'rgba(255,255,255,.13)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);
  const s = ctx.createLinearGradient(0, 0, w, 0);
  s.addColorStop(0, 'rgba(255,255,255,0)');
  s.addColorStop(.35, 'rgba(255,255,255,.9)');
  s.addColorStop(.5, 'rgba(255,255,255,1)');
  s.addColorStop(.65, 'rgba(255,255,255,.9)');
  s.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.globalCompositeOperation = 'destination-in';
  ctx.fillStyle = s;
  ctx.fillRect(0, 0, w, h);
  const t = new THREE.CanvasTexture(c);
  t.encoding = THREE.sRGBEncoding;
  t.minFilter = THREE.LinearFilter;
  return t;
}

function makeDotTexture() {
  const size = 32, c = document.createElement('canvas');
  c.width = c.height = size;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  g.addColorStop(0, 'rgba(255,255,255,1)');
  g.addColorStop(.35, 'rgba(255,255,255,.8)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  const t = new THREE.CanvasTexture(c);
  t.minFilter = THREE.LinearFilter;
  return t;
}

let scene, camera, renderer, mapRoot, pinRoot, mapArea;
let glowTex, beamTex, dotTex;
const cameraState = { target: new THREE.Vector3(0, 2.1, 0), dist: 70, theta: 0.46, phi: 0.93 };
const cameraGoal = { target: new THREE.Vector3(0, 2.1, 0), dist: 56, theta: 0.46, phi: 0.93 };
const pins = [];
const pickables = [];
const districtMeshes = [];
let activeId = null;
let hoveredId = null;
let stage, canvas, areaLabelsEl, poiLabelsEl, compassNeedle;

const areaAnchors = [
  ['玄武区', 118.805, 32.056], ['秦淮区', 118.795, 32.030], ['鼓楼区', 118.766, 32.068],
  ['建邺区', 118.738, 32.008], ['雨花台区', 118.765, 31.978], ['栖霞区', 118.900, 32.125],
  ['江宁区', 118.865, 31.930], ['浦口区', 118.650, 32.100], ['六合区', 118.850, 32.195]
];

const DIST_PALETTE = {
  '玄武区': 0x0c1b2c, '秦淮区': 0x0e2033, '鼓楼区': 0x0b1828, '建邺区': 0x091624,
  '雨花台区': 0x0a1726, '栖霞区': 0x081421, '江宁区': 0x07121d, '浦口区': 0x081420,
  '六合区': 0x06101b, '溧水区': 0x060f19, '高淳区': 0x060f19
};

function showWebGLFallback() {
  const l = document.getElementById('loading');
  if (!l) return;
  l.innerHTML = '<div style="max-width:520px;text-align:center;padding:24px;font-family:var(--sans);line-height:1.9;color:#dbe7f4"><div style="font-family:var(--serif);font-size:28px;color:#f4c56a;margin-bottom:10px">金陵 · 山水城林</div><p>当前浏览器未能启动 WebGL 3D 渲染。</p><p style="color:#91a4bd;font-size:12px">请尝试在 Chrome / Edge 中打开，或在设置中开启硬件加速后刷新页面。</p></div>';
  document.querySelectorAll('.hud,.legend,.tour-dock,.sidebar,.sidebar-tab,.compass,.credits-btn,.hint').forEach(el => el.style.display = 'none');
}

function initThree() {
  stage = document.getElementById('stage');
  mapArea = document.getElementById('mapArea');
  canvas = document.getElementById('gl');
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
  } catch (e) {
    showWebGLFallback();
    return false;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(mapArea.clientWidth, mapArea.clientHeight, false);
  renderer.setClearColor(0x000000, 0);
  renderer.outputEncoding = THREE.sRGBEncoding;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.86;

  scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x060912, 0.0028);

  camera = new THREE.PerspectiveCamera(42, mapArea.clientWidth / Math.max(1, mapArea.clientHeight), 0.1, 600);

  const hemi = new THREE.HemisphereLight(0x9dc8ff, 0x07101c, 0.24);
  scene.add(hemi);
  const key = new THREE.DirectionalLight(0xffe1b0, 0.55);
  key.position.set(32, 46, 22);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x4a8fe0, 0.28);
  rim.position.set(-34, 20, -26);
  scene.add(rim);
  const fill = new THREE.AmbientLight(0x223b59, 0.18);
  scene.add(fill);

  glowTex = makeGlowTexture();
  beamTex = makeBeamTexture();
  dotTex = makeDotTexture();

  mapRoot = new THREE.Group();
  scene.add(mapRoot);
  pinRoot = new THREE.Group();
  mapRoot.add(pinRoot);

  areaLabelsEl = document.getElementById('areaLabels');
  poiLabelsEl = document.getElementById('poiLabels');
  compassNeedle = document.getElementById('compassNeedle');

  buildAtmosphere();
  buildBasemap();
  buildWater();
  buildWall();
  buildRoads();
  buildContours();
  buildPins();
  buildLabels();
  buildProgress();
  applyCamera();
  return true;
}

function buildAtmosphere() {
  const starGeo = new THREE.BufferGeometry();
  const pos = [];
  for (let i = 0; i < 260; i++) {
    const a = Math.random() * Math.PI * 2;
    const r = 55 + Math.random() * 80;
    const y = 6 + Math.random() * 62;
    pos.push(Math.cos(a) * r, y, Math.sin(a) * r);
  }
  starGeo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({
    color: 0x9dc6f5, size: 0.55, map: dotTex, transparent: true, opacity: 0.5,
    blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true
  }));
  stars.renderOrder = -2;
  scene.add(stars);

  const dustGeo = new THREE.BufferGeometry();
  const dpos = [];
  for (let i = 0; i < 120; i++) {
    dpos.push((Math.random() - .5) * MAP_W * 1.1, 1.4 + Math.random() * 12, (Math.random() - .5) * MAP_H * 1.1);
  }
  dustGeo.setAttribute('position', new THREE.Float32BufferAttribute(dpos, 3));
  const dust = new THREE.Points(dustGeo, new THREE.PointsMaterial({
    color: 0x9edbd8, size: 0.14, map: dotTex, transparent: true, opacity: 0.38,
    blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true
  }));
  dust.userData.base = dpos.slice();
  dust.userData.isDust = true;
  dust.renderOrder = 2;
  scene.add(dust);
  scene.userData.dust = dust;

  const under = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTex, color: 0x1e6675, transparent: true, opacity: 0.18,
    blending: THREE.AdditiveBlending, depthWrite: false, depthTest: true
  }));
  under.scale.set(MAP_W * 1.65, MAP_H * 1.65, 1);
  under.position.set(0, -1.6, 0);
  under.renderOrder = -1;
  scene.add(under);

  const warm = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTex, color: 0x754a26, transparent: true, opacity: 0.07,
    blending: THREE.AdditiveBlending, depthWrite: false
  }));
  warm.scale.set(20, 16, 1);
  warm.position.set(1, 0.4, -2);
  mapRoot.add(warm);
}

function clipRing(pts, box) {
  let subject = pts.slice();
  const edges = [
    { test: p => p[0] >= box.lon0, cut: (a, b) => [box.lon0, a[1] + (b[1] - a[1]) * ((box.lon0 - a[0]) / (b[0] - a[0]))] },
    { test: p => p[0] <= box.lon1, cut: (a, b) => [box.lon1, a[1] + (b[1] - a[1]) * ((box.lon1 - a[0]) / (b[0] - a[0]))] },
    { test: p => p[1] >= box.lat0, cut: (a, b) => [a[0] + (b[0] - a[0]) * ((box.lat0 - a[1]) / (b[1] - a[1])), box.lat0] },
    { test: p => p[1] <= box.lat1, cut: (a, b) => [a[0] + (b[0] - a[0]) * ((box.lat1 - a[1]) / (b[1] - a[1])), box.lat1] }
  ];
  for (let e = 0; e < edges.length; e++) {
    if (!subject.length) break;
    const input = subject, edge = edges[e];
    subject = [];
    for (let i = 0; i < input.length; i++) {
      const A = input[i], B = input[(i + 1) % input.length];
      const aIn = edge.test(A), bIn = edge.test(B);
      if (aIn) subject.push(A);
      if (aIn !== bIn) subject.push(edge.cut(A, B));
    }
  }
  return subject;
}

function ringArea(pts) {
  let a = 0;
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i], q = pts[(i + 1) % pts.length];
    a += p[0] * q[1] - q[0] * p[1];
  }
  return Math.abs(a) / 2;
}

function makeShape(clipped) {
  const pts = clipped.map(p => project(p[0], p[1], 0));
  const shape = new THREE.Shape();
  shape.moveTo(pts[0].x, -pts[0].z);
  for (let i = 1; i < pts.length; i++) shape.lineTo(pts[i].x, -pts[i].z);
  shape.closePath();
  return { shape, pts };
}

function buildBasemap() {
  const framePts = [
    new THREE.Vector3(-MAP_W / 2, 0.02, -MAP_H / 2), new THREE.Vector3(MAP_W / 2, 0.02, -MAP_H / 2),
    new THREE.Vector3(MAP_W / 2, 0.02, MAP_H / 2), new THREE.Vector3(-MAP_W / 2, 0.02, MAP_H / 2)
  ];
  const frame = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(framePts), new THREE.LineBasicMaterial({
    color: 0x376e86, transparent: true, opacity: 0.4
  }));
  mapRoot.add(frame);

  const corner = [];
  const cx = MAP_W / 2, cz = MAP_H / 2;
  [[-cx, -cz], [cx, -cz], [cx, cz], [-cx, cz]].forEach(([x, z]) => {
    const sx = x < 0 ? 1 : -1, sz = z < 0 ? 1 : -1;
    corner.push(new THREE.Vector3(x, 0.06, z), new THREE.Vector3(x + sx * 2.4, 0.06, z), new THREE.Vector3(x, 0.06, z + sz * 2.4));
  });
  mapRoot.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(corner), new THREE.LineBasicMaterial({
    color: 0xf4c56a, transparent: true, opacity: 0.25
  })));

  const featureByArea = {};
  DISTRICT_GEO.features.forEach(f => {
    const name = (f.properties && f.properties.name) || '';
    const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
    const color = DIST_PALETTE[name] || 0x101d30;
    const depth = (name === '玄武区' || name === '秦淮区') ? 1.16 : (name === '鼓楼区' || name === '建邺区') ? 1.05 : 0.92;
    polys.forEach(rings => {
      if (!rings || !rings[0]) return;
      const clipped = clipRing(rings[0], BBOX);
      if (clipped.length < 3 || ringArea(clipped) < 0.00005) return;
      const { shape, pts } = makeShape(clipped);
      const geo = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false, curveSegments: 1, steps: 1 });
      geo.rotateX(-Math.PI / 2);
      const c = new THREE.Color(color);
      const topMat = new THREE.MeshStandardMaterial({
        color: c, roughness: 0.87, metalness: 0.1,
        emissive: new THREE.Color(0x030d17), emissiveIntensity: 0.45
      });
      const sideMat = new THREE.MeshBasicMaterial({
        color: 0x12394d, transparent: true, opacity: 0.62
      });
      const mesh = new THREE.Mesh(geo, [topMat, sideMat]);
      mesh.position.y = 0;
      mesh.renderOrder = 0;
      mapRoot.add(mesh);
      districtMeshes.push({ name, mesh, depth });

      const edgePts = pts.map(p => new THREE.Vector3(p.x, depth + 0.018, p.z));
      const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(edgePts), new THREE.LineBasicMaterial({
        color: name === '玄武区' || name === '秦淮区' ? 0x5b9ab8 : 0x437c96,
        transparent: true, opacity: 0.52
      }));
      edge.renderOrder = 1;
      mapRoot.add(edge);
      const basePts = pts.map(p => new THREE.Vector3(p.x, 0.04, p.z));
      const baseEdge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(basePts), new THREE.LineBasicMaterial({
        color: 0x2e6f86, transparent: true, opacity: 0.4
      }));
      baseEdge.renderOrder = 1;
      mapRoot.add(baseEdge);
      if (!featureByArea[name]) featureByArea[name] = { depth };
    });
  });
  scene.userData.featureByArea = featureByArea;
}

function makeRibbon(coords, width, color, opacity, y, glow) {
  const pts = coords.map(p => project(p[0], p[1], 0));
  const positions = [], indices = [];
  const left = [], right = [];
  for (let i = 0; i < pts.length; i++) {
    const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)];
    const dx = b.x - a.x, dz = b.z - a.z;
    const len = Math.hypot(dx, dz) || 1;
    const nx = -dz / len, nz = dx / len;
    const w = width / 2;
    left.push(new THREE.Vector3(pts[i].x + nx * w, 0, pts[i].z + nz * w));
    right.push(new THREE.Vector3(pts[i].x - nx * w, 0, pts[i].z - nz * w));
  }
  for (let i = 0; i < pts.length; i++) {
    positions.push(left[i].x, 0, left[i].z, right[i].x, 0, right[i].z);
  }
  for (let i = 0; i < pts.length - 1; i++) {
    const a = i * 2, b = i * 2 + 1, c = (i + 1) * 2, d = (i + 1) * 2 + 1;
    indices.push(a, b, c, b, d, c);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setIndex(indices);
  const main = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({
    color, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false
  }));
  main.position.y = y;
  main.renderOrder = 3;
  mapRoot.add(main);
  if (glow) {
    const g = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({
      color, transparent: true, opacity: 0.14, side: THREE.DoubleSide,
      depthWrite: false, blending: THREE.AdditiveBlending
    }));
    g.position.y = y - 0.02;
    g.scale.set(1.015, 1, 1.015);
    g.renderOrder = 2;
    mapRoot.add(g);
  }
  const linePts = pts.map(p => new THREE.Vector3(p.x, y + 0.022, p.z));
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(linePts), new THREE.LineBasicMaterial({
    color, transparent: true, opacity: Math.min(0.8, opacity + 0.2)
  }));
  line.renderOrder = 4;
  mapRoot.add(line);
  return main;
}

function buildWater() {
  const yangtze = [
    [118.600, 31.930], [118.620, 31.958], [118.641, 31.990], [118.658, 32.025],
    [118.673, 32.060], [118.696, 32.090], [118.727, 32.112], [118.768, 32.132],
    [118.820, 32.150], [118.885, 32.172], [118.960, 32.200], [119.000, 32.214]
  ];
  makeRibbon(yangtze, 1.55, 0x073546, 0.68, 1.19, true);
  const jiajiang = [
    [118.697, 31.985], [118.712, 32.006], [118.722, 32.030], [118.722, 32.056], [118.710, 32.080]
  ];
  makeRibbon(jiajiang, 0.34, 0x084050, 0.55, 1.19, false);
  const qinhuai = [
    [118.762, 32.020], [118.770, 32.017], [118.777, 32.018], [118.783, 32.020],
    [118.788, 32.020], [118.792, 32.018], [118.797, 32.020]
  ];
  makeRibbon(qinhuai, 0.11, 0x1b6b75, 0.62, 1.22, false);

  const lake = [
    [118.783, 32.067], [118.785, 32.075], [118.790, 32.082], [118.798, 32.085],
    [118.804, 32.082], [118.808, 32.076], [118.807, 32.069], [118.803, 32.064],
    [118.796, 32.061], [118.789, 32.062]
  ];
  const lakePts = lake.map(p => project(p[0], p[1], 0));
  const lakeShape = new THREE.Shape();
  lakeShape.moveTo(lakePts[0].x, -lakePts[0].z);
  lakePts.slice(1).forEach(p => lakeShape.lineTo(p.x, -p.z));
  lakeShape.closePath();
  const lakeGeo = new THREE.ShapeGeometry(lakeShape);
  lakeGeo.rotateX(-Math.PI / 2);
  const lakeMesh = new THREE.Mesh(lakeGeo, new THREE.MeshBasicMaterial({
    color: 0x073a4c, transparent: true, opacity: 0.7, side: THREE.DoubleSide, depthWrite: false
  }));
  lakeMesh.position.y = 1.19;
  lakeMesh.renderOrder = 3;
  mapRoot.add(lakeMesh);
  const lakeLine = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(lakePts.map(p => new THREE.Vector3(p.x, 1.215, p.z))), new THREE.LineBasicMaterial({
    color: 0x4ec9c9, transparent: true, opacity: 0.48
  }));
  mapRoot.add(lakeLine);

  const lakeGlow = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTex, color: 0x2aafb5, transparent: true, opacity: 0.1,
    blending: THREE.AdditiveBlending, depthWrite: false
  }));
  lakeGlow.scale.set(7, 6, 1);
  lakeGlow.position.set(project(118.798, 32.073).x, 1.23, project(118.798, 32.073).z);
  mapRoot.add(lakeGlow);

  const riverPts = [];
  for (let i = 0; i < 110; i++) {
    const t = i / 110;
    const idx = Math.min(yangtze.length - 2, Math.floor(t * (yangtze.length - 1)));
    const local = t * (yangtze.length - 1) - idx;
    const a = yangtze[idx], b = yangtze[idx + 1];
    riverPts.push(project(a[0] + (b[0] - a[0]) * local, a[1] + (b[1] - a[1]) * local, 1.2));
  }
  const flowGeo = new THREE.BufferGeometry();
  const flowPos = [];
  const flowData = [];
  for (let i = 0; i < 80; i++) {
    const t = Math.random();
    const p = riverPts[Math.floor(t * (riverPts.length - 1))];
    const side = (Math.random() - .5) * 1.1;
    flowPos.push(p.x + side * .3, 1.21 + Math.random() * .12, p.z + side);
    flowData.push({ t, speed: 0.018 + Math.random() * 0.025, off: side });
  }
  flowGeo.setAttribute('position', new THREE.Float32BufferAttribute(flowPos, 3));
  const flow = new THREE.Points(flowGeo, new THREE.PointsMaterial({
    color: 0x7df3e7, size: 0.17, map: dotTex, transparent: true, opacity: 0.55,
    blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true
  }));
  flow.userData = { data: flowData, curve: riverPts };
  flow.renderOrder = 5;
  mapRoot.add(flow);
  scene.userData.riverFlow = flow;
}

function buildWall() {
  const wall = [
    [118.7765, 32.0147], [118.7625, 32.0175], [118.7569, 32.0240], [118.7562, 32.0308],
    [118.7576, 32.0390], [118.7535, 32.0485], [118.7580, 32.0550], [118.7685, 32.0580],
    [118.7835, 32.0620], [118.7890, 32.0600], [118.8035, 32.0585], [118.8135, 32.0505],
    [118.8000, 32.0275], [118.7895, 32.0165], [118.7765, 32.0147]
  ];
  makeRibbon(wall, 0.16, 0xd1a45b, 0.72, 1.27, false);
  const pts = wall.map(p => project(p[0], p[1], 0));
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts.map(p => new THREE.Vector3(p.x, 1.35, p.z))), new THREE.LineDashedMaterial({
    color: 0xffd98a, dashSize: 0.46, gapSize: 0.32, transparent: true, opacity: 0.72
  }));
  line.computeLineDistances();
  mapRoot.add(line);

  const gateMat = new THREE.MeshStandardMaterial({
    color: 0xc79a4e, emissive: 0x9c6a20, emissiveIntensity: 1.0, roughness: 0.42, metalness: 0.45
  });
  const gates = [[118.7765, 32.0147], [118.7835, 32.062], [118.8135, 32.0505], [118.7535, 32.0485]];
  const gateGeo = new THREE.BoxGeometry(0.32, 0.55, 0.32);
  gates.forEach(g => {
    const p = project(g[0], g[1], 0);
    const box = new THREE.Mesh(gateGeo, gateMat);
    box.position.set(p.x, 1.55, p.z);
    mapRoot.add(box);
  });
}

function buildRoads() {
  const roads = [
    [[118.813, 32.051], [118.800, 32.047], [118.790, 32.044], [118.784, 32.042]],
    [[118.784, 32.042], [118.775, 32.041], [118.765, 32.041], [118.756, 32.041]],
    [[118.784, 32.042], [118.783, 32.050], [118.780, 32.060]],
    [[118.780, 32.060], [118.784, 32.062], [118.786, 32.070]],
    [[118.780, 32.060], [118.769, 32.063], [118.755, 32.065]],
    [[118.780, 32.060], [118.770, 32.059], [118.758, 32.058]],
    [[118.795, 32.005], [118.795, 32.020], [118.796, 32.035], [118.795, 32.050]],
    [[118.735, 32.006], [118.755, 32.009], [118.775, 32.010], [118.795, 32.010]],
    [[118.784, 32.041], [118.784, 32.030], [118.783, 32.014]],
    [[118.788, 32.041], [118.788, 32.028], [118.788, 32.014]],
    [[118.786, 32.049], [118.776, 32.050], [118.766, 32.050], [118.757, 32.049]],
    [[118.800, 32.057], [118.810, 32.055], [118.821, 32.052]],
    [[118.795, 32.062], [118.802, 32.058], [118.810, 32.053]],
    [[118.795, 32.035], [118.805, 32.030], [118.814, 32.024]],
    [[118.776, 32.027], [118.782, 32.022], [118.789, 32.018]],
    [[118.744, 32.036], [118.752, 32.035], [118.760, 32.033]]
  ];
  roads.forEach(r => {
    makeRibbon(r, 0.075, 0x3a6982, 0.5, 1.2, false);
  });
}

function buildContours() {
  const sets = [
    [118.857, 32.075, 2.4, 1.7, 3],
    [118.960, 32.159, 1.8, 1.3, 2],
    [118.737, 31.915, 1.7, 1.25, 2]
  ];
  sets.forEach(([lon, lat, rx, ry, count]) => {
    for (let k = 1; k <= count; k++) {
      const pts = [];
      const sx = rx * (k / count) * 1.8, sy = ry * (k / count) * 1.8;
      for (let i = 0; i < 28; i++) {
        const a = i / 28 * Math.PI * 2;
        const p = project(lon + Math.cos(a) * sx / KM_LON, lat + Math.sin(a) * sy / 111.32, 0);
        pts.push(new THREE.Vector3(p.x, 1.22, p.z));
      }
      const line = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({
        color: 0x3f8f86, transparent: true, opacity: 0.16
      }));
      line.renderOrder = 2;
      mapRoot.add(line);
    }
    const p = project(lon, lat, 0);
    const glow = new THREE.Sprite(new THREE.SpriteMaterial({
      map: glowTex, color: 0x2e8f7c, transparent: true, opacity: 0.08,
      blending: THREE.AdditiveBlending, depthWrite: false
    }));
    glow.scale.set(5.5, 4.4, 1);
    glow.position.set(p.x, 0.9, p.z);
    mapRoot.add(glow);
  });
}

function buildPins() {
  DATA.pois.forEach((poi, index) => {
    const p = project(poi.lon, poi.lat, 0);
    const h = PIN_HEIGHT[poi.tier] || 3;
    const color = new THREE.Color(DATA.tiers[poi.tier].color);
    const g = new THREE.Group();
    g.position.set(p.x, GROUND_Y, p.z);

    const ring = new THREE.Mesh(new THREE.RingGeometry(0.42, 0.6, 40), new THREE.MeshBasicMaterial({
      color, transparent: true, opacity: 0.82, side: THREE.DoubleSide, depthWrite: false, toneMapped: false
    }));
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.02;
    ring.renderOrder = 8;
    g.add(ring);

    const stemMat = new THREE.MeshBasicMaterial({
      color, transparent: true, opacity: 0.82, depthWrite: false, toneMapped: false
    });
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.026, 0.026, h, 6, 1, true), stemMat);
    stem.position.y = h / 2;
    stem.renderOrder = 9;
    g.add(stem);

    const beam = new THREE.Sprite(new THREE.SpriteMaterial({
      map: beamTex, color, transparent: true, opacity: 0.06,
      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false
    }));
    beam.scale.set(poi.tier === 'S' ? 1.4 : 1.0, h + 0.8, 1);
    beam.position.y = (h + 0.8) / 2;
    beam.renderOrder = 7;
    g.add(beam);

    const gem = new THREE.Mesh(new THREE.OctahedronGeometry(poi.tier === 'S' ? 0.34 : poi.tier === 'A' ? 0.3 : 0.26, 0), new THREE.MeshStandardMaterial({
      color: color, emissive: color, emissiveIntensity: 0.95, metalness: 0.62, roughness: 0.18
    }));
    gem.position.y = h;
    gem.renderOrder = 10;
    g.add(gem);

    const orbit = new THREE.Group();
    orbit.position.y = h;
    const orbitMesh = new THREE.Mesh(new THREE.RingGeometry(0.22, 0.3, 24), new THREE.MeshBasicMaterial({
      color, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthWrite: false, toneMapped: false
    }));
    orbitMesh.rotation.x = -Math.PI / 2;
    orbit.add(orbitMesh);
    orbit.renderOrder = 9;
    g.add(orbit);

    const halo = new THREE.Sprite(new THREE.SpriteMaterial({
      map: glowTex, color, transparent: true, opacity: 0.3,
      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false
    }));
    const baseHalo = poi.tier === 'S' ? 2.0 : poi.tier === 'A' ? 1.6 : 1.35;
    halo.scale.set(baseHalo, baseHalo, 1);
    halo.position.y = h;
    halo.renderOrder = 11;
    g.add(halo);

    const hit = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 0.55, h + 0.7, 8), new THREE.MeshBasicMaterial({
      transparent: true, opacity: 0, depthWrite: false, colorWrite: false
    }));
    hit.position.y = (h + 0.7) / 2;
    hit.userData.poiId = poi.id;
    g.add(hit);
    pickables.push(hit);

    const labelAnchor = new THREE.Vector3(p.x, GROUND_Y + h + 0.62, p.z);
    const pin = { poi, index, group: g, gem, halo, beam, ring, orbit, orbitMesh, stem, baseHalo, labelEl: null, labelVisible: null, phase: index * 0.63 };
    pins.push(pin);
    pinRoot.add(g);
  });
}

function buildLabels() {
  areaAnchors.forEach(([name, lon, lat]) => {
    const el = document.createElement('div');
    el.className = 'area-label';
    el.textContent = name;
    const anchor = new THREE.Vector3(project(lon, lat).x, 1.32, project(lon, lat).z);
    areaLabelsEl.appendChild(el);
    el.userData = { anchor };
    areaAnchors.find(a => a[0] === name);
  });

  const water = [
    { text: '长 江', lon: 118.678, lat: 32.075, rot: -22 },
    { text: '玄 武 湖', lon: 118.798, lat: 32.073, rot: 0 }
  ];
  water.forEach(w => {
    const el = document.createElement('div');
    el.className = 'water-label';
    const span = document.createElement('span');
    span.textContent = w.text;
    span.style.display = 'inline-block';
    span.style.transform = 'rotate(' + w.rot + 'deg)';
    el.appendChild(span);
    el.dataset.anchor = 'water';
    const anchor = new THREE.Vector3(project(w.lon, w.lat).x, 1.36, project(w.lon, w.lat).z);
    el.userData = { anchor };
    poiLabelsEl.appendChild(el);
    waterLabels.push(el);
  });

  const geoLabels = [
    { text: '明城墙', lon: 118.757, lat: 32.033, cls: 'heritage' },
    { text: '紫金山', lon: 118.872, lat: 32.083, cls: 'nature' }
  ];
  geoLabels.forEach(g => {
    const el = document.createElement('div');
    el.className = 'area-label ' + g.cls;
    el.textContent = g.text;
    el.userData = { anchor: new THREE.Vector3(project(g.lon, g.lat).x, 1.38, project(g.lon, g.lat).z) };
    areaLabelsEl.appendChild(el);
  });

  pins.forEach((pin, i) => {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = 'poi-label tier-' + pin.poi.tier;
    el.dataset.id = pin.poi.id;
    el.innerHTML = '<span class="pnum">' + pad2(i + 1) + '</span><span class="pdot"></span><span class="pname">' + pin.poi.name + '</span>';
    el.addEventListener('click', ev => {
      ev.stopPropagation();
      selectPOI(pin.poi.id, { manual: true });
    });
    el.addEventListener('pointerenter', () => setHover(pin.poi.id));
    el.addEventListener('pointerleave', () => setHover(null));
    pin.labelEl = el;
    poiLabelsEl.appendChild(el);
    pin.labelWidth = el.offsetWidth || (pin.poi.name.length * 11 + 44);
  });

  const svg = document.getElementById('leaderLayer');
  if (svg) {
    svg.setAttribute('viewBox', '0 0 ' + mapArea.clientWidth + ' ' + mapArea.clientHeight);
    pins.forEach(pin => {
      const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
      line.setAttribute('stroke', pin.poi.tier === 'S' ? 'rgba(244,197,106,.5)' : pin.poi.tier === 'A' ? 'rgba(255,123,114,.46)' : 'rgba(95,227,210,.4)');
      line.setAttribute('stroke-width', '1');
      line.setAttribute('stroke-dasharray', '2 4');
      line.setAttribute('visibility', 'hidden');
      svg.appendChild(line);
      pin.leaderEl = line;
    });
  }
}

function buildProgress() {
  const box = document.getElementById('tourProgress');
  box.innerHTML = '';
  DATA.pois.forEach(() => {
    const s = document.createElement('span');
    s.className = 'tseg';
    s.innerHTML = '<i></i>';
    box.appendChild(s);
  });
}
