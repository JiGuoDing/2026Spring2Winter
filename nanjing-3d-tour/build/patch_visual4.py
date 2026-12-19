
# ---------- part1 ----------
p1=open("nanjing-3d-tour/build/app.part1.js",encoding="utf-8").read()
p1=p1.replace("color, transparent: true, opacity: 0.5, side: THREE.DoubleSide,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false","color, transparent: true, opacity: 0.82, side: THREE.DoubleSide, depthWrite: false, toneMapped: false")
p1=p1.replace("color, transparent: true, opacity: 0.48, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false","color, transparent: true, opacity: 0.82, depthWrite: false, toneMapped: false")
p1=p1.replace("map: beamTex, color, transparent: true, opacity: 0.1,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false","map: beamTex, color, transparent: true, opacity: 0.06,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false")
p1=p1.replace("poi.tier === 'S' ? 1.7 : 1.2, h + 0.8","poi.tier === 'S' ? 1.4 : 1.0, h + 0.8")
p1=p1.replace("new THREE.MeshStandardMaterial({\n      color: 0xfff2d5, emissive: color, emissiveIntensity: 1.3, metalness: 0.62, roughness: 0.18\n    })","new THREE.MeshStandardMaterial({\n      color: color, emissive: color, emissiveIntensity: 0.95, metalness: 0.62, roughness: 0.18\n    })")
p1=p1.replace("color, transparent: true, opacity: 0.35, side: THREE.DoubleSide,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false","color, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthWrite: false, toneMapped: false")
p1=p1.replace("map: glowTex, color, transparent: true, opacity: 0.35,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false","map: glowTex, color, transparent: true, opacity: 0.3,\n      blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false")
p1=p1.replace("color: c.clone().multiplyScalar(0.5), roughness: 0.95, metalness: 0.04","color: c.clone().multiplyScalar(0.68), roughness: 0.95, metalness: 0.04")
p1=p1.replace("const mat = new THREE.LineBasicMaterial({ color: 0x3b6a85, transparent: true, opacity: 0.38 });","const mat = new THREE.LineBasicMaterial({ color: 0x4b7f9b, transparent: true, opacity: 0.5 });")
old_roads="""    [[118.795, 32.005], [118.795, 32.020], [118.796, 32.035], [118.795, 32.050]],
    [[118.735, 32.006], [118.755, 32.009], [118.775, 32.010], [118.795, 32.010]]
  ];"""
new_roads="""    [[118.795, 32.005], [118.795, 32.020], [118.796, 32.035], [118.795, 32.050]],
    [[118.735, 32.006], [118.755, 32.009], [118.775, 32.010], [118.795, 32.010]],
    [[118.784, 32.041], [118.784, 32.030], [118.783, 32.014]],
    [[118.788, 32.041], [118.788, 32.028], [118.788, 32.014]],
    [[118.786, 32.049], [118.776, 32.050], [118.766, 32.050], [118.757, 32.049]],
    [[118.800, 32.057], [118.810, 32.055], [118.821, 32.052]],
    [[118.795, 32.062], [118.802, 32.058], [118.810, 32.053]],
    [[118.795, 32.035], [118.805, 32.030], [118.814, 32.024]],
    [[118.776, 32.027], [118.782, 32.022], [118.789, 32.018]],
    [[118.744, 32.036], [118.752, 32.035], [118.760, 32.033]]
  ];"""
if old_roads not in p1: raise SystemExit("roads missing")
p1=p1.replace(old_roads,new_roads,1)
p1=p1.replace("  buildRoads();\n  buildPins();","  buildRoads();\n  buildContours();\n  buildPins();",1)
old_pins="function buildPins() {"
new_contour="""function buildContours() {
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

function buildPins() {"""
if old_pins not in p1: raise SystemExit("buildPins missing")
p1=p1.replace(old_pins,new_contour,1)
open("nanjing-3d-tour/build/app.part1.js","w",encoding="utf-8").write(p1)

# ---------- part2 ----------
p2=open("nanjing-3d-tour/build/app.part2.js",encoding="utf-8").read()
p2=p2.replace("cameraGoal.dist = poi.tier === 'S' ? 18.8 : poi.tier === 'A' ? 18.2 : 19.6;","cameraGoal.dist = poi.tier === 'S' ? 22.6 : poi.tier === 'A' ? 21.8 : 23.4;",1)
p2=p2.replace("const areaAlpha = cameraState.dist <= 28 ? 0.55 : clamp((cameraState.dist - 25) / 15, 0.55, 1);","const areaAlpha = cameraState.dist <= 28 ? 0.55 : clamp((cameraState.dist - 25) / 15, 0.55, 1);",1)
old_up="""    pin.beam.material.opacity = active ? 0.5 + 0.12 * Math.sin(phase * 2.1) : 0.09;
    pin.halo.material.opacity = active ? 0.88 : 0.26 + 0.06 * Math.sin(phase * 1.2);
    pin.ring.material.opacity = active ? 0.94 : 0.42;
    pin.ring.scale.setScalar(active ? 1.02 + 0.09 * Math.sin(phase * 2.5) : 1);
    pin.orbitMesh.material.opacity = active ? 0.9 : 0.4;
    pin.orbit.rotation.y += dt * (active ? 1.15 : 0.22);
    if (active) {
      pin.halo.scale.setScalar(pin.baseHalo + 0.28 + 0.2 * Math.sin(phase * 3.0));
      pin.gem.scale.setScalar(1 + 0.1 * Math.sin(phase * 2.6));
      pin.gem.material.emissiveIntensity = 1.85 + 0.55 * Math.sin(phase * 2.6);
      pin.stem.material.opacity = 0.75;
    } else {
      pin.halo.scale.setScalar(pin.baseHalo);
      pin.gem.scale.setScalar(1);
      pin.gem.material.emissiveIntensity = 1.05;
      pin.stem.material.opacity = 0.42;
    }"""
new_up="""    pin.beam.material.opacity = active ? 0.32 + 0.06 * Math.sin(phase * 2.1) : 0.055;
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
    }"""
if old_up not in p2: raise SystemExit("updatePins missing")
p2=p2.replace(old_up,new_up,1)
open("nanjing-3d-tour/build/app.part2.js","w",encoding="utf-8").write(p2)
print("visual4 patched")
