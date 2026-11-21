// ── 3D 뷰 — 기체 화면(THREE)에 브이월드 데이터만 얹는다 [globe]
// 기체·카메라·자세·로터는 기체/공간 뷰 그대로다. 여기서는 땅(우리 DEM + 브이월드 위성사진),
// 브이월드 실사 3D 건물(3D Tiles), 항적·미션 선만 world 안에 그린다.
// 이 파일과 cockpit.* 의 [globe] 줄, vendor/3d-tiles 만 지우면 제거된다.
// 타일은 브라우저가 브이월드에서 직접 받는다 — 서버에 저장하지 않는다(약관).
//
// 좌표는 world 와 같다 — x = -동, z = 북, 1 m = G. 높이는 해발(m)을 그대로 쓴다
// (브이월드 건물 바닥이 해발 기준, DEM 과 중앙값 −4 m). 땅 기준점(base)의 지면이 FLOOR 다.
import * as THREE from 'three';
import { TilesRenderer, GLTFExtensionsPlugin, UpdateOnChangePlugin, LRUCache, DRACOLoader, KTX2Loader } from '/vendor/3d-tiles/tiles.module.js?v=2';   // 번들이 바뀌면 올린다 — vendor 는 7일 캐시

// keep — 앱: 백엔드(/vw/)를 거쳐 받은 것을 그 PC 에 계속 둔다 (오프라인). 웹: 브이월드에서 바로
const VW_API = (keep) => keep ? '/vw/api' : 'https://api.vworld.kr';
const VW_CDN = (keep) => keep ? '/vw/cdn' : 'https://cdn.vworld.kr';
// 🔧 땅 두 겹 — 넓고 거친 판 위에 기체 둘레만 선명한 판
const LAYERS = [
  { zoom: 16, half: 2000, seg: 128 },   // 4 km, ≈ 2 m/px
  { zoom: 18, half: 320, seg: 40 },     // 640 m, ≈ 0.5 m/px
];
const REBUILD_M = 100;   // 홈이 이만큼 옮겨지면 땅을 새로 깐다

export function createGlobe({ parent, camera, renderer, G, FLOOR, demAt, key, keep = false }) {
  const root = new THREE.Group(); root.visible = false; parent.add(root);
  let base = null;   // { lat, lon, h, kE, kN } — 땅을 깐 기준점
  const layers = [];
  let imgs = [];     // 받는 중인 위성 타일 — 새로 깔면 끊는다

  // 위경도·해발 → base 기준 로컬 (x = -동, z = 북)
  const local = (lat, lon, h, out) => out.set(-(lon - base.lon) * base.kE * G, (h - base.h) * G, (lat - base.lat) * base.kN * G);

  // hole — 선명한 판이 덮는 자리(반폭 m). 거친 판은 그 안을 비우고 둘레를 낮춰, 높이가 어긋난 곳에서 흐린 판이 뚫고 올라오지 않게 한다
  function buildLayer({ zoom, half, seg }, order, hole) {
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
    tex.anisotropy = 8;   // 공간 뷰와 같게
    // 올리기는 모아서 — 캔버스(최대 ≈26 MB)를 사진 한 장마다 GPU 로 다시 보내지 않는다. 0.25초에 한 번, 마지막 장에 한 번
    let left = W * H, upAt = 0, upT = 0;
    const up = () => { clearTimeout(upT); upT = 0; upAt = performance.now(); tex.needsUpdate = true; };
    const done = () => {
      if (--left === 0) up();
      else if (!upT) upT = setTimeout(up, Math.max(0, 250 - (performance.now() - upAt)));
    };
    for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) {
      const img = new Image(); img.crossOrigin = 'anonymous';
      img.onload = () => { g.drawImage(img, i * T, j * T); done(); };
      img.onerror = done;
      img.src = `${VW_API(keep)}/req/wmts/1.0.0/${key}/Satellite/${zoom}/${y0 + j}/${x0 + i}.jpeg`;
      imgs.push(img);
    }
    tex.userData.stop = () => clearTimeout(upT);
    // 판 — DEM 높이로 굽고, 위경도로 사진을 맞춘다
    const N = seg + 1, pos = new Float32Array(N * N * 3), uv = new Float32Array(N * N * 2), v = new THREE.Vector3();
    for (let r = 0; r < N; r++) for (let q = 0; q < N; q++) {
      const lat = base.lat + dLat * (1 - 2 * r / seg), lon = base.lon + dLon * (2 * q / seg - 1);
      let h = demAt(lat, lon); if (h == null) h = base.h;
      if (hole && Math.max(Math.abs(2 * q / seg - 1), Math.abs(1 - 2 * r / seg)) * half <= hole + 2 * half / seg + 1e-6) h -= 3;
      local(lat, lon, h, v);
      const k = r * N + q;
      pos.set([v.x, v.y + FLOOR, v.z], k * 3);
      uv.set([(tx(lon) - x0) / W, 1 - (ty(lat) - y0) / H], k * 2);
    }
    const ix = [];
    for (let r = 0; r < seg; r++) for (let q = 0; q < seg; q++) {
      const a = r * N + q, b = a + 1, d = a + N, e = d + 1;
      if (hole && Math.max(Math.abs(2 * q / seg - 1), Math.abs(2 * (q + 1) / seg - 1), Math.abs(1 - 2 * r / seg), Math.abs(1 - 2 * (r + 1) / seg)) * half < hole) continue;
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
  const tiles = new TilesRenderer(`${VW_CDN(keep)}/TDServer/services/map4/TG9ENA.json`);
  tiles.registerPlugin(new GLTFExtensionsPlugin({
    dracoLoader: new DRACOLoader().setDecoderPath('/vendor/three/addons/libs/draco/gltf/'),
    ktxLoader: new KTX2Loader().setTranscoderPath('/vendor/three/addons/libs/basis/').detectSupport(renderer),
  }));
  tiles.registerPlugin(new UpdateOnChangePlugin());   // 카메라·건물 자리가 그대로고 받을 것도 없으면 순회를 건너뛴다
  tiles.errorTarget = 20;   // 기본 16 — 조금 거칠게
  // 캐시는 이 렌더러 몫으로 — 기본(공유, 0.3~0.4 GB)은 휴대폰에 크다. 첫 update 전에만 바꿀 수 있다
  const lru = new LRUCache();
  lru.unloadPriorityCallback = tiles.lruCache.unloadPriorityCallback;
  lru.minBytesSize = 100 * 2 ** 20; lru.maxBytesSize = 150 * 2 ** 20;
  tiles.lruCache = lru;
  tiles.setCamera(camera);
  // 건물 모형이 들고 나거나 보였다 숨었다 할 때만 센다 — 콕핏의 화면 비교가 타일 메시를 하나하나 안 뒤진다
  let rev = 0, placed = false;
  const TILE_RETRY_MS = 30000;
  let retryAt = 0;
  addEventListener('online', () => { retryAt = 0; });
  const camV = new THREE.Vector3();
  for (const t of ['load-model', 'dispose-model', 'tile-visibility-change']) tiles.addEventListener(t, () => { rev++; });
  const bG = new THREE.Group(); bG.matrixAutoUpdate = false; bG.add(tiles.group); root.add(bG);

  function rebuild(lat, lon, h) {
    for (const im of imgs) { im.onload = im.onerror = null; im.src = ''; }   // 옛 판의 받는 중인 사진은 끊는다
    imgs = [];
    for (const m of layers) { root.remove(m); m.material.map.userData.stop(); m.geometry.dispose(); m.material.map.dispose(); m.material.dispose(); }
    layers.length = 0;
    const kN = 111320;
    base = { lat, lon, h, kN, kE: kN * Math.cos(lat * Math.PI / 180) };
    LAYERS.forEach((L, i) => layers.push(buildLayer(L, i, i ? 0 : LAYERS[1].half)));
    for (const m of layers) m.visible = bG.visible;
    const enu = tiles.ellipsoid.getEastNorthUpFrame(lat * Math.PI / 180, lon * Math.PI / 180, h, new THREE.Matrix4());
    const toWorld = new THREE.Matrix4().set(-G, 0, 0, 0, 0, 0, G, FLOOR, 0, G, 0, 0, 0, 0, 0, 1);
    bG.matrix.multiplyMatrices(toWorld, enu.invert());
    bG.matrixWorldNeedsUpdate = true;
    trkWrite(0);
    draw();
  }

  // 항적·미션 — 해발 점 [lat, lon, h]
  const trkLine = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0x8fb0ff }));
  trkLine.frustumCulled = false; root.add(trkLine);
  // 미션·RTL — 경로는 화면 픽셀 두께의 띠, 번호 표지는 화면 크기 일정. 건물에 가린 구간은 점선으로 비쳐 보인다
  // 색·표지는 앱과 같다 — --acc·--warn·--ink2, 2D 지도 표지(.mk)
  const ACC = 0x3e6ae1, ACC_DONE = 0xa7b9ef, WARN = 0xd99a06, INK2 = '#383838';
  const FONT = '"Inter", "Apple SD Gothic Neo", "Noto Sans KR", "Malgun Gothic", sans-serif';
  const rgb = (c) => [c >> 16, c >> 8 & 255, c & 255].map((x) => x / 255);
  const lineU = { res: { value: new THREE.Vector2(1, 1) }, pr: { value: 1 } };
  const lineMat = (hidden) => new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, depthFunc: hidden ? THREE.GreaterDepth : THREE.LessEqualDepth,
    uniforms: { ...lineU, hidden: { value: hidden ? 1 : 0 } },
    vertexShader: `
      attribute vec3 b; attribute vec2 e, o, f; attribute vec4 c;
      uniform vec2 res; uniform float pr;
      varying vec2 pA, pB, vf; varying vec4 vc;
      void main() {
        mat4 m = projectionMatrix * modelViewMatrix;
        vec4 A = m * vec4(position, 1.), B = m * vec4(b, 1.);
        if (A.w < .06 && B.w < .06) { gl_Position = vec4(2., 2., 2., 1.); return; }
        if (A.w < .06) A = mix(A, B, (.06 - A.w) / (B.w - A.w));
        else if (B.w < .06) B = mix(B, A, (.06 - B.w) / (A.w - B.w));
        B.xy += o * 2. / res * B.w;
        pA = (A.xy / A.w * .5 + .5) * res; pB = (B.xy / B.w * .5 + .5) * res;
        vec2 d = pB - pA; float L = length(d); d = L > .001 ? d / L : vec2(1., 0.);
        float h = (f.x > 0. ? 11. : c.a + 2.5) * pr;
        vec4 P = e.x < .5 ? A : B;
        P.xy += (d * (e.x * 2. - 1.) + vec2(-d.y, d.x) * e.y) * h * 2. / res * P.w;
        gl_Position = P; vc = c; vf = f;
      }`,
    fragmentShader: `
      uniform float pr, hidden;
      varying vec2 pA, pB, vf; varying vec4 vc;
      void main() {
        vec2 ab = pB - pA, p = gl_FragCoord.xy - pA; float L = length(ab); vec2 d = L > .001 ? ab / L : vec2(1., 0.);
        float t = dot(p, d), v = dot(p, vec2(-d.y, d.x)), q = length(vec2(t - clamp(t, 0., L), v)), hw = vc.a * pr, cs = 1.5 * pr;
        if (hidden < .5 && vf.y > 0. && mod(t, vf.y * 2. * pr) > vf.y * pr) q = hw + cs + 2.;   // RTL 은 끊어 그린다
        float a = 1. - smoothstep(hw + cs - .7, hw + cs + .7, q);
        vec3 col = mix(vc.rgb, vec3(1.), smoothstep(hw - .7, hw + .7, q));
        bool head = false;
        if (vf.x > 0. && L > 40. * pr && t > 0. && t < L) {   // 진행 방향
          float n = max(1., floor(L / (96. * pr))), w = L / n, u = (fract(t / w) - .5) * w;
          float s = max(-(u + 5. * pr), abs(v) - (7. * pr - u) * .62);
          col = mix(vec3(1.), col, smoothstep(cs - .7, cs + .7, s));
          col = mix(vc.rgb, col, smoothstep(-.7, .7, s));
          a = max(a, 1. - smoothstep(cs - .7, cs + .7, s));
          head = s < cs;
        }
        if (hidden > .5) { if (!head && mod(t, 12. * pr) > 6. * pr) discard; a *= .7; }
        if (a < .01) discard;
        gl_FragColor = vec4(col, a);
      }`,
  });
  const matSeen = lineMat(false), matHid = lineMat(true);
  function ribbon(list, order) {
    const P = [], B = [], E = [], C = [], F = [], O = [], I = [];
    list.forEach(({ a, b, w, c, arrow = 0, dash = 0 }, i) => {
      for (const [x, y] of [[0, -1], [0, 1], [1, -1], [1, 1]]) {
        P.push(a.x, a.y, a.z); B.push(b.x, b.y, b.z); E.push(x, y); F.push(arrow, dash); O.push(0, 0); C.push(...rgb(c), w);
      }
      const k = i * 4; I.push(k, k + 1, k + 2, k + 2, k + 1, k + 3);
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
    for (const [n, v, z] of [['b', B, 3], ['e', E, 2], ['f', F, 2], ['c', C, 4], ['o', O, 2]]) g.setAttribute(n, new THREE.Float32BufferAttribute(v, z));
    g.setIndex(I);
    for (const mat of [matHid, matSeen]) { const m = new THREE.Mesh(g, mat); m.frustumCulled = false; m.renderOrder = order; ov.add(m); }
    return g;
  }
  const tex = (w, h, paint) => {
    const c = document.createElement('canvas'); c.width = w * 3; c.height = h * 3;
    const g = c.getContext('2d'); g.scale(3, 3); g.lineJoin = 'round'; g.textAlign = 'center'; g.textBaseline = 'middle';
    paint(g);
    const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
    return t;
  };
  const css = (c) => `#${c.toString(16).padStart(6, '0')}`;
  // 2D 지도 표지와 같은 원 — 흰 바탕·강조색 테두리, 수행 중이면 강조색 바탕. 아래 글자도 같은 모양
  const markTex = (n, label, cur) => tex(44, label == null ? 44 : 56, (g) => {
    g.beginPath(); g.arc(22, 22, 12, 0, Math.PI * 2);
    if (cur) { g.strokeStyle = 'rgba(62,106,225,.3)'; g.lineWidth = 10; g.stroke(); }
    g.strokeStyle = '#fff'; g.lineWidth = 5; g.stroke();
    g.fillStyle = cur ? css(ACC) : '#fff'; g.fill();
    g.strokeStyle = css(ACC); g.lineWidth = 2; g.stroke();
    g.fillStyle = cur ? '#fff' : INK2; g.font = `700 13px ${FONT}`; g.fillText(n, 22, 22.5);
    if (label != null) {
      g.font = `600 11px ${FONT}`;
      const w = g.measureText(label).width + 8;
      g.fillStyle = 'rgba(255,255,255,.9)'; g.beginPath(); g.roundRect(22 - w / 2, 38, w, 16, 4); g.fill();
      g.fillStyle = INK2; g.fillText(label, 22, 46.5);
    }
  });
  const rtlTex = () => tex(44, 26, (g) => {
    g.beginPath(); g.roundRect(4, 3, 36, 20, 10);
    g.strokeStyle = '#fff'; g.lineWidth = 5; g.stroke();
    g.fillStyle = '#fff'; g.fill();
    g.strokeStyle = css(WARN); g.lineWidth = 2; g.stroke();
    g.fillStyle = INK2; g.font = `700 11px ${FONT}`; g.fillText('RTL', 22, 13.5);
  });
  const ringTex = (c) => tex(64, 64, (g) => {
    g.beginPath(); g.arc(32, 32, 26, 0, Math.PI * 2);
    g.strokeStyle = '#fff'; g.lineWidth = 10; g.stroke();
    g.strokeStyle = css(c); g.lineWidth = 5; g.stroke();
    g.fillStyle = '#fff'; g.beginPath(); g.arc(32, 32, 5.5, 0, Math.PI * 2); g.fill();
    g.fillStyle = css(c); g.beginPath(); g.arc(32, 32, 3.5, 0, Math.PI * 2); g.fill();
  });
  const ringAcc = ringTex(ACC), ringWarn = ringTex(WARN);
  const ringGeo = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
  const ov = new THREE.Group(); root.add(ov);
  const stamp = new THREE.Object3D(); ov.add(stamp);   // 콕핏 화면 비교가 보는 값 — 표시가 바뀌면 올린다
  let misPts = null, rtlSegs = null, curSeq = null, marks = [], rings = [], leaders = null, texs = [];
  const isUp = (c) => c === 22 || c === 84, isDown = (c) => c === 21 || c === 85;

  function draw() {
    if (!base) return;
    for (const o of [...ov.children]) {
      if (o === stamp) continue;
      ov.remove(o);
      if (o.isSprite || o.geometry === ringGeo) o.material.dispose(); else o.geometry.dispose();
    }
    for (const t of texs) t.dispose();
    texs = []; marks = []; rings = []; stamp.position.x++;
    const at = (lat, lon, h) => local(lat, lon, h, new THREE.Vector3());
    const gnd = (lat, lon, h) => { const g = demAt(lat, lon), v = at(lat, lon, g == null ? h : g); v.y += FLOOR; return v; };
    const mark = (p, t, w, h, cy, r, order) => {
      const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, sizeAttenuation: false, depthTest: false, transparent: true, toneMapped: false }));
      s.position.copy(p); s.renderOrder = order; s.frustumCulled = false; ov.add(s); texs.push(t);
      marks.push({ p, s, w, h, cy: 1 - cy / h, r, ox: 0, oy: 0 });
    };
    const ring = (p, map = ringAcc) => {
      const m = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ map, transparent: true, depthTest: false, side: THREE.DoubleSide, toneMapped: false }));
      m.position.copy(p); m.renderOrder = 3; m.frustumCulled = false; ov.add(m); rings.push(m);
    };
    const route = [], stems = [];
    let prev = null;
    for (const [lat, lon, h, seq, cmd, n, alt] of misPts || []) {
      const cur = seq === curSeq, done = curSeq != null && seq < curSeq, g = gnd(lat, lon, h), top = at(lat, lon, h), z = cur ? 12 : 10;
      const leg = (a, b) => route.push({ a, b, w: cur ? 3.5 : 2.5, c: done ? ACC_DONE : ACC, arrow: done ? 0 : 1 });
      if (isDown(cmd)) {   // 앞 고도 그대로 와서 그 자리에서 내린다
        if (prev) { const over = top.clone(); over.y = prev.y; leg(prev, over); leg(over, g); }
        ring(g); mark(g, markTex(n, '착륙', cur), 44, 56, 22, 24, z);
        prev = g;
        continue;
      }
      if (prev) leg(prev, top); else if (isUp(cmd)) leg(g, top);
      if (isUp(cmd)) { ring(g); mark(top, markTex(n, '이륙', cur), 44, 56, 22, 24, z); }
      else {
        stems.push({ a: top, b: g, w: 1, c: ACC }); ring(g);
        mark(top, markTex(n, alt == null ? null : `${alt} m`, cur), 44, alt == null ? 44 : 56, 22, alt == null ? 18 : 24, z);
      }
      prev = top;
    }
    const back = [];
    for (const seg of rtlSegs || []) {
      if (!seg.length) continue;
      const pts = seg.map((p) => at(p[0], p[1], p[2])), e = seg[seg.length - 1];
      pts.slice(1).forEach((b, i) => back.push({ a: pts[i], b, w: 2.5, c: WARN, arrow: 1, dash: 9 }));
      mark(pts[0], rtlTex(), 44, 26, 13, 20, 9);
      ring(gnd(e[0], e[1], e[2]), ringWarn);
    }
    if (stems.length) ribbon(stems, 4);
    if (back.length) ribbon(back, 5);
    if (route.length) ribbon(route, 6);
    leaders = marks.length ? ribbon(marks.map((m) => ({ a: m.p, b: m.p, w: 1, c: ACC })), 8) : null;
  }

  // 매 프레임 — 표지·땅 표시를 화면 크기 일정으로, 가까운 표지는 서로 밀어 겹치지 않게 (밀린 만큼 연결선)
  const sz = new THREE.Vector2(), lv = new THREE.Vector3();
  function layout() {
    renderer.getDrawingBufferSize(lineU.res.value);
    lineU.pr.value = renderer.getPixelRatio();
    renderer.getSize(sz);
    const k = 2 / (camera.projectionMatrix.elements[5] * sz.y);
    for (const r of rings) {
      lv.copy(r.position).applyMatrix4(root.matrixWorld).applyMatrix4(camera.matrixWorldInverse);
      r.scale.setScalar(Math.max(0.001, 38 * k * -lv.z));
    }
    const live = [];
    for (const m of marks) {
      lv.copy(m.p).applyMatrix4(root.matrixWorld).applyMatrix4(camera.matrixWorldInverse);
      m.ox = m.oy = 0;
      m.s.scale.set(m.w * k, m.h * k, 1);
      if (lv.z >= 0) continue;
      lv.applyMatrix4(camera.projectionMatrix);
      m.x = (lv.x + 1) * sz.x / 2; m.y = (lv.y + 1) * sz.y / 2; live.push(m);
    }
    for (let n = 0; n < 10; n++) for (let i = 0; i < live.length; i++) for (let j = i + 1; j < live.length; j++) {
      const a = live[i], b = live[j], min = a.r + b.r;
      let dx = b.x + b.ox - a.x - a.ox, dy = b.y + b.oy - a.y - a.oy, d = Math.hypot(dx, dy);
      if (d >= min) continue;
      if (d < 0.01) { dx = 1; dy = 0; d = 1; }
      const f = (min - d) / 2 / d;
      a.ox -= dx * f; a.oy -= dy * f; b.ox += dx * f; b.oy += dy * f;
    }
    const o = leaders && leaders.attributes.o, pr = lineU.pr.value;
    let moved = false;
    marks.forEach((m, i) => {
      m.s.center.set(0.5 - m.ox / m.w, m.cy - m.oy / m.h);
      if (o && (Math.abs(o.getX(i * 4) - m.ox * pr) > 0.25 || Math.abs(o.getY(i * 4) - m.oy * pr) > 0.25)) {
        moved = true;
        for (let v = 0; v < 4; v++) o.setXY(i * 4 + v, m.ox * pr, m.oy * pr);
      }
    });
    if (moved) o.needsUpdate = true;
  }
  // 항적은 뒤에 붙이기만 한다 — 버퍼를 넉넉히 잡아 두고 새 점만 바꿔 쓴다. 다 차면 두 배로
  const trkPts = [], trkV = new THREE.Vector3();
  let trkA = new THREE.BufferAttribute(new Float32Array(3 * 4096), 3).setUsage(THREE.DynamicDrawUsage);
  trkLine.geometry.setAttribute('position', trkA); trkLine.geometry.setDrawRange(0, 0);
  function trkWrite(from) {
    if (!base) return;
    const n = trkPts.length;
    if (n * 3 > trkA.array.length) {
      const a = new Float32Array(Math.max(n * 3, trkA.array.length * 2));
      a.set(trkA.array.subarray(0, from * 3));
      trkLine.geometry.dispose();   // 옛 GPU 버퍼를 놓는다
      trkA = new THREE.BufferAttribute(a, 3).setUsage(THREE.DynamicDrawUsage);
      trkLine.geometry.setAttribute('position', trkA);
    } else if (n > from) trkA.addUpdateRange(from * 3, (n - from) * 3);
    for (let i = from; i < n; i++) { const p = trkPts[i]; local(p[0], p[1], p[2], trkV); trkA.setXYZ(i, trkV.x, trkV.y, trkV.z); }
    if (n > from) trkA.needsUpdate = true;
    trkLine.geometry.setDrawRange(0, n);
  }
  function setTrack(pts) { trkPts.length = 0; trkPts.push(...pts); trkWrite(0); }
  function addTrack(pts) { const k = trkPts.length; trkPts.push(...pts); trkWrite(k); }
  function setMission(pts) { misPts = pts; draw(); }
  function setRtl(segs) { rtlSegs = segs; draw(); }
  function setCur(seq) { curSeq = seq ?? null; draw(); }

  return {
    setTrack, addTrack, setMission, setRtl, setCur,
    showTrack(on) { trkLine.visible = on; },
    // 끌 때 — 받은 건물은 두고, 줄 서 있거나 받는·푸는 중인 것만 버린다. 켤 때는 한 번 다시 순회
    setActive(on) {
      root.visible = on;
      if (on) tiles.dispatchEvent({ type: 'needs-update' });
      else for (const t of [...tiles.loadingTiles]) tiles.lruCache.remove(t);
    },
    tiles: tiles.group,   // 콕핏 화면 비교는 여기서 멈추고 rev 만 본다
    rev: () => rev,
    // 매 프레임, 기체 행렬 갱신 전 — ref: 홈(없으면 비행장) [lat, lon], hx·hz: world 안의 홈 자리
    place(ref, hx, hz) {
      const hRef = demAt(ref[0], ref[1]);
      placed = hRef != null;
      if (!placed) return;   // DEM 이 아직 안 왔다
      if (!base || Math.hypot((ref[0] - base.lat) * base.kN, (ref[1] - base.lon) * base.kE) > REBUILD_M) rebuild(ref[0], ref[1], hRef);
      root.position.set(hx - (base.lon - ref[1]) * base.kE * G, (base.h - hRef) * G, hz + (base.lat - ref[0]) * base.kN * G);
    },
    // 매 프레임, 카메라를 맞춘 뒤 — 행렬은 콕핏이 craft.updateMatrixWorld 로 이미 갱신했다
    update() {
      if (!placed) return;
      camera.updateMatrixWorld();
      // 카메라가 그 자리 지면 밑이면 땅·건물을 숨긴다 — 밑에서는 기체·꼬리·항적·미션만 보인다
      root.worldToLocal(camV.setFromMatrixPosition(camera.matrixWorld));
      const g = demAt(base.lat + camV.z / G / base.kN, base.lon - camV.x / G / base.kE);
      const show = camV.y >= FLOOR + ((g == null ? base.h : g) - base.h) * G;
      if (bG.visible !== show) { bG.visible = show; for (const m of layers) m.visible = show; }
      tiles.setResolutionFromRenderer(camera, renderer);
      // 실패한 타일은 라이브러리가 다시 받지 않는다 — 망이 바뀌면 건물이 빠진 채로 남는다
      if ((tiles.stats.failed || tiles.rootLoadingState === -1) && performance.now() >= retryAt) {
        retryAt = performance.now() + TILE_RETRY_MS;
        tiles.resetFailedTiles();
        tiles.dispatchEvent({ type: 'needs-update' });   // UpdateOnChangePlugin 이 순회를 건너뛰지 않게
      }
      tiles.update();
      layout();
    },
  };
}
