// ── 3D 뷰 — 기체 화면(THREE)에 브이월드 데이터만 얹는다 [globe]
// 기체·카메라·자세·로터는 기체/공간 뷰 그대로다. 여기서는 땅(우리 DEM + 브이월드 위성사진),
// 브이월드 실사 3D 건물(3D Tiles), 항적·미션 선만 world 안에 그린다.
// 이 파일과 cockpit.* 의 [globe] 줄, vendor/3d-tiles 만 지우면 제거된다.
// 타일은 브라우저가 브이월드에서 직접 받는다 — 서버에 저장하지 않는다(약관).
//
// 좌표는 world 와 같다 — x = -동, z = 북, 1 m = G. 높이는 해발(m)을 그대로 쓴다
// (브이월드 건물 바닥이 해발 기준, DEM 과 중앙값 −4 m). 땅 기준점(base)의 지면이 FLOOR 다.
import * as THREE from 'three';
import { TilesRenderer, GLTFExtensionsPlugin, DRACOLoader, KTX2Loader } from '/vendor/3d-tiles/tiles.module.js';

const VW_SAT = (key, z, x, y) => `https://api.vworld.kr/req/wmts/1.0.0/${key}/Satellite/${z}/${y}/${x}.jpeg`;
const VW_BUILDINGS = 'https://cdn.vworld.kr/TDServer/services/map4/TG9ENA.json';
// 🔧 땅 두 겹 — 넓고 거친 판 위에 기체 둘레만 선명한 판
const LAYERS = [
  { zoom: 16, half: 2000, seg: 128 },   // 4 km, ≈ 2 m/px
  { zoom: 18, half: 320, seg: 40 },     // 640 m, ≈ 0.5 m/px
];
const REBUILD_M = 100;   // 홈이 이만큼 옮겨지면 땅을 새로 깐다

export function createGlobe({ parent, camera, renderer, G, FLOOR, demAt, key }) {
  const root = new THREE.Group(); root.visible = false; parent.add(root);
  let base = null;   // { lat, lon, h, kE, kN } — 땅을 깐 기준점
  const layers = [];

  // 위경도·해발 → base 기준 로컬 (x = -동, z = 북)
  const local = (lat, lon, h, out) => out.set(-(lon - base.lon) * base.kE * G, (h - base.h) * G, (lat - base.lat) * base.kN * G);

  function buildLayer({ zoom, half, seg }, order) {
    const n = 2 ** zoom, T = 256, rad = Math.PI / 180;
    const tx = (lon) => (lon + 180) / 360 * n, ty = (lat) => (1 - Math.asinh(Math.tan(lat * rad)) / Math.PI) / 2 * n;
    const dLat = half / base.kN, dLon = half / base.kE;
    const x0 = Math.floor(tx(base.lon - dLon)), x1 = Math.floor(tx(base.lon + dLon));
    const y0 = Math.floor(ty(base.lat + dLat)), y1 = Math.floor(ty(base.lat - dLat));
    const W = x1 - x0 + 1, H = y1 - y0 + 1;
    const c = document.createElement('canvas'); c.width = W * T; c.height = H * T;
    const g = c.getContext('2d');
    g.fillStyle = '#8a8d86'; g.fillRect(0, 0, c.width, c.height);
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
    for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
      const img = new Image(); img.crossOrigin = 'anonymous';
      img.onload = () => { g.drawImage(img, i * T, j * T); tex.needsUpdate = true; };
      img.src = VW_SAT(key, zoom, x0 + i, y0 + j);
    }
    // 판 — DEM 높이로 굽고, 위경도로 사진을 맞춘다
    const N = seg + 1, pos = new Float32Array(N * N * 3), uv = new Float32Array(N * N * 2), v = new THREE.Vector3();
    for (let r = 0; r < N; r++) for (let q = 0; q < N; q++) {
      const lat = base.lat + dLat * (1 - 2 * r / seg), lon = base.lon + dLon * (2 * q / seg - 1);
      const h = demAt(lat, lon);
      local(lat, lon, h == null ? base.h : h, v);
      const k = r * N + q;
      pos.set([v.x, v.y + FLOOR, v.z], k * 3);
      uv.set([(tx(lon) - x0) / W, 1 - (ty(lat) - y0) / H], k * 2);
    }
    const ix = [];
    for (let r = 0; r < seg; r++) for (let q = 0; q < seg; q++) {
      const a = r * N + q, b = a + 1, d = a + N, e = d + 1;
      ix.push(a, b, d, b, e, d);
    }
    const geom = new THREE.BufferGeometry();
    geom.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geom.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    geom.setIndex(ix);
    const mat = new THREE.MeshBasicMaterial({ map: tex, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -order, polygonOffsetUnits: -4 * order });
    const m = new THREE.Mesh(geom, mat); m.renderOrder = -3 + order; m.frustumCulled = false;
    root.add(m);
    return m;
  }

  // 건물 — 브이월드 3D Tiles. 지구 중심 좌표(ECEF)를 base 의 동·북·위로 돌려 world 축척에 맞춘다
  const tiles = new TilesRenderer(VW_BUILDINGS);
  tiles.registerPlugin(new GLTFExtensionsPlugin({
    dracoLoader: new DRACOLoader().setDecoderPath('/vendor/three/addons/libs/draco/gltf/'),
    ktxLoader: new KTX2Loader().setTranscoderPath('/vendor/three/addons/libs/basis/').detectSupport(renderer),
  }));
  tiles.errorTarget = 20;   // 기본 16 — 조금 거칠게
  tiles.setCamera(camera);
  const bG = new THREE.Group(); bG.matrixAutoUpdate = false; bG.add(tiles.group); root.add(bG);

  function rebuild(lat, lon, h) {
    for (const m of layers) { root.remove(m); m.geometry.dispose(); m.material.map.dispose(); m.material.dispose(); }
    layers.length = 0;
    const kN = 111320;
    base = { lat, lon, h, kN, kE: kN * Math.cos(lat * Math.PI / 180) };
    LAYERS.forEach((L, i) => layers.push(buildLayer(L, i)));
    const enu = tiles.ellipsoid.getEastNorthUpFrame(lat * Math.PI / 180, lon * Math.PI / 180, h, new THREE.Matrix4());
    const toWorld = new THREE.Matrix4().set(-G, 0, 0, 0, 0, 0, G, FLOOR, 0, G, 0, 0, 0, 0, 0, 1);
    bG.matrix.multiplyMatrices(toWorld, enu.invert());
    bG.matrixWorldNeedsUpdate = true;
    if (trkPts) setTrack(trkPts);
    if (misPts) setMission(misPts);
  }

  // 항적·미션 — 해발 점 [lat, lon, h]
  const trkLine = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0x8fb0ff }));
  trkLine.frustumCulled = false; root.add(trkLine);
  const misLine = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0xffcf4d }));
  const misDots = new THREE.Points(misLine.geometry, new THREE.PointsMaterial({ color: 0xffcf4d, size: 7, sizeAttenuation: false }));
  misLine.frustumCulled = misDots.frustumCulled = false; root.add(misLine, misDots);
  let trkPts = null, misPts = null;
  function fill(line, pts) {
    const a = new Float32Array(pts.length * 3), v = new THREE.Vector3();
    pts.forEach((p, i) => { local(p[0], p[1], p[2], v); a.set([v.x, v.y, v.z], i * 3); });
    line.geometry.setAttribute('position', new THREE.BufferAttribute(a, 3));
    line.geometry.setDrawRange(0, pts.length);
  }
  function setTrack(pts) { trkPts = pts; if (base) fill(trkLine, pts); }
  function setMission(pts) { misPts = pts; if (base) fill(misLine, pts); }

  return {
    setTrack, setMission,
    showTrack(on) { trkLine.visible = on; },
    setActive(on) { root.visible = on; },
    // 매 프레임 — ref: 홈(없으면 비행장) [lat, lon], hx·hz: world 안의 홈 자리
    step(ref, hx, hz) {
      const hRef = demAt(ref[0], ref[1]);
      if (hRef == null) return;   // DEM 이 아직 안 왔다
      if (!base || Math.hypot((ref[0] - base.lat) * base.kN, (ref[1] - base.lon) * base.kE) > REBUILD_M) rebuild(ref[0], ref[1], hRef);
      root.position.set(hx - (base.lon - ref[1]) * base.kE * G, (base.h - hRef) * G, hz + (base.lat - ref[0]) * base.kN * G);
      root.updateMatrixWorld(true);
      camera.updateMatrixWorld();
      tiles.setResolutionFromRenderer(camera, renderer);
      tiles.update();
    },
  };
}
