// 콕핏 — 3D 기체 + 실시간 + 부품 + 비행 전 점검.
//
// 모델은 web/model/striver.py(Blender)가 만든 /model/striver.glb.
// 좌표: +z 기수, +y 위, 단위 m, 좌익 +x. 노드 이름으로 부품을 찾는다 —
// rotor_*, prop_nose, aileron_L/R, elevator_L/R, rudder, hatch_F/R, bay_*, in_*.
//
// 🔴 판정은 여기서 하지 않는다. 점검은 /api/preflight/stream 이 준 level·verdict
//    를 그대로 그린다 (임계값은 preflight.py 한 곳).
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const $ = (id) => document.getElementById(id);
const txt = (id, s) => { const e = $(id); if (e && e.textContent !== s) e.textContent = s; };
const html = (id, s) => { const e = $(id); if (e && e.innerHTML !== s) e.innerHTML = s; };
const num = (v, n = 0) => (v == null || !Number.isFinite(v)) ? '—' : v.toFixed(n);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const lvl = (v, warn, bad, low = true) => v == null ? '' : low ? (v < bad ? 'bad' : v < warn ? 'warn' : '') : (v > bad ? 'bad' : v > warn ? 'warn' : '');
const mins = (s) => s == null ? '—' : s < 60 ? `${Math.round(s)}초` : `${Math.floor(s / 60)}분 ${String(Math.round(s % 60)).padStart(2, '0')}초`;

let S = { live: false, d: {} };   // /api/live/state
let R = null;                      // 비행 기록 요약
let tab = null;                    // 아무 탭도 안 고른 것이 기본 — 정보 카드·타일 없이 기체만
let sel = null;                    // 고른 탑재칸
let mode = '3d';                   // 3d | map
// 로그 재생 상태 — 첫 frame() 이 모듈 평가 중에 돌므로 여기서 먼저 만든다
const pb = { on: false, t: 0, dur: 0, rate: 1, playing: false, last: 0, name: '', timer: 0, seeking: false, when: '', fl: null, req: 0 };
const D = () => (S.live ? (S.d || {}) : {});
// SHADEX 데스크톱 앱 모드(?app=1) — 앱 전용 요소·타일 주소는 전부 이것으로 가른다. 웹은 그대로.
const APP = new URLSearchParams(location.search).get('app') === '1';
// ku·gram 의 원격 앱 — 화면은 rim3 앱과 같고, 데이터는 rim3 에서 받는다. rim3 업링크를 아끼려고
// 실시간 상태는 초당 2번만 묻고, 창이 가려져 있으면(최소화·다른 데스크톱) 아예 묻지 않는다.
const REMOTE = APP && new URLSearchParams(location.search).get('remote') === '1';
// 앱 — 큰 속도 숫자를 누르면 m/s ↔ km/h. 고른 단위는 이 PC 에 남긴다
let SPD_KMH = false;
if (APP) {
  try { SPD_KMH = localStorage.getItem('spdUnit') === 'kmh'; } catch {}
  const u = () => { document.getElementById('spdU').textContent = SPD_KMH ? 'km/h' : 'm/s'; };
  u();
  const box = document.getElementById('spdBox'); box.style.cursor = 'pointer';
  box.addEventListener('click', () => { SPD_KMH = !SPD_KMH; try { localStorage.setItem('spdUnit', SPD_KMH ? 'kmh' : 'ms'); } catch {} u(); });
}
const idle = () => REMOTE && document.hidden;
let appOn = false;   // appInit 이 끝났나 — 첫 render() 는 앱 상태(LINK 등)가 만들어지기 전에 돈다

// ── 부품 — components/*/README.md 에서 옮긴 요약 ─────────────────────
const BAYS = {
  vtol: { name: 'VTOL 모터', hatch: null, outside: true, view: 'pwr', rows: [
    ['모터', 'MFE M4112 KV460 × 4'],
    ['ESC', 'MFE ESC 650 · 6S 50 A × 4'],
    ['회전', '좌전·우후 CW · 우전·좌후 CCW'] ] },
  head: { name: '기수', hatch: 'hatch_F', rows: [
    ['크루즈 모터', 'MFE X4120 KV430'],
    ['크루즈 ESC', 'MFE ESC 6100 · 6S 100 A · 85 g'],
    ['프롭', '2엽 견인식'] ] },
  battery: { name: '배터리', hatch: 'hatch_F', rows: [
    ['배터리', 'Fullymax 6S 16,000 mAh'],
    ['정격', '22.2 V · 25C (400 A)'],
    ['무게', '2,150 g · XT90-S'] ] },
  power: { name: '배전', hatch: 'hatch_F', rows: [
    ['전원 모듈', 'Holybro PM08-CAN · 200 A'],
    ['배전판', 'Holybro PDB 300A'],
    ['서보 전원', 'MFE UBEC 3–14S · 10 A'] ] },
  payload: { name: '탑재', hatch: 'hatch_R', rows: [
    ['탑재칸', '220 × 150 × 110 mm'],
    ['최대 탑재', '1 kg'],
    ['페이로드', 'SDR 신호정보 장비'] ] },
  fc: { name: 'FC', hatch: 'hatch_R', rows: [
    ['비행제어기', 'Holybro Pixhawk 6C Mini'],
    ['펌웨어', 'PX4 v1.17.0'],
    ['수신기', 'RadioMaster RP4TD-M · ELRS 2.4 GHz'] ] },
  gps: { name: 'GPS', hatch: null, outside: true, rows: [
    ['GPS', 'Holybro M10N · u-blox M10'],
    ['컴퍼스', 'IST8310'],
    ['정확도', '2.0 m CEP'] ] },
  // 분해되는 기체 구조 — 좌우 한 쌍은 분해도 전체 시점, 수직꼬리는 그쪽으로 물러서서(wide)
  wing: { name: '날개', hatch: null, view: 'explode', rows: [
    ['주 탄소튜브', 'φ12 × 900 mm'],
    ['보조 탄소튜브', 'φ10 × 530 mm'],
    ['동체 결합', '9+2 커넥터 · 공구 없이 분리'],
    ['날개 터미널', 'MFE FDZ Mini × 2'] ] },
  arm: { name: '로터암', hatch: null, outside: true, view: 'explode', rows: [
    ['길이', '744 mm'],
    ['구조', '20 mm 카본 각튜브'],
    ['결합', '날개 탄소튜브에 밀착 · 통째 분리'] ] },
  tail: { name: '수직꼬리', hatch: null, wide: true, rows: [
    ['결합', '5점 퀵릴리즈'],
    ['커넥터', '9핀 금도금'],
    ['러더 서보', 'MFE S3054'] ] },
  htail: { name: '수평꼬리', hatch: null, view: 'explode', rows: [
    ['결합', '원터치 퀵릴리즈'],
    ['승강타', '좌우 독립 서보 × 2'],
    ['서보', 'MFE S3054'] ] },
  servo: { name: '서보', hatch: null, view: 'explode', rows: [
    ['서보', 'MFE S3054 × 5'],
    ['토크', '3.6 kgf·cm · 6.0 V'],
    ['속도', '0.13 s/60° · 6.0 V'],
    ['무게', '23 g'] ] },
};
// 부품 탭 분해도 — part_* 노드를 이만큼 벌린다 (m, glTF: +x 좌익, +y 위, +z 기수). 앞 순서부터 빠진다.
const EXPLODE = [
  ['hatch_F', [0, 0.27, 0]], ['hatch_R', [0, 0.27, 0]], ['hatch_B', [0, -0.12, 0]], ['gps', [0, 0.1, 0]],
  ['battery', [0, 0.14, 0]], ['power', [0, 0.08, 0]], ['payload', [0, 0.17, 0]], ['fc', [0, 0.12, 0]], ['sdr', [0, -0.26, 0]],
  ['head', [0.13, 0.02, 0]],
  ['wspar_L', [-0.2, 0, 0]], ['wspar_R', [0.2, 0, 0]],
  ['wsvh_L', [0, -0.16, 0]], ['wsvh_R', [0, -0.16, 0]], ['wsvs_L', [0, -0.05, 0]], ['wsvs_R', [0, -0.05, 0]],
  ['wsv_L', [0, -0.08, 0]], ['wsv_R', [0, -0.08, 0]], ['wsvhorn_L', [0, 0, -0.035]], ['wsvhorn_R', [0, 0, -0.035]],
  ['wtermh_L', [0, -0.16, 0]], ['wtermh_R', [0, -0.16, 0]], ['wterms_L', [0, -0.05, 0]], ['wterms_R', [0, -0.05, 0]],
  ['wterm_L', [0, -0.08, 0]], ['wterm_R', [0, -0.08, 0]],
  ['wail_L', [0, 0, -0.07]], ['wail_R', [0, 0, -0.07]], ['hel_L', [0, 0, -0.06]], ['hel_R', [0, 0, -0.06]],
  ['hsv_L', [0, -0.07, 0]], ['hsv_R', [0, -0.07, 0]], ['hsvhorn_L', [0, 0, -0.03]], ['hsvhorn_R', [0, 0, -0.03]],
  ['tsv', [-0.07, 0, 0]], ['tsvs', [-0.04, 0, 0]], ['trud', [0, 0, -0.06]],
  ['amot_LF', [0, 0.07, 0]], ['amot_LB', [0, 0.07, 0]], ['amot_RF', [0, 0.07, 0]], ['amot_RB', [0, 0.07, 0]],
  ['arot_LF', [0, 0.06, 0]], ['arot_LB', [0, 0.06, 0]], ['arot_RF', [0, 0.06, 0]], ['arot_RB', [0, 0.06, 0]],
  ['aesc_LF', [0, -0.07, 0]], ['aesc_LB', [0, -0.07, 0]], ['aesc_RF', [0, -0.07, 0]], ['aesc_RB', [0, -0.07, 0]],
  ['prop', [0, 0, 0.27]], ['nose', [0, 0, 0.14]],
  ['wing_L', [0.3, 0.05, 0]], ['wing_R', [-0.3, 0.05, 0]],
  ['arm_L', [0.3, -0.16, 0]], ['arm_R', [-0.3, -0.16, 0]],
  ['tail', [0, 0, -0.28]], ['htail_L', [0.2, 0, -0.4]], ['htail_R', [-0.2, 0, -0.4]],
];
const parts = [];           // { node, off, base }
const xwires = [];
const XWIRE = /^(in_power_(bat|esc)[rk]|in_fc_can[rk]|in_fc_telem1|in_fc_ribbon\d|in_sdr_coax|in_payload_(usb3|fcline)|in_head_mw\d|wd_[LR]_pushrod|hd_[LR]_pushrod|rudder_servo_rod)$/;
const ex = { t: 0 };        // 0 조립 ~ 1 분해
// 점검 묶음 → 기체 부위. 소프트웨어 설정(failsafe·미션 등)은 부위가 없다.
const PF_BAY = {
  'GPS·추정': ['gps'], '전원': ['battery', 'power'], '센서': ['fc'], '링크': ['fc'],
  '기체 상태': ['fc'], 'FC 자신의 말': ['fc'], '파라미터': ['fc'], 'ARM 조건': ['fc'],
  '회로차단기': ['fc'], '기록': ['fc'],
};
const LV_COLOR = { ok: 0x1f9d55, warn: 0xd99a06, blk: 0xdc2626, info: 0x828284 };
const LV_RANK = { info: 0, ok: 1, warn: 2, blk: 3 };

// ── 3D ───────────────────────────────────────────────────────────────
const canvas = $('view');
let renderer = null;
try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); } catch { canvas.style.display = 'none'; }

const scene = new THREE.Scene(); scene.matrixWorldAutoUpdate = false;   // 행렬은 sceneChanged 가 그리기 직전에 갱신한다
const camera = new THREE.PerspectiveCamera(26, 1, 0.05, 600);   // 높이 뜨면 먼 땅까지 보인다
const craft = new THREE.Group();      // 사용자가 끌어 돌리는 것
const flyG = new THREE.Group();       // 첫 화면에서 날아가는 것
const attitude = new THREE.Group();   // 실시간 자세
flyG.add(attitude); craft.add(flyG); scene.add(craft);

scene.add(new THREE.HemisphereLight(0xffffff, 0xdedee3, 1.5));
const sun = new THREE.DirectionalLight(0xffffff, 2.2);
sun.position.set(1.4, 3.4, 1.8); sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048); sun.shadow.radius = 6; sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.01;
Object.assign(sun.shadow.camera, { left: -1.4, right: 1.4, top: 1.4, bottom: -1.4, near: 0.5, far: 8 });
scene.add(sun);
const fill = new THREE.DirectionalLight(0xf2f4ff, 0.9); fill.position.set(-2.5, 1.2, -1.5); scene.add(fill);
const front = new THREE.DirectionalLight(0xffffff, 0.5); front.position.set(0, 0.6, 3); scene.add(front);

const FLOOR = -0.125;
// ── 땅 — 홈(이륙한 자리)에 고정된 바닥 ─────────────────────────────────
// 기체는 화면 가운데 그대로 있고, 땅이 고도만큼 내려가고 이동한 만큼 뒤로 흐른다.
// 땅·홈·고도는 **한 축척**이다 — 무대 1 = 실제 4 m. 따로 줄이면 홈이 땅 위에서
// 미끄러지고(가까워질수록 제자리를 찾아가는 것처럼 보인다) 높이·속도감이 죽는다.
// world 는 craft 안에 있어 사용자가 돌린 시점을 따르고, 기수 방향만큼 돈다 —
// world 좌표는 +z 북, -x 동.
const world = new THREE.Group(); craft.add(world);
const G = 0.25, GRID = 4.8;   // 무대/m, 격자 판 한 변 (격자 한 칸 = 1 m, 굵은 선 = 4 m)
let grid, floorY = FLOOR;
{ // 격자 — 25 cm 칸, 1 m 마다 진하게. 무늬는 땅을 따라 흐르고(map), 흐려지는 테두리는 기체 밑에 남는다(alphaMap)
  const T = 256, c = document.createElement('canvas'); c.width = c.height = T;
  const x = c.getContext('2d');
  x.fillStyle = 'rgb(204,205,213)'; x.fillRect(0, 0, T, T);
  for (let k = 0; k < 4; k++) {
    x.strokeStyle = k ? 'rgba(110,112,126,.24)' : 'rgba(96,98,112,.50)';
    x.lineWidth = k ? 1.5 : 2.4;
    const v = k * T / 4 + (k ? 0 : 1.2);
    x.beginPath(); x.moveTo(v, 0); x.lineTo(v, T); x.moveTo(0, v); x.lineTo(T, v); x.stroke();
  }
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  const N = 512, a = document.createElement('canvas'); a.width = a.height = N;
  const y = a.getContext('2d'), g = y.createRadialGradient(N / 2, N / 2, N * 0.22, N / 2, N / 2, N * 0.49);
  g.addColorStop(0, '#fff'); g.addColorStop(1, '#000');
  y.fillStyle = g; y.fillRect(0, 0, N, N);
  grid = new THREE.Mesh(new THREE.PlaneGeometry(GRID, GRID),
    new THREE.MeshBasicMaterial({ map: tex, alphaMap: new THREE.CanvasTexture(a), transparent: true, depthWrite: false }));
  grid.rotation.x = -Math.PI / 2; grid.position.y = FLOOR - 0.001; grid.renderOrder = -1; world.add(grid);
}
// 홈 — 바닥의 H 패드와, 기체 높이까지 서는 가는 선 (멀리서도 보이게)
const homeG = new THREE.Group(); homeG.visible = false; world.add(homeG);
{
  const N = 256, c = document.createElement('canvas'); c.width = c.height = N;
  const x = c.getContext('2d');
  x.fillStyle = 'rgba(255,255,255,.92)'; x.beginPath(); x.arc(N / 2, N / 2, N / 2 - 4, 0, Math.PI * 2); x.fill();
  x.strokeStyle = '#3e6ae1'; x.lineWidth = 12; x.beginPath(); x.arc(N / 2, N / 2, N / 2 - 12, 0, Math.PI * 2); x.stroke();
  x.fillStyle = '#171a20'; x.font = '800 150px Inter, sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
  x.fillText('H', N / 2, N / 2 + 8);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const pad = new THREE.Mesh(new THREE.CircleGeometry(0.18, 48), new THREE.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false }));
  pad.name = 'pad'; pad.rotation.x = -Math.PI / 2; pad.position.y = FLOOR + 0.002; pad.renderOrder = 0; homeG.add(pad);
}
const ground = new THREE.Mesh(new THREE.PlaneGeometry(10, 10), new THREE.ShadowMaterial({ opacity: 0.24 }));
ground.rotation.x = -Math.PI / 2; ground.position.y = FLOOR; ground.receiveShadow = true; scene.add(ground);
let blob;
{ // 접지 그림자 — 기체 밑이 가장 진하고 바깥으로 사라진다
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const x = c.getContext('2d'), gr = x.createRadialGradient(128, 128, 0, 128, 128, 128);
  gr.addColorStop(0, 'rgba(30,30,40,.42)'); gr.addColorStop(.5, 'rgba(30,30,40,.14)'); gr.addColorStop(1, 'rgba(30,30,40,0)');
  x.fillStyle = gr; x.fillRect(0, 0, 256, 256);
  blob = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 1.8), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
  blob.rotation.x = -Math.PI / 2; blob.position.y = FLOOR + 0.001; craft.add(blob);
}

if (renderer) {
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.0;
  // 금속 재질이 비칠 환경 — 밝은 스튜디오
  const pm = new THREE.PMREMGenerator(renderer);
  const env = new THREE.Scene();
  env.background = new THREE.Color(0xf0f0f3);
  const panel = (w, h, pos, s) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide })); m.position.set(...pos); m.lookAt(0, 0, 0); m.material.color.multiplyScalar(s); env.add(m); };
  panel(6, 2, [0, 5, 0], 2.2); panel(3, 3, [5, 2, 3], 1.4); panel(3, 3, [-5, 1, -2], 1.0);
  const floorM = new THREE.Mesh(new THREE.PlaneGeometry(20, 20), new THREE.MeshBasicMaterial({ color: 0x9a9aa0, side: THREE.DoubleSide }));
  floorM.rotation.x = -Math.PI / 2; floorM.position.y = -2; env.add(floorM);
  scene.environment = pm.fromScene(env, 0.04).texture;
  scene.environmentIntensity = 0.6;
}

// 모델이 오기 전까지 비어 있다 — 없으면 해당 동작만 건너뛴다
const rotors = {};          // LF/RF/LB/RB → { node, dir, v, disc }
// 색 지도 — 파랑 → 청록 → 초록 → 노랑 → 빨강
const CMAP = [[0.13, 0.29, 0.80], [0.10, 0.66, 0.86], [0.24, 0.78, 0.45], [0.96, 0.84, 0.22], [0.88, 0.27, 0.17]];
function cmap(t) { t = Math.max(0, Math.min(1, t)) * (CMAP.length - 1); const i = Math.min(CMAP.length - 2, Math.floor(t)), f = t - i, a = CMAP[i], b = CMAP[i + 1]; return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]; }
let nose = null, anchors = {};
const surfaces = {};        // AL/AR/EL/ER/R → { node, base }
const hatches = {};         // hatch_F/R → { node, base, t }
const bays = {};            // gps/battery/... → { look, a } — 점검에서 문제가 난 부위의 실제 부품 메시(색을 바꾼다)
const skin = [];            // 반투명이 되는 겉면 재질
let skinT = 0;              // 0 불투명 ~ 1 반투명
let shellT = 0;             // 부품 탭 — 동체 껍데기·해치만 비친다 (안쪽 부품이 보이게)
const SHELL = /^(fuselage$|hatch_[FR]$|belly)/;
const discMat = new THREE.MeshBasicMaterial({ color: 0x5a5d63, transparent: true, opacity: 0, side: THREE.DoubleSide, forceSinglePass: true, depthWrite: false });
function addDisc(node, R) {
  const d = new THREE.Mesh(new THREE.CircleGeometry(R, 64), discMat.clone());
  d.rotation.x = -Math.PI / 2; node.add(d); return d;
}
// 동체·날개와 그 위의 표식 — 칸을 열면 비친다
const SKIN = /^(fuselage|wing|wing_mid|wing_tip|center_panel|root_band|boom_|belly|registration|name|panel_seam|hatch_l|hatch_r|servo_|hinge_|clamp_|vtail|htail|ht_root)/;

// ── 모델 두 벌 — 평소에는 겉모습만 있는 가벼운 striver.glb, 부품 탭을 처음 열 때 안쪽·분해 단위가
// 있는 striver_parts.glb 를 받아 바꿔 낀다. 화면 코드는 rotors·bays… 전역을 보므로 모델마다 묶음을
// 만들어 두고(setupModel) 쓰는 쪽을 갈아 끼운다(useModel).
let extCtx = null, partsCtx = null, active = null, partsLoading = false;
function clearActive() {
  for (const o of [rotors, surfaces, hatches, bays]) for (const k of Object.keys(o)) delete o[k];
  skin.length = 0; parts.length = 0; xwires.length = 0; nose = null; anchors = {};
}
function useModel(c) {
  clearActive();
  Object.assign(rotors, c.rotors); Object.assign(surfaces, c.surfaces); Object.assign(hatches, c.hatches); Object.assign(bays, c.bays);
  skin.push(...c.skin); parts.push(...c.parts); xwires.push(...c.xwires); nose = c.nose; anchors = c.anchors;
  for (const x of [extCtx, partsCtx]) if (x) x.root.visible = x === c;
  active = c;
}
function setupModel(m) {
  clearActive();
  // 꼬리 — 모델 맨 뒤. 높이는 맨 뒤 5 cm 정점들의 가운데 (동체 중심선이 아니라 꼬리날개에 붙게)
  m.updateMatrixWorld(true);
  const tailZ = new THREE.Box3().setFromObject(m).min.z;
  let tailY0 = Infinity, tailY1 = -Infinity;
  { const v = new THREE.Vector3();
    m.traverse((o) => {
      if (!o.isMesh) return;
      const pa = o.geometry.attributes.position;
      for (let i = 0; i < pa.count; i++) { v.fromBufferAttribute(pa, i).applyMatrix4(o.matrixWorld); if (v.z < tailZ + 0.05) { tailY0 = Math.min(tailY0, v.y); tailY1 = Math.max(tailY1, v.y); } }
    }); }
  m.traverse((o) => {
    if (!o.isMesh) return;
    o.castShadow = true; o.receiveShadow = true;
    const shell = SHELL.test(o.name) || /^hatch_[FR]$/.test(o.parent?.name || '');
    if (o.userData.skin ?? (SKIN.test(o.name) || shell)) {
      o.material = o.material.clone();
      o.material.userData.shell = shell;
      skin.push(o.material);
    }
  });
  for (const k of ['LF', 'RF', 'LB', 'RB']) {
    const n = m.getObjectByName('rotor_' + k);
    if (n) rotors[k] = { node: n, dir: (k === 'RF' || k === 'LB') ? 1 : -1, v: 0, disc: addDisc(n, 0.215) };
  }
  const pn = m.getObjectByName('prop_nose');
  if (pn) nose = { node: pn, v: 0, disc: addDisc(pn, 0.18) };
  for (const [k, name] of [['AL', 'aileron_L'], ['AR', 'aileron_R'], ['EL', 'elevator_L'], ['ER', 'elevator_R'], ['R', 'rudder']]) {
    const n = m.getObjectByName(name);
    if (n) surfaces[k] = { node: n, base: n.quaternion.clone(), a: 0 };
  }
  for (const name of ['hatch_F', 'hatch_R']) {
    const n = m.getObjectByName(name);
    if (n) hatches[name] = { node: n, base: n.position.clone(), t: 0 };
  }
  // 부위 — 칸 상자(bay_*)는 숨기고, 점검에서 문제가 나면 그 부위의 실제 부품(in_<부위>*, gps…) 색을 바꾼다.
  // 재질은 메시마다 복제해 원래 색을 기억한다 — 같은 재질을 쓰는 다른 부품이 같이 물들지 않게.
  m.traverse((o) => { if (o.isMesh && o.name.startsWith('bay_')) o.visible = false; });
  for (const k of Object.keys(BAYS)) {
    const rx = new RegExp(`^(in_)?${k}(_|$)`), look = [];
    m.traverse((o) => {
      if (!o.isMesh || Array.isArray(o.material) || !o.material.color) return;
      for (let p = o; p && p !== m; p = p.parent) {
        if (!p.name.startsWith('bay_') && rx.test(p.name)) { o.material = o.material.clone(); look.push({ m: o.material, c: o.material.color.clone() }); break; }
      }
    });
    if (look.length) bays[k] = { look, a: 0 };
  }
  for (const [k, off] of EXPLODE) {
    const n = m.getObjectByName('part_' + k);
    if (n) parts.push({ node: n, off: new THREE.Vector3(...off), base: n.position.clone() });
  }
  // 덩어리 사이를 잇는 선(전원·신호·동축·푸시로드)은 분해하면 끝이 허공에 뜬다 — 분해 중에는 숨긴다
  m.traverse((o) => { if (o.isMesh && (XWIRE.test(o.name) || XWIRE.test(o.parent?.name || ''))) xwires.push(o); });
  // 부위 표시가 붙을 자리
  const at = (name, off = [0, 0, 0]) => { const n = m.getObjectByName(name); if (!n) return null; const a = new THREE.Object3D(); a.position.set(...off); n.add(a); return a; };
  anchors = {
    gps: at('gps', [0, 0.02, 0]),
    bat: at('bay_battery', [0, 0.1, 0]),
    nose: at('prop_nose'),
    LF: at('rotor_LF'), RF: at('rotor_RF'), LB: at('rotor_LB'), RB: at('rotor_RB'),
  };
  anchors.tail = new THREE.Object3D(); anchors.tail.position.set(0, (tailY0 + tailY1) / 2, tailZ); m.add(anchors.tail);   // 지나온 길이 매달리는 곳
  return { root: m, rotors: { ...rotors }, surfaces: { ...surfaces }, hatches: { ...hatches }, bays: { ...bays },
           skin: [...skin], parts: [...parts], xwires: [...xwires], nose, anchors };
}
// 평소 모델의 고정 부품을 재질별로 한 덩어리로 합친다 — 조각마다 그리기 명령이 따로 나가
// 137조각이 그림자·본 화면 두 번씩 매 프레임 CPU 를 먹었다 (2026-10-19). 움직이는 것(로터·프롭·조종면·해치),
// 이름으로 찾는 노드는 그대로 둔다. 점검에서 물드는 부위는 부위끼리만 합쳐 부위 이름을 붙인다 (bays 가 이름으로 찾는다).
// 부품 탭의 정밀 모델은 합치지 않는다.
const KEEP = /^(rotor_|prop_nose|aileron_|elevator_|rudder$|hatch_F$|hatch_R$|gps$|bay_|part_)/;
function mergeStatic(m) {
  m.updateMatrixWorld(true);
  const inv = m.matrixWorld.clone().invert(), bayRx = new RegExp(`^(?:in_)?(${Object.keys(BAYS).join('|')})(?:_|$)`);
  const groups = new Map();
  m.traverse((o) => {
    if (!o.isMesh || Array.isArray(o.material)) return;
    let bay = '';
    for (let p = o; p && p !== m; p = p.parent) {
      if (KEEP.test(p.name)) return;
      const b = !p.name.startsWith('bay_') && bayRx.exec(p.name);
      if (b && !bay) bay = b[1];
    }
    const g = o.geometry, sk = SKIN.test(o.name);
    const key = [o.material.uuid, sk, bay, !!g.index, Object.keys(g.attributes).sort().join()].join('|');
    if (!groups.has(key)) groups.set(key, { mat: o.material, sk, bay, meshes: [] });
    groups.get(key).meshes.push(o);
  });
  for (const { mat, sk, bay, meshes } of groups.values()) {
    if (meshes.length < 2) continue;
    const geos = meshes.map((o) => {
      const mx = inv.clone().multiply(o.matrixWorld), g = o.geometry.clone().applyMatrix4(mx);
      if (mx.determinant() < 0 && g.index) {   // 거울 배치 — 감은 방향을 되돌린다
        const a = g.index.array;
        for (let i = 0; i < a.length; i += 3) { const t = a[i + 1]; a[i + 1] = a[i + 2]; a[i + 2] = t; }
      }
      return g;
    });
    const merged = mergeGeometries(geos);
    if (!merged) continue;
    for (const o of meshes) {
      if (o.children.length) {   // 자식(조종면 등)이 매달린 조각 — 빈 노드로 바꿔 자리를 지킨다
        const n = new THREE.Object3D();
        n.name = o.name; n.position.copy(o.position); n.quaternion.copy(o.quaternion); n.scale.copy(o.scale);
        o.parent.add(n);
        while (o.children.length) n.add(o.children[0]);
      }
      o.removeFromParent();
    }
    const mesh = new THREE.Mesh(merged, mat);
    if (bay) mesh.name = bay + '_merged';
    mesh.userData.skin = sk;
    m.add(mesh);
  }
}
function loadParts() {
  if (partsCtx || partsLoading || !renderer) return;
  partsLoading = true;
  const bar = document.createElement('div'); bar.id = 'loading'; bar.innerHTML = '<i></i>';
  canvas.after(bar);
  new GLTFLoader().load('/model/striver_parts.glb', (g) => {
    const cur = active;
    partsCtx = setupModel(g.scene);
    attitude.add(g.scene);
    useModel(cur);
    bar.remove(); partsLoading = false;
  }, (e) => { if (e.total) bar.firstChild.style.width = (100 * e.loaded / e.total) + '%'; },
  () => { bar.remove(); partsLoading = false; });
}
new GLTFLoader().load('/model/striver.glb', (g) => {
  const m = g.scene;
  mergeStatic(m);
  extCtx = setupModel(m);
  attitude.add(m);
  useModel(extCtx);
  $('loading').remove();
  setView();
}, (e) => { if (e.total) $('loading').firstChild.style.width = (100 * e.loaded / e.total) + '%'; },
() => { $('loading').remove(); if (intro) { intro = false; document.body.classList.remove('intro'); setView(); } });

// ── 조작 — 끌면 기체가 돈다, 휠·두 손가락은 거리, 두 번 누르면 제자리, 눌러서 칸 선택 ──
const VIEWS = {
  intro: { yaw: 4.0, tilt: 0.6, dist: 6.2 },
  sum: { yaw: 4.0, tilt: 0.55, dist: 4.7 },
  fly: { yaw: 4.0, tilt: 0.55, dist: 4.7 },
  pwr: { yaw: -2.75, tilt: 0.78, dist: 4.9 },
  rec: { yaw: 4.0, tilt: 0.55, dist: 4.7 },
  pf: { yaw: -2.1, tilt: 0.75, dist: 4.1 },
  mis: { yaw: 4.0, tilt: 0.55, dist: 4.7 },
  bay: { yaw: -1.25, tilt: 0.62, dist: 2.3 },
  explode: { yaw: 4.0, tilt: 0.55, dist: 6.2 },
  part: { yaw: -1.25, tilt: 0.62, dist: 3.6 },
};
let intro = document.body.classList.contains('intro');
if (intro && !renderer) { intro = false; document.body.classList.remove('intro'); }
const cam = { ...VIEWS[intro ? 'intro' : 'sum'], vYaw: 0, vTilt: 0 };
const goal = { ...cam, on: false };
const look = new THREE.Vector3(0, 0.02, 0);
// 조종사 시점(연습 탭 눈 버튼) — 아래 pilotCam. frame() 이 처음 돌기 전에 있어야 한다
const PILOT = { on: false, back: '3d' }, PILOT_EYE = 1.7, PILOT_BACK = 10, PILOT_FOV = 50;   // 눈높이 1.7 m, 홈에서 남쪽으로 10 m (이륙 자리 바로 위가 아니게)
const pEye = new THREE.Vector3(), pAt = new THREE.Vector3();
const ptrs = new Map();
let pinch0 = 0, dist0 = 0, down = null;
const clampTilt = (t) => Math.max(-Math.PI / 2, Math.min(Math.PI / 2, t));   // ±90° — 음수면 바닥 밑에서 올려다본다
const clampDist = (d) => Math.max(0.45, Math.min(250, d));   // 250 = 1 km 밖까지 물러나 비행 경로 전체를 본다
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
function hitCraft(e) {
  const r = canvas.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, camera);
  return ray.intersectObject(attitude, true).length > 0;
}
canvas.addEventListener('pointerdown', (e) => {
  canvas.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]);
  down = { x: e.clientX, y: e.clientY };
  canvas.classList.add('drag'); goal.on = false; cam.vYaw = cam.vTilt = 0;
  if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch0 = Math.hypot(a[0] - b[0], a[1] - b[1]); dist0 = cam.dist; }
});
canvas.addEventListener('pointermove', (e) => {
  const p = ptrs.get(e.pointerId);
  if (!p) {   // 끌지 않는 중 — 칸 위면 손 모양
    const mouse = e.pointerType === 'mouse';
    canvas.style.cursor = intro && mouse && fly.t < 0 && hitCraft(e) ? 'pointer' : '';
    return;
  }
  if (ptrs.size === 1) {
    const dx = e.clientX - p[0], dy = e.clientY - p[1];
    cam.vYaw = dx * 0.008; cam.vTilt = dy * 0.006;
    cam.yaw += cam.vYaw; cam.tilt = clampTilt(cam.tilt + cam.vTilt);
  }
  p[0] = e.clientX; p[1] = e.clientY;
  if (ptrs.size === 2) {
    const [a, b] = [...ptrs.values()];
    cam.dist = clampDist(dist0 * pinch0 / Math.max(1, Math.hypot(a[0] - b[0], a[1] - b[1])));
  }
});
const up = (e) => {
  ptrs.delete(e.pointerId);
  if (!ptrs.size) { canvas.classList.remove('drag'); cam.vYaw = cam.vTilt = 0; }   // 놓은 자리에 멈춘다 — 관성으로 더 돌지 않는다
  // 거의 안 움직였으면 누른 것이다
  if (down && e.type === 'pointerup' && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 6) {
    if (intro) { if (hitCraft(e)) launch(); }
  }
  down = null;
};
canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
canvas.addEventListener('wheel', (e) => { e.preventDefault(); goal.on = false; cam.dist = clampDist(cam.dist * Math.exp(e.deltaY * 0.001)); }, { passive: false });
canvas.addEventListener('dblclick', () => setView());

function setView() {
  const v = VIEWS[intro ? 'intro' : sel ? BAYS[sel].view || (BAYS[sel].wide ? 'part' : 'bay') : tab === 'pf' ? 'explode' : tab === 'mis' ? 'fly' : tab || 'sum'], twoPi = Math.PI * 2;
  goal.yaw = v.yaw + Math.round((cam.yaw - v.yaw) / twoPi) * twoPi;   // 가까운 쪽으로 돈다
  goal.tilt = v.tilt; goal.dist = v.dist; goal.on = true; cam.vYaw = cam.vTilt = 0;
}

function resize() {
  const r = canvas.getBoundingClientRect();
  if (!renderer || !r.width) return;
  renderer.setSize(r.width, r.height, false);
  camera.aspect = r.width / r.height;
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas);

// ── 칸 선택 ──────────────────────────────────────────────────────────
/** 점검 탭에서 문제(차단·주의)가 난 부위인가 — 그 부품 자체를 빨갛게 바꾼다. */
const BAD_COLOR = new THREE.Color(LV_COLOR.blk);
function bayBad(k) {
  const lv = tab === 'pf' ? pf.bayLevel[k] : null;
  return lv === 'blk' || lv === 'warn';
}

// ── 부위 표시 ────────────────────────────────────────────────────────
const CALLS = {
  // 비행 — 모터마다 부하만. 한쪽으로 쏠리면 바로 보이게 색은 thr 그대로.
  fly: (d) => { const m = d.motors || {}; const f = (k) => m[k] != null ? `${Math.round(m[k])}%` : '—';
    return [['LF', '', f('LF'), thr(m.LF)], ['RF', '', f('RF'), thr(m.RF)], ['LB', '', f('LB'), thr(m.LB)], ['RB', '', f('RB'), thr(m.RB)],
            ...(d.cruise ? [['nose', '크루즈', `${Math.round(d.cruise)}%`, thr(d.cruise)]] : [])]; },
  pf: () => [],   // 점검 — 태그 없음 (문제 부위는 부품 색으로)
  rec: () => [],
  mis: () => [],
};
// 모터 부하 판정 — 좌측 계기판(모터 그림)과 3D 기체 위(라벨·로터 원판)가 **같은 함수**를 쓴다.
// 기준은 /live 와 같다: 한 모터가 70% 넘으면 노랑, 80% 넘으면 빨강.
const MOT_WARN = 70, MOT_BAD = 80;
const thr = (v) => v == null ? '' : v >= MOT_BAD ? 'bad' : v >= MOT_WARN ? 'warn' : '';
const THR_COLOR = { '': 0x5a5d63, warn: 0xd99a06, bad: 0xdc2626 };
const callEls = new Map();
const MOTOR_OUT = new Set(['LF', 'RF', 'LB', 'RB']), CALL_OUT = 26;   // 원판 밖에서 라벨 반 폭만큼 더(px)
const ROTOR_R = 0.215, tmpW = new THREE.Vector3(), tmpC = new THREE.Vector3(), tmpS = new THREE.Vector3();
function renderCalls() {
  let want = sel || mode !== '3d' || !tab ? [] : CALLS[tab](D());
  if (!sel && mode === '3d' && tab !== 'pf' && tab !== 'fly') {
    const m = D().motors || {};
    for (const k of ['LF', 'RF', 'LB', 'RB']) if (thr(m[k])) want.push([k, '', `${Math.round(m[k])}%`, thr(m[k])]);
    const cr = D().cruise;
    if (thr(cr)) want.push(['nose', '', `${Math.round(cr)}%`, thr(cr)]);   // 고정익 모터도 같은 기준 — 이름 없이 숫자만
  }
  const keep = new Set();
  for (const [a, k, v, c] of want) {
    keep.add(a);
    let el = callEls.get(a);
    if (!el) {
      el = document.createElement('div'); el.className = MOTOR_OUT.has(a) ? 'call m' : 'call';
      el.innerHTML = '<span class="k"></span><span class="v"></span><i></i>';
      $('calls').append(el); callEls.set(a, el);
    }
    el.children[0].textContent = k;
    el.children[1].textContent = v;
    el.children[1].className = 'v ' + (c || '');
  }
  for (const [a, el] of callEls) if (!keep.has(a)) { el.remove(); callEls.delete(a); }
}
const tmpV = new THREE.Vector3();
const CALL_LINE = 44;   // 라벨에서 기체까지 선 길이 (cockpit.html .call i)
function placeCalls() {
  const r = canvas.getBoundingClientRect();
  const top = $('tabs').getBoundingClientRect().bottom - r.top;   // 탭 밑까지만 — 넘으면 탭에 가린다
  const moving = goal.on && Math.abs(goal.yaw - cam.yaw) + Math.abs(goal.tilt - cam.tilt) > 0.08;
  // 모터 라벨은 모터 중심이 아니라 기체 중심에서 바깥쪽으로 밀어 둔다 — 멀리 보면 네 개가
  // 한데 뭉쳐 겹친다. 화면에서 같은 거리(px)만큼 밀어 줌과 상관없이 떨어져 보이게.
  attitude.getWorldPosition(tmpC); tmpV.copy(tmpC).project(camera);
  const cx = (tmpV.x + 1) / 2 * r.width, cy = (1 - tmpV.y) / 2 * r.height;
  const placed = [];   // 이미 놓은 라벨 상자 — 좁은 화면에서 라벨끼리 겹치면 선을 늘려 위로 쌓는다
  for (const [a, el] of callEls) {
    const o = anchors[a];
    if (!o) { el.style.opacity = 0; continue; }
    o.getWorldPosition(tmpV); tmpV.project(camera);
    let x = (tmpV.x + 1) / 2 * r.width, y = (1 - tmpV.y) / 2 * r.height;
    if (MOTOR_OUT.has(a)) {
      // 로터 원판 바깥 — 기체 중심→로터 방향으로 원판 반지름의 1.25배 떨어진 점을 투영하고,
      // 라벨 크기만큼 화면에서 더 민다. 어떤 줌에서도 박스가 원판 밖에 있다.
      o.getWorldPosition(tmpW); tmpW.sub(tmpC); tmpW.y = 0; tmpW.setLength(ROTOR_R * 1.25 * o.getWorldScale(tmpS).x);
      o.getWorldPosition(tmpV); tmpV.add(tmpW).project(camera);
      x = (tmpV.x + 1) / 2 * r.width; y = (1 - tmpV.y) / 2 * r.height;
      const dx = x - cx, dy = y - cy, n = Math.hypot(dx, dy) || 1;
      x += dx / n * CALL_OUT; y += dy / n * CALL_OUT;
    }
    const w = el.offsetWidth;
    if (MOTOR_OUT.has(a)) {
      const h = el.offsetHeight;
      placed.push([x - w / 2, y - h / 2, x + w / 2, y + h / 2]);
    } else {
      const line = el.lastElementChild, lh = CALL_LINE, bh = el.offsetHeight - line.offsetHeight;   // 라벨(선 빼고) 높이
      let lift = 0;
      for (let k = 0; k < 6; k++) {
        const top = y - lh - lift - bh, bot = y - lh - lift;
        const hit = placed.find((p) => x - w / 2 < p[2] && x + w / 2 > p[0] && top < p[3] && bot > p[1]);
        if (!hit) break;
        lift += bot - hit[1] + 4;
      }
      line.style.height = `${lh + lift}px`;
      placed.push([x - w / 2, y - lh - lift - bh, x + w / 2, y - lh - lift]);
    }
    el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, ${MOTOR_OUT.has(a) ? '-50%' : '-100%'})`;   // 모터 라벨은 선 없이 그 자리에
    el.style.opacity = moving || y - el.offsetHeight < top ? 0 : 1;   // 시점이 크게 바뀌는 동안은 숨긴다
  }
}

// ── 그리기 ───────────────────────────────────────────────────────────
// 조종면 방향 — 서보 값(-1~+1)에 곱하는 부호. 기체마다 반전이 달라
// 실기와 맞춰 봐야 한다 (엘리베이터는 FC 에서 반전돼 있다, OPERATIONS.md 2026-09-01).
const SURF_DIR = { AL: 1, AR: -1, EL: 1, ER: -1, R: 1 };
const SURF_MAX = THREE.MathUtils.degToRad(25);
// AUX1/AUX3 가 어느 쪽 엘리베이터인지는 아직 실측 전이다 — E1 을 좌로 둔다.
const SURF_SRC = { AL: 'AL', AR: 'AR', EL: 'E1', ER: 'E2', R: 'R' };
const qTmp = new THREE.Quaternion(), yAxis = new THREE.Vector3(0, 1, 0);
const lookGoal = new THREE.Vector3();

// ── 예측 경로 ────────────────────────────────────────────────────────
// 대지 속도 벡터(vx 북·vy 동)의 방향 χ 와 그 변화율 ω(선회율)로, 지금처럼
// 계속 가면 어디로 가는지를 기수 앞에 그린다. 기수 방향과 χ 가 다르면(옆바람·
// 호버 중 옆걸음) 선이 그만큼 비스듬히 나간다. 예측이지 계획 경로가 아니다.
const pred = { on: 0, v: 0, chi: 0, rel: 0, omega: 0, climb: 0, prev: null };
const PRED_N = 48;
const unwrap = (a) => ((a + 540) % 360) - 180;
function updatePred() {
  const d = D();
  const t = pb.on ? S.pos : performance.now() / 1000;
  const v = d.vx != null && d.vy != null ? Math.hypot(d.vx, d.vy) : d.groundspeed;
  const yaw = d.yaw != null ? d.yaw : d.hdg;
  pred.v = v || 0;
  // 느리면 방향이 잡음이다 — 호버 제자리에서 선이 춤추지 않게 끈다
  pred.show = !intro && v != null && v > 0.8 && yaw != null && (!!d.armed || pb.on);   // 첫 화면은 기체와 바닥만
  if (!pred.show) { pred.prev = null; return; }
  const chi = d.vx != null ? (Math.atan2(d.vy, d.vx) * 180 / Math.PI + 360) % 360 : yaw;
  if (pred.prev && t > pred.prev.t && t - pred.prev.t < 3) {
    const w = unwrap(chi - pred.prev.chi) / (t - pred.prev.t);
    pred.omega += (Math.max(-40, Math.min(40, w)) - pred.omega) * 0.35;   // 선회율(°/s) 평활
  } else if (!pred.prev || t < pred.prev.t) pred.omega = 0;              // 되감기·첫 표본
  pred.prev = { t, chi };
  pred.chi = chi;
  pred.rel = unwrap(chi - yaw);
  pred.climb = d.climb || 0;
}
// 예측 경로 — 세 겹이다.
//   공중 길: 기수 앞에서 기체 높이로 나가 상승률만큼 오르내린다. 0.5초마다 화살촉.
//   땅 그림자: 같은 길을 땅에 옅게. 높이 떠 있어도 어디 위를 지나는지 보인다.
//   끝 기둥: 3초 뒤 자리에서 땅까지 선 하나 — 공중 길과 땅 그림자를 잇는다.
// 길이는 3초 앞까지(더 길면 화면 밖으로 나간다), 땅과 같은 축척(G). 기체와 같이 돈다 (craft 안에 둔다).
const PRED_W = 0.22, PRED_SEC = 3, PRED_TICK = 0.5, PRED_NOSE = 0.62;
function predTexture() {
  const W = 512, H = 64, c = document.createElement('canvas'); c.width = W; c.height = H;
  const x = c.getContext('2d');
  x.fillStyle = 'rgba(62,106,225,.30)'; x.fillRect(0, 0, W, H);          // 속
  x.fillStyle = 'rgba(62,106,225,.95)'; x.fillRect(0, 0, W, 5); x.fillRect(0, H - 5, W, 5);   // 가장자리
  x.globalCompositeOperation = 'destination-in';                          // 길이 방향으로 흐려진다
  const g = x.createLinearGradient(0, 0, W, 0);
  g.addColorStop(0, 'rgba(0,0,0,.5)'); g.addColorStop(0.06, 'rgba(0,0,0,1)'); g.addColorStop(0.7, 'rgba(0,0,0,.75)'); g.addColorStop(1, 'rgba(0,0,0,0)');
  x.fillStyle = g; x.fillRect(0, 0, W, H);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
function ribbon(order) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array((PRED_N + 1) * 2 * 3), 3));
  const uv = new Float32Array((PRED_N + 1) * 4), idx = [];
  for (let i = 0; i <= PRED_N; i++) {
    uv.set([i / PRED_N, 0, i / PRED_N, 1], i * 4);
    if (i < PRED_N) { const a = i * 2; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
  }
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2)); g.setIndex(idx);
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map: predTexture(), transparent: true, depthWrite: false, side: THREE.DoubleSide, forceSinglePass: true }));
  m.frustumCulled = false; m.renderOrder = order; craft.add(m);
  return m;
}
const predPath = ribbon(2);     // 공중 길
const predTicks = (() => {      // 0.5초마다 화살촉
  const g = new THREE.BufferGeometry();
  const n = Math.round(PRED_SEC / PRED_TICK);
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 9), 3));
  g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(n * 12), 4));
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: 0xffffff, vertexColors: true, transparent: true, depthWrite: false, side: THREE.DoubleSide, forceSinglePass: true }));
  m.frustumCulled = false; m.renderOrder = 3; craft.add(m);
  return m;
})();
const predPts = Array.from({ length: PRED_N + 1 }, () => ({ x: 0, y: 0, z: 0, dx: 0, dz: 1 }));
function drawPred(k) {
  pred.on += ((pred.show ? 1 : 0) - pred.on) * k;
  const vis = pred.on > 0.01;
  predPath.visible = predTicks.visible = vis;
  if (!vis) return;
  const L = Math.max(0.7, Math.min(40, pred.v * PRED_SEC * G));
  const turn = THREE.MathUtils.degToRad(Math.max(-160, Math.min(160, pred.omega * PRED_SEC)));
  const rel = THREE.MathUtils.degToRad(pred.rel);
  const rise = Math.max(-10, Math.min(10, pred.climb)) * PRED_SEC * G;   // 그동안 오르내리는 높이
  // 기수 앞에서 출발. 오른쪽 선회 = -x (좌익이 +x). 기수와 진행 방향이 다르면
  // (옆바람·옆걸음) 처음부터 그만큼 틀어져 나간다.
  let x = 0, z = PRED_NOSE;
  for (let i = 0; i <= PRED_N; i++) {
    const s = i / PRED_N;
    const th = rel * Math.min(1, s * 4) + turn * s;          // 선회율 그대로 — 끝에서 ω·PRED_SEC 만큼 돈다
    const p = predPts[i];
    p.dx = -Math.sin(th); p.dz = Math.cos(th); p.x = x; p.z = z; p.y = rise * s;
    x += p.dx * L / PRED_N; z += p.dz * L / PRED_N;
  }
  const fill = (mesh, yOf, w) => {
    const a = mesh.geometry.attributes.position.array;
    for (let i = 0; i <= PRED_N; i++) {
      const p = predPts[i], y = yOf(p);
      a.set([p.x + p.dz * w, y, p.z - p.dx * w, p.x - p.dz * w, y, p.z + p.dx * w], i * 6);
    }
    mesh.geometry.attributes.position.needsUpdate = true;
  };
  const depth = FLOOR - floorY, air = depth > 0.2;          // 땅에 붙어 있으면 공중 길 = 땅 길
  const yAir = (p) => (air ? 0 : floorY + 0.006) + (air ? p.y : 0);
  fill(predPath, yAir, PRED_W / 2);
  predPath.material.opacity = pred.on;
  // 화살촉 — 0.5초 간격. 간격이 곧 속도다 (넓으면 빠르다).
  const ta = predTicks.geometry.attributes.position.array, tc = predTicks.geometry.attributes.color.array;
  const NT = Math.round(PRED_SEC / PRED_TICK);
  for (let n = 1; n <= NT; n++) {
    const p = predPts[Math.round(n / NT * PRED_N)], y = yAir(p) + 0.002;
    const hw = PRED_W * 0.38, len = PRED_W * 0.5;
    const tipX = p.x + p.dx * len / 2, tipZ = p.z + p.dz * len / 2, bx = p.x - p.dx * len / 2, bz = p.z - p.dz * len / 2;
    ta.set([tipX, y, tipZ, bx + p.dz * hw, y, bz - p.dx * hw, bx - p.dz * hw, y, bz + p.dx * hw], (n - 1) * 9);
    const a = pred.on * (1 - (n - 1) / NT * 0.7);
    for (let v = 0; v < 3; v++) tc.set([1, 1, 1, a], ((n - 1) * 3 + v) * 4);   // 흰 화살촉 — 파란 띠 위에서 읽힌다
  }
  predTicks.geometry.attributes.position.needsUpdate = true; predTicks.geometry.attributes.color.needsUpdate = true;
}

// ── 첫 화면 → 대시보드 — 기체가 기수 방향으로 날아가 사라지면 대시보드가 열리고,
// 같은 방향으로 뒤에서 다시 들어와, 선회하며 대시보드 시점에 선다.
// 돌려 둔 시점에서 출발하므로 돌린 만큼 선회가 커진다. 좌표는 기체 기준(+z 기수).
const fly = { t: -1, p: 0, from: null, to: null, floor: 1 };
const FLY_OUT = 0.8, FLY_IN = 1.2, FLY_Z = 7;
const FLY_HOLD = 0.9, FLY_SETTLE = 1.1;   // 들어온 자세를 쥐고 있는 시간, 선 뒤 자세가 가라앉는 시간
function launch() {
  if (fly.t >= 0) return;
  fly.t = 0;
  document.body.classList.add('launch');   // 로고를 거둔다
  // 기본 시점에서 누르면 살짝 들며 수평으로 나간다. 사용자가 위·아래로 돌린 만큼만
  // 그쪽으로 기운다 — 기본 시점이 위에서 내려다보므로 카메라 각도를 그대로 쓰면
  // 늘 기수를 숙이고 내려간다.
  fly.p = 0.12 - (cam.tilt - VIEWS.intro.tilt) * 0.9;
  goal.on = false; cam.vYaw = cam.vTilt = 0;
  canvas.style.cursor = '';
}
function flyStep(dt) {
  if (fly.t < 0) return;
  fly.t += dt;
  const p = fly.p;
  if (fly.t < FLY_OUT) {                      // 기수를 보는 각도로 틀며 가속해 나간다
    const s = fly.t / FLY_OUT, a = p * Math.min(1, s * 2.5), r = FLY_Z * s * s * s;
    flyG.position.set(0, 0.3 * s * s + r * Math.sin(a), r * Math.cos(a));
    flyG.rotation.x = -a - 0.2 * s;
    return;
  }
  if (intro) {                                // 화면 밖 — 이때 대시보드를 연다
    intro = false;
    document.body.classList.remove('intro');
    document.body.classList.add('opened');
    fly.from = { yaw: cam.yaw, tilt: cam.tilt, dist: cam.dist };
    setView(); goal.on = false;
    fly.to = { yaw: goal.yaw, tilt: goal.tilt, dist: goal.dist };
  }
  const u = fly.t - FLY_OUT, s = Math.min(1, u / FLY_IN), e = 1 - (1 - s) ** 3;   // 감속하며 들어온다
  const f = fly.from, g = fly.to, turn = g.yaw - f.yaw;
  if (s < 1) { cam.yaw = f.yaw + turn * e; cam.tilt = f.tilt + (g.tilt - f.tilt) * e; cam.dist = f.dist + (g.dist - f.dist) * e; }
  const r = FLY_Z * (1 - e);                  // 나간 각도 그대로 뒤에서 들어온다
  flyG.position.set(0, 0.3 * (1 - e) - r * Math.sin(p), -r * Math.cos(p));
  // 자세 — 날아온 자세 그대로 들어와, 선 뒤 살짝 넘쳤다가 가라앉는다. flyG 는
  // 덧붙는 몫이라 0 이 되면 attitude 만 남는다 — 링크가 없으면 수평, 있으면 FC 자세.
  const h = u < FLY_HOLD ? 1 : Math.exp(-4.5 * (u - FLY_HOLD)) * Math.cos(7 * (u - FLY_HOLD));
  flyG.rotation.x = -(p + 0.12) * h;
  flyG.rotation.z = -Math.max(-0.7, Math.min(0.7, turn * 0.5)) * (1 - s) ** 2;   // 선회율만큼 기울었다 선회가 끝나며 편다 (+x 좌익)
  if (u >= FLY_IN + FLY_SETTLE) { fly.t = -1; flyG.rotation.set(0, 0, 0); }
}
// 바닥 — 날아가는 동안은 치운다 (위에서 보다 누르면 바닥을 뚫고 내려간다).
// 들어와 자세가 가라앉기 시작하면 다시 깔린다.
function flyFloor(k) {
  const off = fly.t >= 0 && fly.t - FLY_OUT < FLY_HOLD + 0.3;
  fly.floor += ((off ? 0 : 1) - fly.floor) * k;
  grid.material.opacity = fly.floor;
  ground.material.opacity = 0.24 * fly.floor * Math.max(0, 1 - (FLOOR - floorY) / 3);
  blob.position.z = flyG.position.z;   // 그림자는 바닥에 남아 따라가고, 뜬 만큼 옅어진다
  blob.material.opacity = Math.max(0, 1 - Math.abs(flyG.position.y) * 3 - (FLOOR - floorY) * 2) * fly.floor;
}

// 위치는 1초마다 온다 — 사이는 속도로 이어 가다 받은 값으로 당긴다.
// 홈은 FC 의 HOME_POSITION(ARM 때 잡힌다), 없으면 ARM 한 순간의 위치.
const geo = { n: 0, e: 0, alt: 0, psi: 0, armHome: null, armed: false, home: null, hs: null };
// [globe] 홈 지면 대비 그 자리 지면 높이(m) — DEM 이 없으면 0
function gndRel(lat, lon, hs) {
  const a = demAt(lat, lon), b = demAt(hs[0], hs[1]);
  return a == null || b == null ? 0 : a - b;
}
function groundStep(dt, ease) {
  const d = D();
  if (d.armed && !geo.armed && d.lat != null) geo.armHome = [d.lat, d.lon];
  geo.armed = !!d.armed;
  const hs = Array.isArray(S.home) ? S.home : S.home && S.home.lat != null ? [S.home.lat, S.home.lon] : geo.armHome;
  const on = !!S.live && hs && d.lat != null && !intro;   // 첫 화면은 땅도 제자리(고도·기수 0)
  let rn = 0, re = 0;
  if (on) {
    rn = (d.lat - hs[0]) * 111320;
    re = (d.lon - hs[1]) * 111320 * Math.cos(hs[0] * Math.PI / 180);
    if (Math.hypot(rn - geo.n, re - geo.e) > 300) { geo.n = rn; geo.e = re; }   // 홈이 바뀌었다 — 따라가지 말고 옮긴다
    geo.n += (d.vx || 0) * dt; geo.e += (d.vy || 0) * dt;
  }
  // 재생은 로그 값이 이미 매 프레임 이어 붙어 있다 — 완화하면 감을 때 기체가 밀려 보인다
  const k = (r) => (S.playback ? 1 : ease(r));
  geo.n += (rn - geo.n) * k(1.5); geo.e += (re - geo.e) * k(1.5);
  geo.alt += ((on && d.alt != null ? d.alt : 0) - geo.alt) * k(3);
  const yaw = d.yaw != null ? d.yaw : d.hdg;
  geo.psi += unwrap((on && yaw != null ? yaw : 0) - geo.psi) * k(4);
  // 바닥 — 내려가고, 기수만큼 돌고, 무늬가 흐른다. 멀어질수록 넓게 깔아 화면에 남긴다.
  // [globe] 3D 뷰는 땅에 높낮이가 있다 — 이착륙 때 GPS 고도가 그 자리 지면 아래로 내려가도 기체가 묻히지 않게 지면에서 멈춘다
  const depth = Math.max(sat.g3 && on ? gndRel(d.lat, d.lon, hs) : 0, geo.alt) * G;
  floorY = FLOOR - depth;
  world.position.y = -depth;
  world.rotation.y = THREE.MathUtils.degToRad(geo.psi);
  const sc = 1 + depth * 1.5, rp = GRID * sc;
  grid.scale.set(sc, sc, 1);
  const m = grid.material.map, fr = (v) => ((v % 1) + 1) % 1;
  m.repeat.set(rp, rp);
  m.offset.set(fr(-geo.e * G - rp / 2), fr(-geo.n * G - rp / 2));
  ground.position.y = floorY;
  blob.position.y = floorY + 0.001;
  // 홈 — 땅과 같은 축척으로 제자리에. 높이 뜨면 패드를 키워 멀리서도 보이게.
  homeG.visible = !!on && !intro;   // 첫 화면은 기체와 바닥만
  geo.home = on ? Math.hypot(geo.n, geo.e) : null;
  geo.hs = on ? hs : null;
  if (on) {
    homeG.position.set(geo.e * G, 0, -geo.n * G);
    homeG.getObjectByName('pad').scale.setScalar(1 + depth * 0.25);
  }
}

// 홈 표지 — 20 m 넘게 떨어지면 패드 자리에 거리와 함께. 화면 밖이면 그쪽 가장자리로.
const hPos = new THREE.Vector3();
function placeHome() {
  const el = $('htag'), r = geo.home;
  const show = r != null && r > 20 && !sel;
  if (el.hidden === show) el.hidden = !show;
  if (!show) return;
  homeG.getObjectByName('pad').getWorldPosition(hPos).project(camera);
  // 붙는 영역 — 탭 아래부터 타일·재생 막대 위까지
  const w = canvas.clientWidth, h = canvas.clientHeight, L = 44, R = w - 44, T = 110, B = h - (document.querySelector('.main').classList.contains('pbmode') ? 200 : 130);
  let x = (hPos.x + 1) / 2 * w, y = (1 - hPos.y) / 2 * h;
  const behind = hPos.z > 1;
  if (behind || x < L || x > R || y < T || y > B) {
    const cx = (L + R) / 2, cy = (T + B) / 2;
    let dx = x - cx, dy = y - cy;
    if (behind) { dx = -dx; dy = -dy; }
    const k = Math.min((R - cx) / Math.max(1e-6, Math.abs(dx)), (B - cy) / Math.max(1e-6, Math.abs(dy)));
    x = cx + dx * k; y = cy + dy * k;
  }
  el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)`;
  const t = r >= 1000 ? `${(r / 1000).toFixed(1)}<small>km</small>` : `${Math.round(r)}<small>m</small>`;
  const b = el.querySelector('b'); if (b.innerHTML !== t) b.innerHTML = t;
}

const SAT_FIELD = [35.1811, 128.5538];   // 링크가 없을 때 가운데 — 비행장 (server.js ADSB_LAT/LON)
const sat = { g3: false };   // [globe] g3 = 공간(3D) 뷰
// 격자 — 공간 뷰는 땅이 따로 있다 [globe]
function satStep() { grid.visible = !sat.g3; }

// ── 지나온 길 — 재생 중 꼬리가 지나온 자리. 실제 높이로 뜨고 고도로 색이 변한다.
// 선은 **꼬리 끝이 지난 궤적**이다 — 기체 중심의 GPS 경로가 아니다. 중심 경로를 그리면 몸통 방향과
// 이동 방향이 다를 때 꼬리에서 경로로 넘어가는 자리가 꺾인다. 꼬리 궤적은 꼬리에서 그대로 이어진다.
// 정점은 홈 기준 땅 좌표(x = -동, z = 북, y = 고도)로 한 번만 굽고, 재생 시각까지만 드러낸다.
// 마지막 점에서 지금 꼬리까지는 head 가 잇는다 (프레임 격자 0.2 s 사이라 거의 직선이다).
const TRAIL_R = 0.012, TRAIL_SIDES = 6, TRAIL_SEG = TRAIL_SIDES * 6;
const trail = { fl: null, ts: [], pts: [], scale: 10, body: null };
const trailG = new THREE.Group(); trailG.visible = false; world.add(trailG);
const trailMat = new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, toneMapped: false });
const trailHead = (() => {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(TRAIL_SIDES * 6), 3));
  g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(TRAIL_SIDES * 6), 3));
  g.setIndex(new THREE.BufferAttribute(trailIndex(1), 1));
  const m = new THREE.Mesh(g, trailMat); m.frustumCulled = false; trailG.add(m);
  return m;
})();
function trailIndex(segs) {
  const S = TRAIL_SIDES, ix = new Uint32Array(segs * TRAIL_SEG);
  let o = 0;
  for (let j = 0; j < segs; j++) for (let s = 0; s < S; s++) {
    const a = j * S + s, b = j * S + (s + 1) % S, c = a + S, d = b + S;
    ix.set([a, c, b, b, c, d], o); o += 6;
  }
  return ix;
}
const tS = new THREE.Vector3(), tU = new THREE.Vector3(), tT = new THREE.Vector3();
// 중심 c, 진행방향 t 둘레의 고리 하나를 pos 의 ring 번째 칸에 쓴다
function trailRing(pos, ring, c, t) {
  tS.set(0, 1, 0).cross(t);
  if (tS.lengthSq() < 1e-4) tS.set(1, 0, 0);   // 수직 비행
  tS.normalize(); tU.copy(t).cross(tS);
  for (let s = 0; s < TRAIL_SIDES; s++) {
    const a = s / TRAIL_SIDES * Math.PI * 2, u = Math.cos(a) * TRAIL_R, v = Math.sin(a) * TRAIL_R;
    pos.set([c.x + tS.x * u + tU.x * v, c.y + tS.y * u + tU.y * v, c.z + tS.z * u + tU.z * v], (ring * TRAIL_SIDES + s) * 3);
  }
}
function trailColor(col, ring, alt) {
  const c = cmap(alt / trail.scale);
  for (let s = 0; s < TRAIL_SIDES; s++) col.set(c, (ring * TRAIL_SIDES + s) * 3);
}
const tHead = new THREE.Vector3(), tQ = new THREE.Quaternion(), tQy = new THREE.Quaternion(), tE = new THREE.Euler(0, 0, 0, 'YXZ');
const rad = THREE.MathUtils.degToRad;
function trailBuild(F) {
  trail.fl = F;
  if (trail.body) { trailG.remove(trail.body); trail.body.geometry.dispose(); trail.body = null; }
  const hs = geo.hs, kN = 111320 * G, kE = kN * Math.cos(hs[0] * Math.PI / 180), ix = F.ix;
  const tOff = anchors.tail.position;
  trail.ts = []; trail.pts = [];
  F.rows.forEach((r, i) => {
    const lat = r[ix.lat], lon = r[ix.lon], alt = r[ix.alt];
    if (lat == null || lon == null || alt == null) return;
    // 꼬리 = 기체 중심 + 자세로 돌린 꼬리 벡터. 화면과 같은 순서 — 자세(YXZ: 피치 -x, 롤 z) 뒤에 요(-psi)
    tE.set(-rad(r[ix.pitch] ?? 0), 0, rad(r[ix.roll] ?? 0)); tQ.setFromEuler(tE);
    tQ.premultiply(tQy.setFromAxisAngle(yAxis, -rad(r[ix.yaw] ?? r[ix.hdg] ?? 0)));
    const p = tOff.clone().applyQuaternion(tQ);
    p.x += -(lon - hs[1]) * kE; p.y += (sat.g3 ? Math.max(alt, gndRel(lat, lon, hs)) : alt) * G; p.z += (lat - hs[0]) * kN;   // [globe] 3D 뷰는 지면 아래로 안 내려간다
    const last = trail.pts[trail.pts.length - 1];
    if (last && last.distanceToSquared(p) < 1.6e-5) return;   // 거의 안 움직였다 — 점을 늘리지 않는다
    trail.ts.push(i / F.hz); trail.pts.push(p);
  });
  const n = trail.pts.length;
  trail.scale = Math.max(10, ...trail.pts.map((p) => p.y / G));
  if (n < 2) return;
  const pos = new Float32Array(n * TRAIL_SIDES * 3), col = new Float32Array(n * TRAIL_SIDES * 3);
  for (let i = 0; i < n; i++) {
    tT.subVectors(trail.pts[Math.min(n - 1, i + 1)], trail.pts[Math.max(0, i - 1)]);
    if (tT.lengthSq() < 1e-12) tT.set(0, 0, 1);
    trailRing(pos, i, trail.pts[i], tT.normalize());
    trailColor(col, i, trail.pts[i].y / G);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('color', new THREE.BufferAttribute(col, 3));
  g.setIndex(new THREE.BufferAttribute(trailIndex(n - 1), 1));
  trail.body = new THREE.Mesh(g, trailMat); trail.body.frustumCulled = false;
  trailG.add(trail.body);
}
function trailStep() {
  const F = pb.on && pb.fl;
  if (!F || !geo.hs || !anchors.tail || intro) { trailG.visible = false; return; }
  if (trail.fl !== F || trail.g3 !== sat.g3) { trail.g3 = sat.g3; trailBuild(F); }   // [globe] 3D 뷰 들고 날 때 높이를 다시 굽는다
  // 재생 시각까지 찍힌 점 수
  let lo = 0, hi = trail.ts.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (trail.ts[mid] <= pb.t) lo = mid + 1; else hi = mid; }
  trailG.visible = lo > 0;
  if (!lo) return;
  trailG.position.set(geo.e * G, 0, -geo.n * G);
  if (trail.body) trail.body.geometry.setDrawRange(0, (lo - 1) * TRAIL_SEG);
  // 마지막 점 → 지금 꼬리 (화면에 보이는 꼬리 앵커, trailG 좌표)
  anchors.tail.getWorldPosition(tHead); world.worldToLocal(tHead).sub(trailG.position);
  const a = trail.pts[lo - 1], pos = trailHead.geometry.attributes.position, col = trailHead.geometry.attributes.color;
  tT.subVectors(tHead, a);
  trailHead.visible = tT.lengthSq() > 1e-10;
  if (!trailHead.visible) return;
  tT.normalize();
  trailRing(pos.array, 0, a, tT); trailRing(pos.array, 1, tHead, tT);
  trailColor(col.array, 0, a.y / G); trailColor(col.array, 1, tHead.y / G);
  pos.needsUpdate = col.needsUpdate = true;
}

const selBox = new THREE.Box3();
const timer = new THREE.Timer();
let shiftX = 0, distK = 1;   // 정보 카드를 피해 화면 중심을 옮긴 폭(px), 물러선 배율
// 화면이 안 바뀌면 다시 그리지 않는다 — 카메라·물체 위치·재질·텍스처·버퍼 값을 지난 프레임과 비교
let sigPrev = new Float64Array(0), sigCur = new Float64Array(4096), sigN = 0, lastDraw = 0, lastT = -1e9;
const sigPush = (v) => { if (sigN === sigCur.length) { const a = new Float64Array(sigN * 2); a.set(sigCur); sigCur = a; } v = +v; sigCur[sigN++] = Number.isFinite(v) ? v : 0; };   // Infinity 끼리 빼면 NaN — 늘 「바뀜」이 된다
const sigM = (m) => { const e = m.elements; for (let i = 0; i < 16; i++) sigPush(e[i]); };
// traverseVisible 과 같은 순서. 건물 타일(stop)은 안으로 안 들어간다 — 자리와 들고 남(rev)만 본다 [globe]
function sigVisit(o, stop) {
  if (!o.visible) return;
  sigPush(o.id); sigM(o.matrixWorld);
  if (o === stop) { sigPush(globe.rev()); return; }   // [globe]
  if (o.isLight) { sigPush(o.intensity); sigPush(o.color.r); sigPush(o.color.g); sigPush(o.color.b); }
  const g = o.geometry;
  if (g) { sigPush(g.drawRange.start); sigPush(g.drawRange.count); for (const k in g.attributes) sigPush(g.attributes[k].version); }
  const m = o.material;
  if (m && !Array.isArray(m)) {
    sigPush(m.opacity); sigPush(m.transparent); sigPush(m.depthWrite); sigPush(m.version);
    if (m.color) { sigPush(m.color.r); sigPush(m.color.g); sigPush(m.color.b); }
    if (m.map) sigPush(m.map.version);
    if (m.alphaMap) sigPush(m.alphaMap.version);
  }
  for (const c of o.children) sigVisit(c, stop);
}
function sceneChanged() {
  sigN = 0;
  sigPush(canvas.width); sigPush(canvas.height);
  sigM(camera.matrixWorld); sigM(camera.projectionMatrix);
  scene.updateMatrixWorld();   // 그리기는 이 행렬을 그대로 쓴다 (scene.matrixWorldAutoUpdate = false) — 프레임마다 한 번만
  sigVisit(scene, sat.g3 && globe ? globe.tiles : null);   // [globe] globe 은 아래 let — 첫 frame() 에선 아직 못 읽는다
  // 마지막으로 그린 화면과 비교한다 — 1 px 안팎(0.001)보다 작은 변화는 쌓여서 넘을 때 그린다
  let same = sigN === sigPrev.length;
  for (let i = 0; same && i < sigN; i++) same = Math.abs(sigCur[i] - sigPrev[i]) <= 0.001;
  if (!same) { if (sigPrev.length !== sigN) sigPrev = new Float64Array(sigN); sigPrev.set(sigCur.subarray(0, sigN)); }
  return !same;
}
function frame(now = performance.now()) {
  requestAnimationFrame(frame);
  if (now - lastT < 1000 / 60 - 2) return;   // 60fps 상한 — 120Hz 화면에서는 두 번에 한 번
  lastT = now;
  if (pb.on) pbAdvance();
  // 화면에 없으면 THREE 는 쉰다 — 지도, 또는 미션 탭이 3D 밖에서 무대를 지도로 덮었을 때(#view 숨김). 돌아오면 바로 한 번 그린다
  if (!renderer || mode !== '3d' || (tab === 'mis' && viewMode !== 'geo3d')) { lastDraw = -1e9; return; }   // [globe]
  timer.update();
  const dt = Math.min(timer.getDelta(), 0.05);
  const ease = (r) => 1 - Math.exp(-dt * r);
  flyStep(dt); flyFloor(ease(4)); groundStep(dt, ease); satStep(); trailStep();
  if (goal.on) {
    const k = ease(3.2);
    cam.yaw += (goal.yaw - cam.yaw) * k; cam.tilt += (goal.tilt - cam.tilt) * k; cam.dist += (goal.dist - cam.dist) * k;
    if (Math.abs(goal.yaw - cam.yaw) < 0.003 && Math.abs(goal.tilt - cam.tilt) < 0.003) goal.on = false;
  } else if (!ptrs.size) {
    cam.yaw += cam.vYaw; cam.tilt = clampTilt(cam.tilt + cam.vTilt);
    cam.vYaw *= 0.93; cam.vTilt *= 0.88;
  }
  craft.rotation.y = cam.yaw;
  if (sat.g3 && globe) globe.place(geo.hs || SAT_FIELD, geo.e * G, -geo.n * G);   // [globe] 땅·건물 자리 — 행렬은 아래 한 번에
  craft.updateMatrixWorld();
  // 고른 칸을 가운데로
  if (sel && bays[sel] && !BAYS[sel].view) { selBox.makeEmpty(); for (const o of bays[sel].meshes) selBox.expandByObject(o); selBox.getCenter(lookGoal); } else lookGoal.set(0, 0.02 - Math.min(FLOOR - floorY, 1) * 0.25, 0);   // 조금만 내린다 — 더 내리면 기체가 화면 위로 잘린다
  look.lerp(lookGoal, ease(4));
  // 정보 카드가 기체를 덮을 때만 — 카드 오른쪽 빈 곳으로 화면 중심을 옮기고,
  // 거기에 안 들어가면 물러선다. 기체 반폭 ≈ 1.8·높이/거리 (개요 시점에서 잰 값).
  const cw = canvas.clientWidth, chh = canvas.clientHeight, ib = $('info');
  const base = cam.dist * Math.max(1, 1.35 * chh / Math.max(1, cw));   // 좁으면 물러선다
  let far = base, want = 0;
  if (!intro && innerWidth > 900 && ib.offsetParent) {
    const L = ib.getBoundingClientRect().right - canvas.getBoundingClientRect().left + 16;
    const K = tab === 'pf' ? 3.3 : 1.8;   // 기체 반폭 ≈ K·높이/거리 — 분해도는 부품이 퍼져 더 넓다
    far = Math.max(base, 2 * K * chh / Math.max(1, cw - L - 16) * Math.min(1, cam.dist / goal.dist));   // 휠로 당기면 그만큼 같이 줄어든다
    want = Math.max(0, L - (cw / 2 - K * chh / far)) * Math.min(1, cam.dist / goal.dist);   // 당겨 보면 가운데로
  }
  shiftX += (want - shiftX) * ease(5);
  distK += (far / cam.dist - distK) * ease(5);
  if (shiftX > 0.5) camera.setViewOffset(cw, chh, -shiftX, 0, cw, chh); else camera.clearViewOffset();
  const dist = cam.dist * distK;
  camera.position.set(look.x, look.y + Math.sin(cam.tilt) * dist, look.z + Math.cos(cam.tilt) * dist);
  camera.up.set(0, Math.cos(cam.tilt), -Math.sin(cam.tilt));   // 궤도 접선 — 90° 에서도 안 뒤집힌다
  camera.lookAt(look);
  pilotCam();
  if (sat.g3 && globe) globe.update();   // [globe] 건물 타일

  // 실시간 자세 — 기체가 붙어 있을 때만, 없으면 수평으로 돌아온다.
  // 첫 화면은 연결돼 있어도 똑바로 선 기체 — 자세·로터·조종면을 반영하지 않는다
  const d = intro ? {} : D();
  const tr = d.roll != null ? THREE.MathUtils.degToRad(d.roll) : 0;
  const tp = d.pitch != null ? THREE.MathUtils.degToRad(d.pitch) : 0;
  attitude.rotation.order = 'YXZ';
  const ka = S.playback ? 1 : ease(6);   // 재생은 로그 자세 그대로 — 꼬리 궤적과 화면의 꼬리가 겹쳐야 한다
  attitude.rotation.z += (tr - attitude.rotation.z) * ka;
  attitude.rotation.x += (-tp - attitude.rotation.x) * ka;

  // 로터 — ARM 이고 출력이 있으면 돈다. 빨라지면 날 대신 원판이 보인다.
  const mt = d.motors || {};
  for (const [k, r] of Object.entries(rotors)) {
    const pct = d.armed ? (mt[k] ?? 0) : 0;
    r.v += ((pct > 0 ? 10 + pct * 0.6 : 0) - r.v) * ease(2);
    r.node.rotateY(r.dir * r.v * dt);
    const w = thr(mt[k]);
    r.disc.material.color.setHex(THR_COLOR[w]);
    r.disc.material.opacity = Math.min(w ? 0.28 : 0.09, Math.max(0, (r.v - 12) / (w ? 80 : 200)));
  }
  if (nose) {
    // 크루즈 출력(MAIN8)이 오면 그 값대로, 아니면 FW·천이일 때만
    const pct = fly.t >= 0 ? 80 : !d.armed ? 0 : d.cruise != null ? d.cruise
      : (d.vtol === 'FW' || /TRANSITION/.test(d.vtol || '')) ? 70 : 0;
    nose.v += ((pct > 0 ? 10 + pct * 0.6 : 0) - nose.v) * ease(2);
    nose.node.rotateY(nose.v * dt);
    nose.disc.material.opacity = Math.min(0.09, Math.max(0, (nose.v - 12) / 200));
  }
  // 조종면 — 서보 출력대로. 값이 없으면 중립으로 돌아온다.
  const sv = d.servos || {};
  for (const [k, s] of Object.entries(surfaces)) {
    const v = sv[SURF_SRC[k]];
    const want = v == null ? 0 : v * SURF_DIR[k] * SURF_MAX;
    s.a += (want - s.a) * ease(10);
    s.node.quaternion.copy(s.base).multiply(qTmp.setFromAxisAngle(yAxis, s.a));
  }
  // 분해도 — 부품 탭에서만. 부품마다 조금씩 늦게 출발한다 (EXPLODE 순서)
  const inParts = tab === 'pf' && !intro;
  if (inParts && partsCtx && active !== partsCtx) useModel(partsCtx);
  else if (!inParts && partsCtx && active === partsCtx && ex.t < 0.01) useModel(extCtx);
  ex.t += ((inParts && partsCtx && active === partsCtx ? 1 : 0) - ex.t) * ease(2.2);
  parts.forEach((p, i) => {
    const d = i / parts.length * 0.35, f = Math.min(1, Math.max(0, (ex.t - d) / (1 - d)));
    p.node.position.copy(p.base).addScaledVector(p.off, f * f * (3 - 2 * f));
  });
  for (const o of xwires) o.visible = ex.t < 0.02;
  // 해치 — 고른 칸의 해치만 들린다
  const open = sel && BAYS[sel].hatch;
  for (const [name, h] of Object.entries(hatches)) {
    h.t += ((open === name ? 1 : 0) - h.t) * ease(5);
    h.node.position.set(h.base.x, h.base.y + 0.11 * h.t, h.base.z - (name === 'hatch_F' ? 0.05 : -0.05) * h.t);
  }
  // 겉면 — 칸을 고르면 비친다
  skinT += ((sel && !BAYS[sel].outside ? 1 : 0) - skinT) * ease(5);
  shellT += ((inParts && !sel ? 1 : 0) - shellT) * ease(5);
  for (const m of skin) {
    // 비칠 때만 반투명 — 반투명·양면 재질은 three 가 매 프레임 두 번 그리며 셰이더를 다시 고른다
    const t = m.userData.shell ? Math.max(skinT, shellT) : skinT;
    m.transparent = t > 0.001;
    m.opacity = 1 - 0.85 * t;
    m.depthWrite = t < 0.5;
  }
  // 점검에서 문제가 난 부품 — 부품 색을 빨강 쪽으로
  for (const [k, b] of Object.entries(bays)) {
    b.a += ((bayBad(k) ? 1 : 0) - b.a) * ease(8);
    for (const p of b.look) p.m.color.copy(p.c).lerp(BAD_COLOR, 0.85 * b.a);
  }
  drawPred(ease(4));
  if (sceneChanged() || now - lastDraw > 1000) { renderer.render(scene, camera); lastDraw = now; }
  placeCalls();
  placeHome();
}
frame();

// ── 정보 카드 ────────────────────────────────────────────────────────
function renderInfo() {
  // 점검 탭의 점검 카드(앱만)
  const box = $('info');
  const on = mode === '3d' && tab === 'pf';
  box.hidden = !(on && APP);
  if (on && APP) renderPf();
}

// ── 탭·타일 ──────────────────────────────────────────────────────────
// 이동 거리 — 시동 뒤 실제로 움직인 길이(수평). 제자리 GPS 흔들림은 빼려고 0.5 m/s 넘게 움직일 때만 더한다.
const hav = (a, b, c, d) => { const R = 6371000, r = Math.PI / 180, x = Math.sin((c - a) * r / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin((d - b) * r / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(x)); };
const trav = { m: 0, last: null, armed: false, now: null };   // now — render 마다 갱신 (탭과 무관하게 잰다)
function travelled(d) {
  if (pb.on && pb.fl) {
    const F = pb.fl, ix = F.ix;
    if (!F.cum) {   // 칸마다 누적 거리를 한 번 굽는다
      F.cum = []; let m = 0, p = null;
      for (const r of F.rows) {
        const la = r[ix.lat], lo = r[ix.lon];
        if (la != null && lo != null) {
          if (p && r[ix.armed] && (r[ix.groundspeed] || 0) > 0.5) m += hav(p[0], p[1], la, lo);
          p = [la, lo];
        }
        F.cum.push(m);
      }
    }
    return F.cum[Math.max(0, Math.min(F.cum.length - 1, Math.floor(S.pos * F.hz)))];
  }
  if (d.armed && !trav.armed) { trav.m = 0; trav.last = null; }
  trav.armed = !!d.armed;
  if (d.lat != null && d.lon != null) {
    if (trav.last && d.armed && (d.groundspeed || 0) > 0.5) trav.m += hav(trav.last[0], trav.last[1], d.lat, d.lon);
    trav.last = [d.lat, d.lon];
  }
  return d.armed || trav.m ? trav.m : null;
}
const dist = (m) => m == null ? ['—', ''] : m >= 1000 ? [(m / 1000).toFixed(2), 'km'] : [m.toFixed(0), 'm'];
// 피토 센서 온도 — 수신 시각(aspd_temp_t)이 5초 넘게 멈추면 버린다 (시동 중엔 LTE 로 안 온다). 시계가 어긋나도 시각이 바뀌고 있으면 산 것
const aspSeen = { t: null, at: 0 };
function aspTemp(d) {
  if (d.aspd_temp_t == null) return null;
  const now = Date.now();
  if (d.aspd_temp_t !== aspSeen.t) { if (aspSeen.t != null) aspSeen.at = now; aspSeen.t = d.aspd_temp_t; }
  return now / 1000 - d.aspd_temp_t <= 5 || now - aspSeen.at <= 5000 ? d.aspd_temp : null;
}
const TILES = {
  // 점검 — 대기속도·피토 센서 온도, 위성·위치 오차·헤딩, 배터리 잔량·전압·전류·온도
  pf: (d) => [
    ['air', '대기속도', num(d.airspeed, 1), 'm/s'],
    ['temp', '센서 온도', num(aspTemp(d), 1), '°C'],
    ['sat', '위성', num(d.sats), '기', lvl(d.sats, 8, 5)],
    ['pin', '위치 오차', num(d.eph, 1), 'm', lvl(d.eph, 3, 6, false)],
    ['hdg', '헤딩', num(d.hdg), '°'],
    ['bat', '잔량', num(d.batt_pct), '%', lvl(d.batt_pct, 35, 20)],
    ['volt', '전압', num(d.volt, 2), 'V'],
    ['cur', '전류', num(d.cur, 1), 'A'],
    ['temp', '온도', num(d.batt_temp, 1), '°C'],
  ],
  // 비행 중에 볼 것만 — 높이·속도·오르내림·홈까지·남은 배터리
  fly: (d) => [
    ['air', '대기속도', num(d.airspeed, 1), 'm/s'],
    ['climb', d.climb <= -0.05 ? '하강률' : '상승률', num(d.climb == null ? d.climb : Math.abs(d.climb), 1), 'm/s'],
    ['pin', '홈 거리', num(geo.home), 'm'],
    ['trip', '이동 거리', ...dist(trav.now)],
    // EKF 방위 불일치(hdg_test_ratio). 0.5 를 넘으면 PX4 가 arm 을 거부한다 (EKF2.cpp:1855)
    ['mag', '나침반', num(d.ekf_ratio && d.ekf_ratio.mag, 2), '', lvl(d.ekf_ratio && d.ekf_ratio.mag, 0.5, 1, false)],
  ],
  rec: () => [
    ['count', '비행 횟수', R ? String(R.n) : '—', '회'],
    ['time', '누적 비행', num(R && R.min), '분'],
    ['alt', '최대 고도', num(R && R.alt, 1), 'm'],
    ['spd', '최대 속도', num(R && R.spd, 1), 'm/s'],
    ['cur', '최대 전류', num(R && R.cur), 'A'],
  ],
  mis: () => [],
};
function renderTiles() {
  html('tiles', !tab || !TILES[tab] ? '' : TILES[tab](D()).map(([ic, l, v, u, c, on]) =>   // [globe] 세 뷰 모두 타일
    `<div class="tile ${c || ''}${on ? ' on' : ''}"><b class="num">${v}${u && v !== '—' ? `<small>${u}</small>` : ''}</b><span>${l}</span></div>`).join(''));
  renderCalls();
}
$('tabs').addEventListener('click', (e) => {
  const b = e.target.closest('button'); if (!b) return;
  // 연습 — 안은 비행 탭 그대로, 기체만 가상(sim.js)이다
  if (b.dataset.t === 'sim' && !SIM.on && realArmed) return;   // 실기가 시동 중(링크가 끊겼으면 마지막으로 본 값)이면 연습에 못 들어간다
  const toSim = b.dataset.t === 'sim' && !SIM.on;
  if (SIM.on && !toSim) { simStop(); tab = b.dataset.t === 'sim' ? null : b.dataset.t; }
  else if (toSim) { SIM.on = true; simStart(); tab = 'fly'; }
  else tab = tab === b.dataset.t ? null : b.dataset.t;   // 고른 탭을 다시 누르면 풀린다
  sel = null;
  if (tab === 'pf') loadParts();
  for (const x of $('tabs').children) x.classList.toggle('on', SIM.on ? x.dataset.t === 'sim' : x.dataset.t === tab);
  setView(); renderTiles(); renderInfo();
  paneSync();
});

// ── 기체 전환 — 이름을 누르면 기체 목록. 트래커 PC(localhost)에서는 그 PC 의 다른 트래커 콕핏으로 간다.
const CRAFTS = [['SHADE01', 'https://shade01.shade-signals.com/', 4400], ['DRONE01', 'https://drone01.shade-signals.com/', 4410]];
{
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  const menu = document.createElement('div');
  menu.id = 'craftMenu'; menu.hidden = true;
  menu.innerHTML = CRAFTS.map(([n, web, port]) => n === 'SHADE01' ? `<a class="on">${n}<span>✓</span></a>`
    : `<a href="${local ? `${location.protocol}//${location.hostname}:${port}/cockpit` : web}">${n}</a>`).join('');
  document.querySelector('.ident').append(menu);
  $('craft').addEventListener('click', (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; });
  document.addEventListener('click', (e) => { if (!menu.hidden && !menu.contains(e.target)) menu.hidden = true; });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') menu.hidden = true; });
}

// ── 기체 / 공간 / 지도 ───────────────────────────────────────────────
let predLine = null;
let lmap = null, trkLayer = null, trkCanvas = null, acMarker = null, homeMarker = null;
let track = [], trkHave = 0, followAt = 0, trkFit = '', trkCut = 0;   // trkCut — Del 로 지운 데까지의 점 번호
const TRK_MAX = 12000;   // server.js LIVE_TRACK_MAX
const AC_SVG = '<svg viewBox="0 0 32 32" width="34" height="34"><path d="M16 3l3 11 9 3v3l-9-1-1 7 3 2v2l-5-1-5 1v-2l3-2-1-7-9 1v-3l9-3z" fill="#3e6ae1" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/></svg>';
// 지도는 한 번만 만든다. 동시에 두 곳에서 불러도 같은 약속을 기다린다 — 두 번 돌면
// leaflet.js 가 두 번 실리고 두 번째 L.map 이 "already initialized" 로 죽는다.
let mapReady = null;
function ensureMap() { return mapReady || (mapReady = makeMap().catch((e) => { mapReady = null; throw e; })); }
async function makeMap() {
  if (!window.L) {
    await new Promise((res, rej) => { const s = document.createElement('script'); s.src = '/vendor/leaflet/leaflet.js'; s.onload = res; s.onerror = rej; document.head.append(s); });
  }
  const L = window.L;
  lmap = L.map('map', { zoomControl: false, attributionControl: true });
  lmap.setView([36.5, 127.8], 7);   // 🔴 레이어 전에 뷰부터 (live.js 와 같은 함정)
  L.tileLayer(APP ? '/tiles/{z}/{x}/{y}' : 'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    { maxZoom: 20, maxNativeZoom: 18, attribution: 'Esri World Imagery' }).addTo(lmap);
  trkCanvas = L.canvas({ padding: 0.5 });
  trkLayer = L.layerGroup().addTo(lmap);
  predLine = L.polyline([], { color: '#8fb0ff', weight: 5, opacity: 0.9, dashArray: '2 8', lineCap: 'round' }).addTo(lmap);
  acMarker = L.marker([0, 0], { icon: L.divIcon({ className: 'ac', html: AC_SVG, iconSize: [34, 34], iconAnchor: [17, 17] }), interactive: false });
  homeMarker = L.circleMarker([0, 0], { radius: 6, color: '#fff', weight: 2, fillColor: '#171a20', fillOpacity: 1 });
  lmap.on('dragstart', () => { followAt = Date.now(); });
  if (APP) measInit();
}
// 거리 재기 (앱) — 우클릭 두 번으로 두 점 사이 m. 세 번째 우클릭은 새로 시작, Esc·좌클릭은 지운다. 미션 탭에선 우클릭이 경유점이라 쉰다
function measInit() {
  const L = window.L, g = L.layerGroup().addTo(lmap);
  let a = null;
  const clear = () => { g.clearLayers(); a = null; };
  const dot = (ll) => L.circleMarker(ll, { radius: 5, color: '#fff', weight: 2, fillColor: '#171a20', fillOpacity: 1, interactive: false }).addTo(g);
  lmap.on('contextmenu', (e) => {
    if (misOnMap()) return;
    if (e.originalEvent && e.originalEvent.ctrlKey) { ZONE.pts.push([e.latlng.lat, e.latlng.lng]); zoneDraw(); return; }   // 감시 구역 점 추가
    if (!a || g.getLayers().length > 1) { clear(); a = e.latlng; dot(a); return; }
    const b = e.latlng, m = lmap.distance(a, b);
    L.polyline([a, b], { color: '#fff', weight: 2, dashArray: '6 6', interactive: false }).addTo(g);
    dot(b);
    L.marker(b, { interactive: false, icon: L.divIcon({ className: 'meas', html: `<i>${Math.round(m)} m</i>`, iconSize: [0, 0] }) }).addTo(g);
  });
  lmap.on('click', clear);
  addEventListener('keydown', (e) => { if (e.key === 'Escape') { clear(); if (ZONE.pts.length) { ZONE.pts = []; zoneDraw(); } } });
}
// 경로를 고도로 칠한다 — 꼬리선과 같은 색표로, 이 경로 안의 최저(파랑) ~ 최고(빨강).
// 같은 색 칸이 이어지는 구간을 한 선으로 묶는다. 다시 칠하기는 초당 한 번(되감기는 바로)
const TRK_BINS = 16;
let trkN = 0, trkKey = '', trkAt = 0;
// 이어 그리기 상태 — 그린 첫·끝 점, 색 범위, 지금 열린 구간(점·색·선)
let trk0 = null, trkLast = null, trkLo = 0, trkHi = 0, trkRun = null, trkB = 0, trkLine = null;
function trkColor(t) { const c = cmap(t); return `rgb(${c.map((v) => Math.round(v * 255)).join(',')})`; }
function drawTrack() {
  const n = track.length, key = n ? `${n}|${track[0][3]}|${track[n - 1][3]}` : '';
  if (key === trkKey || (n >= trkN && performance.now() - trkAt < 1000)) return;
  trkKey = key; trkAt = performance.now();
  // 앞이 그대로고 새 점이 지금 색 범위 안이면 뒤에 잇기만 한다. 아니면(새로 받음·되감기·범위 바뀜) 전부 다시
  let app = n > trkN && trkN >= 2 && track[0] === trk0 && track[trkN - 1] === trkLast;
  for (let i = trkN; app && i < n; i++) { const a = track[i][2]; if (a != null && (a < trkLo || a > trkHi)) app = false; }
  const from = app ? trkN : 1;
  trkN = n; trk0 = track[0]; trkLast = track[n - 1];
  if (!app) {
    trkLayer.clearLayers(); trkLine = null;
    if (n < 2) return;
    trkLo = Infinity; trkHi = -Infinity;
    for (const p of track) if (p[2] != null) { trkLo = Math.min(trkLo, p[2]); trkHi = Math.max(trkHi, p[2]); }
  }
  const span = Math.max(1, trkHi - trkLo);   // 1 m 안쪽 차이는 한 색
  const bin = (p) => p[2] == null ? 0 : Math.min(TRK_BINS - 1, Math.floor((p[2] - trkLo) / span * TRK_BINS));
  if (!app) { trkRun = [[track[0][0], track[0][1]]]; trkB = bin(track[0]); }
  for (let i = from; i < n; i++) {
    const p = track[i], k = bin(p);
    trkRun.push([p[0], p[1]]);
    if (k !== trkB || i === n - 1) {
      if (trkLine) trkLine.setLatLngs(trkRun);
      else trkLine = window.L.polyline(trkRun, { renderer: trkCanvas, color: trkColor((trkB + 0.5) / TRK_BINS), weight: 3, opacity: 0.95, interactive: false }).addTo(trkLayer);
      if (k !== trkB) { trkRun = [[p[0], p[1]]]; trkB = k; trkLine = null; }
    }
  }
}
// ---- 전파 (ESM 방탐) — 전파 버튼을 켜면 SHADEX 가 기체 Pi5 의 ESM 에 방탐 결과를 요청해, 지도 위 지상에 추정 범위(노란 타원)를 그린다.
// 기본 꺼짐(앱을 켤 때마다). 실시간: 3초마다 /api/esm/df (늦거나 실패해도 화면은 기다리지 않는다). 재생: 로그에 함께 남은 것(frames.esm.df)을 그 시각대로
const ESM = { on: false, live: [], t: null, key: '', layer: null, lbl: null };
const esmName = (n) => /^LTE UL/.test(n || '') ? '휴대폰' : (n || '미상 신호');
// 감시 구역 (지오펜스) — 지도에서 Ctrl+우클릭한 점들을 이은 다각형. 있으면 그 안의 결과만. Esc 로 지운다
const ZONE = { pts: [], layer: null };
function inZone(f) {
  const P = ZONE.pts; if (P.length < 3) return true;
  let c = false;
  for (let i = 0, j = P.length - 1; i < P.length; j = i++) {
    const [yi, xi] = P[i], [yj, xj] = P[j];
    if ((yi > f.lat) !== (yj > f.lat) && f.lon < (xj - xi) * (f.lat - yi) / (yj - yi) + xi) c = !c;
  }
  return c;
}
function esmFixes() { return esmAll().filter(inZone); }
function esmAll() {
  if (!ESM.on) return [];
  if (!pb.on) return ESM.live;
  const a = pb.fl && pb.fl.esm && pb.fl.esm.df;
  if (!a || !a.length) return [];
  let lo = 0, hi = a.length - 1, k = -1;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (a[m][0] <= pb.t) { k = m; lo = m + 1; } else hi = m - 1; }
  return k < 0 ? [] : a[k][1];
}
function esmRing(f) {   // 95 % 타원 — 긴 반경 a95 가 동쪽에서 반시계 ang 도 (ESM 과 같은 약속)
  const r = f.ang * Math.PI / 180, ca = Math.cos(r), sa = Math.sin(r), k = 111320, kl = k * Math.cos(f.lat * Math.PI / 180), out = [];
  for (let i = 0; i < 48; i++) {
    const t = i / 48 * 2 * Math.PI, x = f.a95 * Math.cos(t), y = f.b95 * Math.sin(t);
    out.push([f.lat + (x * sa + y * ca) / k, f.lon + (x * ca - y * sa) / kl]);
  }
  return out;
}
function esmDraw() {
  if (!lmap) return;
  const fx = esmFixes(), key = ZONE.pts.length + '|' + fx.map((f) => `${f.lat},${f.lon},${f.a95},${f.b95},${f.ang}`).join(';');
  if (key === ESM.key) return;
  ESM.key = key;
  const L = window.L;
  if (!ESM.layer) { ESM.layer = L.layerGroup().addTo(lmap); ESM.lbl = L.layerGroup().addTo(lmap); }
  ESM.layer.clearLayers(); ESM.lbl.clearLayers();
  for (const f of fx) {
    L.polygon(esmRing(f), { color: '#ffd600', weight: 2, fillColor: '#ffd600', fillOpacity: 0.22, interactive: false }).addTo(ESM.layer);
    L.circleMarker([f.lat, f.lon], { radius: 4, color: '#171a20', weight: 1.5, fillColor: '#ffd600', fillOpacity: 1, interactive: false }).addTo(ESM.layer);
  }
  // 이름표는 30 m 안에 모인 것끼리 하나 (한 건물 안의 휴대폰들은 한 덩어리로 보이는 게 맞다) — "휴대폰 3"
  const used = new Set();
  fx.forEach((f, i) => {
    if (used.has(i)) return;
    const grp = fx.map((g, k) => [g, k]).filter(([g, k]) => !used.has(k) && esmName(g.name) === esmName(f.name) && lmap.distance([f.lat, f.lon], [g.lat, g.lon]) < 30);
    grp.forEach(([, k]) => used.add(k));
    const la = grp.reduce((a, [g]) => a + g.lat, 0) / grp.length, lo = grp.reduce((a, [g]) => a + g.lon, 0) / grp.length;
    L.marker([la, lo], { interactive: false, icon: L.divIcon({ className: 'esmT', html: `<i>${esmName(f.name)}${grp.length > 1 ? ' ' + grp.length : ''}</i>`, iconSize: [0, 0] }) }).addTo(ESM.lbl);
  });
}
function zoneDraw() {
  const L = window.L;
  if (!ZONE.layer) ZONE.layer = L.layerGroup().addTo(lmap);
  ZONE.layer.clearLayers();
  const P = ZONE.pts;
  if (P.length >= 3) L.polygon(P, { color: '#fff', weight: 2, dashArray: '6 6', fillColor: '#fff', fillOpacity: 0.08, interactive: false }).addTo(ZONE.layer);
  else if (P.length === 2) L.polyline(P, { color: '#fff', weight: 2, dashArray: '6 6', interactive: false }).addTo(ZONE.layer);
  for (const p of P) L.circleMarker(p, { radius: 5, color: '#fff', weight: 2, fillColor: '#171a20', fillOpacity: 1, interactive: false }).addTo(ZONE.layer);
  ESM.key = '-'; esmDraw();
}
async function esmPoll() {
  clearTimeout(ESM.t);
  if (!ESM.on) return;
  if (!pb.on) {
    try {
      const r = await fetch('/api/esm/df', { cache: 'no-store', signal: AbortSignal.timeout(2500) });
      const j = r.ok ? await r.json() : null;
      ESM.live = (j && j.fixes) || [];
      $('esmSt')?.classList.toggle('warn', !r.ok);
    } catch { $('esmSt')?.classList.add('warn'); }
  }
  if (ESM.on) ESM.t = setTimeout(esmPoll, 3000);
}
function esmSet(on) {
  ESM.on = on; ESM.live = []; ESM.key = '-';
  const b = $('esmSt'); if (b) { b.classList.toggle('on', on); b.classList.remove('warn'); }
  esmDraw(); esmPoll();
}
function renderMap() {
  if (!lmap) return;
  const d = D();
  drawTrack();
  esmDraw();
  const dd = D(), pts = [];
  if (pred.show && dd.lat != null) {
    let la = dd.lat, lo = dd.lon, chi = pred.chi;
    pts.push([la, lo]);
    for (let i = 0; i < 20; i++) {   // 10초를 0.5초씩
      chi += pred.omega * 0.5;
      const r = THREE.MathUtils.degToRad(chi), ds = pred.v * 0.5;
      la += ds * Math.cos(r) / 111320; lo += ds * Math.sin(r) / (111320 * Math.cos(la * Math.PI / 180));
      pts.push([la, lo]);
    }
  }
  predLine.setLatLngs(pts);
  const hm = Array.isArray(S.home) ? { lat: S.home[0], lon: S.home[1] } : S.home;
  if (hm && hm.lat != null) homeMarker.setLatLng([hm.lat, hm.lon]).addTo(lmap);
  if (d.lat != null && d.lon != null) {
    acMarker.setLatLng([d.lat, d.lon]).addTo(lmap);
    const el = acMarker.getElement();
    if (el) el.firstChild.style.transform = `rotate(${d.hdg || 0}deg)`;
    // 손으로 끈 뒤 8초는 따라가지 않는다 (live.js 와 같은 규칙)
    // 가운데 50% 안이면 그대로 둔다 — 매번 setView 하면 Leaflet 이 받는 중인 타일을 버려 바탕이 하얗게 깜빡인다
    if (tab !== 'mis' && Date.now() - followAt > 8000 && (lmap.getZoom() < 17 || !lmap.getBounds().pad(-0.25).contains([d.lat, d.lon])))
      lmap.setView([d.lat, d.lon], Math.max(lmap.getZoom(), 17), { animate: false });
  } else if (track.length && tab !== 'mis' && Date.now() - followAt > 8000) {
    // 위치가 없으면 항적에 맞춘다 — 항적이 바뀌었을 때 한 번만 (매번 맞추면 지도를 못 움직인다)
    const k = `${track.length}|${track[0][0]}|${track[0][1]}`;
    if (k !== trkFit) { trkFit = k; lmap.fitBounds(window.L.latLngBounds(track.map((p) => [p[0], p[1]])), { padding: [40, 40] }); }
  }
}
async function setMode(m) {
  mode = m;
  document.querySelector('.main').classList.toggle('mapmode', m === 'map');
  if (m === 'map') { await ensureMap(); lmap.invalidateSize(); trkHave = 0; track = []; if (!pb.on) pollLive(true); }
  renderTiles(); renderInfo(); resize();
}
// 기체 / 공간 / 지도 — 공간은 기체 화면에 브이월드 땅·건물을 얹는다 (cockpit-globe.js) [globe], 지도는 위에서 내려다본 2D 위성사진
const VIEW_ORDER = ['3d', 'geo3d', 'map'];
let viewMode = '3d';
function pickView(v) {
  if (v !== 'geo3d' && PILOT.on) { PILOT.on = false; $('pilotBtn').classList.remove('on'); }   // 기체·지도로 가면 조종사 시점도 끈다
  viewMode = v;
  sat.g3 = v === 'geo3d';   // [globe]
  document.querySelector('.main').classList.toggle('geo3dmode', v === 'geo3d');   // [globe]
  const want = v === 'map' ? 'map' : '3d';
  if (mode !== want) setMode(want);
  if (v === 'geo3d') { gForce = true; trkHave = 0; track = []; ensureGlobe(); if (!pb.on) pollLive(true); }   // [globe] 항적을 받게, 재진입 시 전부 재동기
  if (globe) globe.setActive(v === 'geo3d');                          // [globe]
  for (const b of document.querySelectorAll('#modes button')) b.classList.toggle('on', b.dataset.m === v);
}
$('modes').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) pickView(b.dataset.m); });

// [globe] 3D 뷰 — 처음 열 때만 모듈을 불러온다. 지우려면 이 블록과 위 [globe] 줄들, cockpit-globe.js·vendor/3d-tiles 를 지운다.
const VWORLD_KEY = '5ADF4480-BD49-48FC-963F-1401671F0D38';
let globe = null, globeLoading = null;
// [globe] 지형 격자 밖(새 비행장)이면 평평한 땅 — 높이는 홈 해발(기체 GNSS 해발 − 상대고도). 홈이 100 m 넘게 옮겨지면 다시 잡는다
let gFlat = null;
function groundAt(lat, lon) {
  const g = demAt(lat, lon);
  if (g != null || DEM.st < 2) return g;
  const hs = geo.hs || (Array.isArray(S.home) ? S.home : null) || SAT_FIELD;
  if (gFlat && Math.hypot((hs[0] - gFlat.lat) * 111320, (hs[1] - gFlat.lon) * 111320 * Math.cos(hs[0] * Math.PI / 180)) > 100) gFlat = null;
  if (!gFlat) { const d = D(); gFlat = { lat: hs[0], lon: hs[1], h: d.alt_msl != null && d.alt != null ? d.alt_msl - d.alt : 0 }; }
  return gFlat.h;
}
function ensureGlobe() {
  if (globe || globeLoading) return;
  demLoad();   // 지형 고도(홈·항적·미션 해발)를 쓰려면 DEM 이 필요하다
  globeLoading = import('/cockpit-globe.js?v=12')
    .then((m) => { globe = m.createGlobe({ parent: world, camera, renderer, G, FLOOR, demAt: groundAt, key: VWORLD_KEY, keep: APP }); globe.setActive(viewMode === 'geo3d'); gForce = true; globeFeed(); })
    .catch((e) => { console.error('[globe] 로드 실패:', e); globeLoading = null; });
}
// [globe] 항적·미션 — 바뀔 때만 보낸다. gForce 면 한 번 전부 다시 보낸다(뷰 재진입·모듈 준비 직후).
// 기체·자세는 기체 화면 그대로라 보낼 것이 없다. 재생 중 항적은 꼬리 궤적(trailStep)이 그린다.
let gCur = null, gRtlSig = '', gTrkN = 0, gTrkReset = false, gMisSig = '', gForce = false, gTrk0 = null, gTrkL = null, gTrkH = NaN;
function globeFeed() {
  if (!globe || viewMode !== 'geo3d') return;
  const force = gForce; gForce = false;
  const hs = geo.hs || (Array.isArray(S.home) ? S.home : null);
  const homeAmsl = hs ? groundAt(hs[0], hs[1]) : null;
  globe.showTrack(!pb.on);
  if (pb.on) gTrkReset = true;   // 재생이 끝나면 전부 다시
  // 항적은 새 점만 붙인다 — 앞이 바뀌었으면(새로 받음·앞을 잘라 냄) 또는 홈 해발이 바뀌었으면 전부 다시
  const n = track.length;
  if (homeAmsl != null && !pb.on && (force || gTrkReset || n !== gTrkN)) {   // 재생 중에는 숨긴다 — 보내지 않는다
    const cv = (p) => { const h = homeAmsl + (p[2] || 0), g = demAt(p[0], p[1]); return [p[0], p[1], g == null ? h : Math.max(h, g)]; };   // 지면 아래로 안 내려간다
    const same = n >= gTrkN && (!gTrkN || (track[0] === gTrk0 && track[gTrkN - 1] === gTrkL));
    const all = force || gTrkReset || !same || !(Math.abs(homeAmsl - gTrkH) <= 0.1);
    if (all) globe.setTrack(track.map(cv)); else if (n > gTrkN) globe.addTrack(track.slice(gTrkN).map(cv));
    gTrkN = n; gTrk0 = track[0]; gTrkL = track[n - 1]; gTrkH = homeAmsl; gTrkReset = false;
  }
  // 재생 중에는 지금 FC·미션 탭의 것이 아니라 그 비행의 미션·RTL
  const mv = (pb.on ? (pb.fl?.mission || []).map((m) => ({ lat: m[0], lon: m[1], seq: m[2], cmd: m[3], alt: m[4], frame: m[5] })) : misView()).map((it, i) => ({ ...it, n: i + 1 })).filter(misPos);
  const misSig = `${homeAmsl == null ? 'x' : homeAmsl.toFixed(1)}|` + mv.map((it) => `${it.seq},${it.lat},${it.lon},${it.alt},${it.cmd}`).join(';');
  if (force || misSig !== gMisSig) {
    gMisSig = misSig;
    globe.setMission(mv.map((it) => { const h = misAmsl(it, homeAmsl); return [it.lat, it.lon, h, it.seq, it.cmd, it.n, h == null || homeAmsl == null ? null : Math.round(h - homeAmsl)]; }).filter((p) => p[2] != null));
  }
  const wp = D().wp_seq ?? null;
  if (force || wp !== gCur) { gCur = wp; globe.setCur(wp); }
  const rt = pb.on && homeAmsl != null ? pb.fl?.rtl || [] : [];
  const rtSig = `${homeAmsl == null ? 'x' : homeAmsl.toFixed(1)}|${JSON.stringify(rt)}`;
  if (force || rtSig !== gRtlSig) { gRtlSig = rtSig; globe.setRtl(rt.map((g) => g.map((p) => [p[0], p[1], homeAmsl + p[2]]))); }
}
// 왼쪽 Ctrl 을 혼자 눌렀다 떼면 기체 → 공간 → 지도 순으로 돈다. 다른 키·클릭·휠과 섞이면(Ctrl+C 등) 안 돈다
let ctrlAlone = false;
addEventListener('keydown', (e) => { if (e.code === 'ControlLeft') { if (!e.repeat) ctrlAlone = true; } else ctrlAlone = false; });
addEventListener('pointerdown', () => { ctrlAlone = false; });
addEventListener('wheel', () => { ctrlAlone = false; }, { passive: true });
addEventListener('keyup', (e) => {
  if (e.code !== 'ControlLeft' || !ctrlAlone) return;
  ctrlAlone = false;
  pickView(VIEW_ORDER[(VIEW_ORDER.indexOf(viewMode) + 1) % VIEW_ORDER.length]);
});

// ── 비행 전 점검 ─────────────────────────────────────────────────────
// 점검 스트림(/api/preflight/stream)과 암호(sessionStorage pf_pw).
const pf = { state: 'idle', groups: [], res: {}, prog: {}, verdict: null, error: null, at: null, open: null, bayLevel: {} };
let pfPw = '';
try { pfPw = sessionStorage.getItem('pf_pw') || ''; } catch { /* 사설 모드 */ }
const PF_SECS = 10;
const PF_MARK = { blk: '✖', warn: '▲', ok: '✔', info: '·' };

function pfBayLevels() {
  const out = {};
  for (const g of Object.values(pf.res)) {
    for (const k of PF_BAY[g.name] || []) {
      if (!out[k] || LV_RANK[g.level] > LV_RANK[out[k]]) out[k] = g.level;
    }
  }
  pf.bayLevel = out;
}
// 🔴 와이파이(동글·Pi5) — ELRS 와 같은 2.4 GHz 라 비행 전에 끈다. 켜져 있으면 NO GO (앱만, 2026-11-08)
let pfWifi = null;   // null 받는 중 · {dongle, pi: true 켜짐·false 꺼짐·null 모름, usb: 동글 USB 로 LTE}
async function wifiLoad() {
  try { const r = await misApi('/api/wifi'); pfWifi = r.status === 200 ? r.j : {}; } catch { pfWifi = {}; }
  if (tab === 'pf' && APP) renderPf();
}
// 동글은 USB 로 붙어 와이파이가 꺼져 있어야 GO — 못 읽었거나 USB 가 없으면 NO GO
const wifiOk = (k) => k === 'dongle' ? !!pfWifi.usb && pfWifi.dongle === false : pfWifi.pi === false;
function wifiRows() {
  if (!APP || !pfWifi) return '';
  return [['dongle', '동글 와이파이'], ['pi', 'Pi5 와이파이']].map(([k, name]) => {
    if (wifiOk(k)) return `<li class="ok"><div class="wf"><span>${name}</span><b>GO</b></div></li>`;
    return `<li class="blk"><div class="wf"><span>${name}</span>` + (wfBusy[k] ? '<span class="r"><i class="wfspin"></i><b>NO GO</b></span>' : pfWifi[k] && pfWifi.usb
      ? `<span class="r"><button class="wfoff" data-wf="${k}">OFF</button><b>NO GO</b></span>` : '<b>NO GO</b>') + '</div></li>';
  }).join('');
}
// 끄기 명령 직후엔 아직 켜져 있을 수 있다 — 꺼질 때까지 1초마다 다시 읽는다 (최대 20초)
const wfBusy = {};
async function wifiOff(k) {
  wfBusy[k] = true;
  renderPf();
  try {
    let r = await misApi('/api/wifi', { off: k });
    if (r.status === 200) {
      pfWifi = r.j;
      for (let i = 0; i < 20 && !wifiOk(k); i++) {
        await new Promise((ok) => setTimeout(ok, 1000));
        try { r = await misApi('/api/wifi'); if (r.status === 200) pfWifi = r.j; } catch { /* 다음 주기 */ }
      }
    }
  } catch { /* 아래에서 OFF 로 되돌린다 */ }
  delete wfBusy[k];
  if (tab === 'pf') renderPf();
}
function renderPf() {
  const box = $('info');
  let h = '';
  if (pf.verdict) {
    const go = pf.verdict === 'GO' && !(APP && !(pfWifi && wifiOk('dongle') && wifiOk('pi')));
    h += `<div class="verdict ${go ? 'ok' : 'blk'}">${go ? 'GOOD TO GO' : 'NO GO'}</div>`;
  }
  if (pf.error) {
    h += `<div class="pferr"><b>${esc(pf.error)}</b></div>`;
  }
  if (pf.groups.length) {
    h += '<ol class="pfl">' + pf.groups.map((g) => {
      const r = pf.res[g.name];
      const p = pf.prog[g.name];
      const right = r ? esc(r.verdict) : p > 0 ? Math.round(p * 100) + '%' : '대기';
      const cls = r ? r.level : p > 0 ? 'run' : 'wait';
      let body = '';
      if (r && pf.open === g.name) {
        body = '<div class="pfb">' + (r.items.length ? r.items.map((it) =>
          `<div class="it ${it.level}"><i>${PF_MARK[it.level] || '·'}</i><span>${esc(it.name)}</span><em>${esc(it.detail)}</em></div>`).join('')
          : '<div class="it info"><span>항목 없음</span></div>') + '</div>';
      }
      return `<li class="${cls}" style="--pct:${r ? 100 : Math.round((p || 0) * 100)}%"><button data-g="${esc(g.name)}"><span>${esc(g.label)}</span><b>${right}</b></button>${body}</li>`;
    }).join('') + wifiRows() + '</ol>';
  }
  h += `<button class="pfgo" id="pfGo" ${pf.state === 'run' ? 'disabled' : ''}>${pf.state === 'run' ? '점검 중' : pf.verdict || pf.error ? '다시 점검' : '기체 점검'}</button>`;
  box.innerHTML = h;
  $('pfGo').onclick = () => pfRun();
}
$('info').addEventListener('click', async (e) => {
  const w = e.target.closest('[data-wf]');
  if (w) { wifiOff(w.dataset.wf); return; }
  const g = e.target.closest('[data-g]');
  if (!g || !pf.res[g.dataset.g]) return;
  pf.open = pf.open === g.dataset.g ? null : g.dataset.g;
  renderPf();
});

function pfAsk(err) {
  $('pwErr').hidden = !err; $('pwErr').textContent = err || '';
  $('modal').hidden = false; $('pw').value = ''; $('pw').focus();
}
$('pwCancel').onclick = () => { $('modal').hidden = true; };
$('modal').addEventListener('click', (e) => { if (e.target === $('modal')) $('modal').hidden = true; });
$('pwForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const v = $('pw').value;
  if (!v) return;
  pfPw = v; $('modal').hidden = true; pfRun();
});

function pfLine(d) {
  if (d.t === 'agent' || d.t === 'start' || d.t === 'done') if (d.at) pf.at = d.at;
  if (d.t === 'start') { pf.groups = d.groups || []; pf.res = {}; pf.prog = {}; }
  else if (d.t === 'prog') Object.assign(pf.prog, d.progress || {});
  else if (d.t === 'group') pf.res[d.group.name] = d.group;
  else if (d.t === 'done') {
    for (const g of d.groups || []) pf.res[g.name] = g;
    if (d.error) pf.error = String(d.error); else pf.verdict = d.verdict;
    pf.state = 'done';
  }
  pfBayLevels();
  if (tab === 'pf' && APP) renderPf();
}

async function pfRun() {
  if (pf.state === 'run') return;
  if (!pfPw && !APP) { pfAsk(); return; }          // 앱(rim3 로컬 백엔드)은 암호가 없다
  Object.assign(pf, { state: 'run', groups: [], res: {}, prog: {}, verdict: null, error: null, open: null, bayLevel: {} });
  pfWifi = null;
  if (APP) wifiLoad();
  renderPf();
  try {
    const res = await fetch('/api/preflight/stream?t=' + PF_SECS, { method: 'POST', body: '{}',
      headers: { 'X-Preflight-Password': pfPw, 'Content-Type': 'application/json', 'X-SHADEX': '1' } });
    if (res.status === 401) {
      res.body?.cancel();
      pfPw = ''; try { sessionStorage.removeItem('pf_pw'); } catch { /* 사설 모드 */ }
      pf.state = 'idle'; renderPf(); pfAsk('암호 오류'); return;
    }
    try { sessionStorage.setItem('pf_pw', pfPw); } catch { /* 사설 모드 */ }
    if (!(res.headers.get('content-type') || '').includes('ndjson')) {
      let msg = null;
      try { msg = (await res.json()).error; } catch { /* 본문 없음 */ }
      pf.error = res.status === 409 ? '다른 점검 중' : res.status === 429 ? '잠시 후 재시도' : String(msg || '점검 실패');
      pf.state = 'done'; renderPf(); return;
    }
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
        if (!line) continue;
        try { pfLine(JSON.parse(line)); } catch { /* 반쪽 줄 */ }
      }
    }
  } catch (e) {
    pf.error = '연결 실패';
  }
  // 판정 줄(done) 없이 스트림이 끝나면 중간에 끊긴 것이다.
  if (pf.state === 'run') { pf.state = 'done'; if (!pf.verdict && !pf.error) pf.error = '점검 중단'; }
  if (tab === 'pf' && APP) renderPf();
}

// ── 로그 재생 ────────────────────────────────────────────────────────
// 서버 재생 엔진(/api/playback/*, mav_live.py)을 그대로 쓴다. 상태가 실시간과
// 같은 모양이라 화면의 모든 칸이 그대로 채워진다 — 여기서는 시각만 넘긴다.
// 서버는 이름으로만 찾는다(열린 파일이 없다) — 보는 사람마다 따로 재생한다.
// 기록 탭을 고르면 좌측 패널이 로그 목록이 되고, 하나를 누르면 그 로그가 재생된다.
const RATES = [1, 2, 4, 8];
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
// 목록의 `utc` 는 이름과 달리 파일명에서 온 **한국시간**이다 — 다시 +9 하지 않고 그대로 쓴다.
const fmtWhen = (kst) => { const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(kst || '');
  return m ? `${m[1]}.${m[2]}.${m[3]} ${m[4]}:${m[5]}` : ''; };
const PB_BADGE = { flight: '비행', hover: '호버', ground: '지상', abort: '즉시 해제', noarm: '시동 없음', unknown: '판정 불가' };
const PB_AUTO = { misn: '미션', rtl: 'RTL', fw: '순항' };

const rec = { rows: null, at: 0, err: false, f: null, cams: null };
const REC_F = [['fw', '순항'], ['misn', '미션'], ['rtl', 'RTL']];   // 누르면 그 종류만, 다시 누르면 풀린다. 호버는 목록에 안 낸다
// 기내 녹화가 있는 비행 — Pi5 녹화 목록(앱만)의 [t0, t1] 이 로그 [시작, 시작+길이] 와 겹치면. utc 는 한국시간이다
const recCam = (x) => {
  const s = Date.parse((x.utc || '') + '+09:00') / 1000;
  return !!rec.cams && Number.isFinite(s) && rec.cams.some((r) => r.t0 <= s + (x.duration || 0) && r.t1 >= s);
};
async function recCams() {
  if (!APP) return;
  try {
    const r = await fetch('/api/cam/recs', { cache: 'no-store' });
    if (!r.ok) { r.body?.cancel(); return; }
    const j = await r.json();
    if (Array.isArray(j)) { rec.cams = j; recDraw(); }
  } catch { /* 녹화 목록 없음 — 아이콘만 안 뜬다 */ }
}
async function recLoad(force) {
  if (!force && rec.rows && Date.now() - rec.at < 60000) { recDraw(); return; }
  recCams();
  try {
    const r = await fetch('/api/logs' + (force ? '?refresh=1' : ''), { cache: 'no-store' });
    if (!r.ok) { r.body?.cancel(); throw new Error(); }   // 안 읽은 본문은 /dev/shm 을 붙잡는다 (preload.js)
    const lj = await r.json();
    // 백엔드가 배열로 정규화해 준다 — title `log_98 · 2026-08-25 18:11`, utc(한국시간), 일시 내림차순
    rec.rows = (Array.isArray(lj) ? lj : (lj.logs || []).map((x) => ({ ...x, utc: x.utc || (x.when || '').replace(' ', 'T') })))
      .filter((x) => !x.error && !x.corrupt)
      .sort((a, b) => (b.utc || '').localeCompare(a.utc || '') || (b.num ?? -1) - (a.num ?? -1));
    rec.at = Date.now(); rec.err = false;
  } catch { rec.err = true; }
  recDraw();
}
function recDraw() {
  if (!rec.rows) { txt('recMsg', rec.err ? '목록 오류' : ''); return; }
  const rows = rec.rows.filter((x) => x.badge !== 'hover' && (!rec.f || (x.auto || []).includes(rec.f)));
  html('recF', REC_F.map(([k, n]) => `<button data-f="${k}"${rec.f === k ? ' class="on"' : ''}>${n}</button>`).join(''));
  txt('recMsg', rec.err ? '목록 오류' : rows.length ? '' : '로그 없음');
  $('recMsg').hidden = !$('recMsg').textContent;
  html('recList', rows.map((x) => {
    const cls = [x.name === pb.name && !$('pbBar').hidden ? 'on' : '', x.seen ? 'seen' : ''].filter(Boolean).join(' ');   // seen — 이 PC 에 재생 데이터가 있다 (앱 백엔드)
    const row = `<button data-log="${esc(x.name)}" data-utc="${esc(x.utc || '')}"${cls ? ` class="${cls}"` : ''}>
      <span class="w">${esc(x.title || fmtWhen(x.utc) || x.name)}</span><span class="t">${x.badge === 'flight' ? '' : `<span class="b ${esc(x.badge || '')}">${PB_BADGE[x.badge] || '—'}</span>`}${(x.auto || []).map((a) => `<span class="b ${esc(a)}">${esc(PB_AUTO[a] || a)}</span>`).join('')}</span>
      <span class="n">${recCam(x) ? '<svg class="cm" aria-label="영상"><use href="#i-cam"/></svg>' : ''}${esc(mins(x.duration))}</span><span class="n">${x.alt_max != null ? x.alt_max.toFixed(0) + ' m' : '—'}</span></button>`;
    return REC_DEL ? `<div class="sw"><span class="del" data-del="${esc(x.name)}" data-fl="${esc(x.flight || '')}" aria-label="삭제">${TRASH}</span>${row}</div>` : row;
  }).join(''));
}
// 로그 지우기 — rim3 앱만. 줄을 왼쪽으로 밀면 휴지통, 누르면 바로 지운다 (랩서버·rim3·Pi5 사본. FC SD 원본은 그대로)
const REC_DEL = APP && !REMOTE;
const TRASH = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>';
const SW_W = 64;
let swDrag = null, swMoved = false;
const swClose = (keep) => document.querySelectorAll('#recList .sw.open').forEach((e) => { if (e !== keep) e.classList.remove('open'); });
if (REC_DEL) {
  $('recList').addEventListener('pointerdown', (e) => {
    const el = e.target.closest('.sw');
    if (el && !liveArmed && !e.target.closest('.del')) swDrag = { el, x0: e.clientX, dx: 0, open: el.classList.contains('open') };
  });
  addEventListener('pointermove', (e) => {
    if (!swDrag) return;
    swDrag.dx = e.clientX - swDrag.x0;
    if (Math.abs(swDrag.dx) < 6) return;
    const b = swDrag.el.querySelector('button');
    swDrag.el.classList.add('drag');
    b.style.transition = 'none';
    b.style.transform = `translateX(${Math.max(-SW_W, Math.min(0, (swDrag.open ? -SW_W : 0) + swDrag.dx))}px)`;
  });
  addEventListener('pointerup', () => {
    if (!swDrag) return;
    const { el, dx, open } = swDrag;
    swDrag = null;
    const b = el.querySelector('button');
    b.style.transition = b.style.transform = '';
    el.classList.remove('drag');
    if (Math.abs(dx) < 6) return;
    swMoved = true;                     // 민 것은 클릭(재생)이 아니다
    swClose(el);
    el.classList.toggle('open', (open ? -SW_W : 0) + dx < -SW_W / 2);
  });
}
async function recDelete(t) {
  if (liveArmed) return;   // 시동 중에는 지우지 않는다 (백엔드도 409)
  const sw = t.closest('.sw'), name = t.dataset.del;
  sw.classList.add('gone');
  try {
    const r = await fetch('/api/logs/delete', { method: 'POST', cache: 'no-store', body: JSON.stringify({ name, flight: t.dataset.fl }),
      headers: { 'Content-Type': 'application/json', 'X-SHADEX': '1' } });
    r.body?.cancel();
    if (!r.ok) throw new Error();
    if (pb.name === name && pb.on) pbStop();
    rec.rows = (rec.rows || []).filter((x) => x.name !== name);
    recDraw(); loadRec();
  } catch { sw.classList.remove('gone', 'open'); }
}
// 업로드 — FC 로그 → 랩서버 (백엔드 /api/logs/sync). 도는 중 · 올라간 개수 · 불가(빨강)
const sync = { st: null, timer: 0 };
function upPaint() {
  const b = $('pbUp');
  if (!b) return;
  const s = sync.st || {};
  // 진행 중 = 도는 원 · 완료 = 올린 개수 · 실패나 사유가 붙은 완료 = 세모 경고
  const bad = s.state === 'error' || (s.state === 'done' && s.reason);
  b.className = 'up' + (s.state === 'running' ? ' run' : bad ? ' bad' : s.state === 'done' ? ' ok' : '');
  b.title = bad ? s.reason || '오류' : '업로드';
  b.lastChild.textContent = s.state === 'done' ? String(s.uploaded || 0) : '';
  b.querySelector('.pct').textContent = s.state === 'running' && s.pct != null ? String(s.pct) : '';
}
function upNext(was) {
  clearTimeout(sync.timer);
  if (sync.st.state === 'running') sync.timer = setTimeout(upPoll, 1500);
  else if (was === 'running' && sync.st.state === 'done') { rec.at = 0; if (tab === 'rec') recLoad(true); }
}
async function upPoll() {
  try {
    const r = await fetch('/api/logs/sync', { cache: 'no-store' });
    if (!r.ok) { r.body?.cancel(); return; }
    const was = sync.st && sync.st.state;
    sync.st = await r.json();
    upPaint(); upNext(was);
  } catch {}
}
async function upStart() {
  if (sync.st && sync.st.state === 'running') return;
  sync.st = { state: 'running' }; upPaint();
  try {
    const r = await fetch('/api/logs/sync', { method: 'POST', cache: 'no-store', body: '{}', headers: { 'Content-Type': 'application/json', 'X-SHADEX': '1' } });
    sync.st = r.ok ? await r.json() : (r.body?.cancel(), { state: 'error', reason: '서버 불가' });
  } catch { sync.st = { state: 'error', reason: '서버 불가' }; }
  upPaint(); upNext('running');
}
$('recF').addEventListener('click', (e) => {
  const b = e.target.closest('[data-f]');
  if (b) { rec.f = rec.f === b.dataset.f ? null : b.dataset.f; recDraw(); }
});
$('recX').addEventListener('click', () => document.querySelector('#tabs [data-t=rec]').click());   // 로그 탭을 다시 누른 것과 같다 — 탭이 풀린다
$('recList').addEventListener('click', (e) => {
  if (swMoved) { swMoved = false; return; }
  const del = e.target.closest('[data-del]');
  if (del) { recDelete(del); return; }
  const open = e.target.closest('.sw.open');
  if (open || document.querySelector('#recList .sw.open')) { swClose(); return; }   // 열린 휴지통은 먼저 닫는다
  const b = e.target.closest('[data-log]');
  if (b) pbStart(b.dataset.log, b.dataset.utc);
});

const sleep = (ms) => new Promise((z) => setTimeout(z, ms));
async function pbStart(name, utc) {
  const my = ++pb.req;   // 기다리는 사이 다른 파일을 고르거나 닫으면 이 열기는 버린다
  if (pb.on) await pbStop(true);
  pb.name = name; pb.when = fmtWhen(utc) || name;
  document.querySelector('.main').classList.add('pbmode');
  $('pbBar').hidden = false;
  $('pbName').textContent = pb.when;
  $('pbSeek').disabled = true;
  pb.t = 0; pbSync();
  recDraw();
  const q = '?name=' + encodeURIComponent(name);
  let fl;
  try {
    const r = await fetch('/api/playback/open' + q, { cache: 'no-store' });
    await r.arrayBuffer();
    if (!r.ok) throw new Error();
    for (let i = 0; ; i++) {   // 큰 로그는 굽는 데 수십 초 걸린다
      const info = await (await fetch('/api/playback/info' + q, { cache: 'no-store' })).json();
      if (my !== pb.req) return;
      if (info.state === 'ready') { pb.dur = info.dur; break; }
      if (info.state === 'error' || info.state === 'idle' || i > 450) throw new Error();   // 3분
      await sleep(400);
    }
    const fr = await fetch('/api/playback/frames' + q, { cache: 'no-store' });
    if (!fr.ok) { fr.body?.cancel(); throw new Error(); }
    fl = await fr.json();
    if (APP) { const x = (rec.rows || []).find((y) => y.name === name); if (x && !x.seen) { x.seen = true; recDraw(); } }   // 앱은 열면서 이 PC 에 남겼다
  } catch {
    if (my !== pb.req) return;
    txt('pbTime', '열기 실패');
    camMode();
    pollLive();   // 실시간으로 돌아간다 — 앞 재생을 닫았으면 화면이 멈춰 있다
    return;
  }
  if (my !== pb.req) return;
  pb.fl = fl;
  pb.fl.ix = Object.fromEntries(pb.fl.keys.map((k, c) => [k, c]));
  clearTimeout(pollTimer);
  Object.assign(pb, { on: true, t: 0, playing: true, last: performance.now() });
  document.body.classList.add('replay');
  $('pbName').textContent = pb.when;
  $('pbSeek').disabled = false;
  trkHave = 0; track = [];
  camMode();   // 캠이 켜져 있으면 실시간을 끊고 녹화로
  pbTick();
  clearInterval(pb.timer);
  pb.timer = setInterval(pbTick, 200);   // 칸·HUD 는 5 Hz, 기체는 화면 프레임마다(pbAdvance)
}
async function pbStop(keepBar) {
  clearInterval(pb.timer);
  Object.assign(pb, { on: false, playing: false, fl: null });
  document.body.classList.remove('replay');
  if (keepBar) vpStop(); else camMode();   // 다른 로그로 넘어가는 중이면 실시간을 다시 붙이지 않는다
  if (!keepBar) { pb.req++; $('pbBar').hidden = true; document.querySelector('.main').classList.remove('pbmode'); }
  // 실시간으로 돌아간다 — 로그의 항적을 지우고 다시 받는다
  S = { live: false, d: {} }; trkHave = 0; track = [];
  render();
  recDraw();
  if (!keepBar) pollLive();
}
function pbSync() {
  $('pbPlay').innerHTML = pb.playing ? '<svg viewBox="0 0 24 24"><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z"/></svg>'
    : '<svg viewBox="0 0 24 24"><path d="M7 4.5v15l12.5-7.5z"/></svg>';
  $('pbRate').textContent = pb.rate + '×';
  txt('pbTime', mmss(pb.t) + ' / ' + mmss(pb.dur));
  if (!pb.seeking) $('pbSeek').value = String(pb.dur ? Math.round(pb.t / pb.dur * 1000) : 0);
  $('pbSeek').style.setProperty('--p', (pb.dur ? pb.t / pb.dur * 100 : 0) + '%');
}
// 비행 전체(/api/playback/frames)를 열 때 한 번 받아 두고, 두 격자(0.2 s) 사이를 보간한다.
// 폴마다 서버에 묻던 때는 웹 왕복(0.2~0.3 s)이 격자보다 길어 갱신이 초당 2~4번,
// 불규칙하게 왔다 — 기체가 뚝뚝 끊겼다. 위치·자세·속도만 잇고 나머지는 그 칸 값 그대로.
const PB_LERP = ['lat', 'lon', 'alt', 'alt_msl', 'roll', 'pitch', 'vx', 'vy', 'vz', 'climb', 'groundspeed', 'airspeed'];
const PB_ANGLE = ['yaw', 'hdg'];
function pbFrame(t) {
  const F = pb.fl, n = F.rows.length, x = Math.max(0, Math.min(n - 1, t * F.hz)), i = Math.floor(x), u = x - i;
  const a = F.rows[i], b = F.rows[Math.min(n - 1, i + 1)], d = {};
  F.keys.forEach((k, c) => { if (a[c] != null) d[k] = a[c]; });
  if (u > 0) {
    for (const k of PB_LERP) { const c = F.ix[k]; if (c != null && a[c] != null && b[c] != null) d[k] = a[c] + (b[c] - a[c]) * u; }
    for (const k of PB_ANGLE) { const c = F.ix[k]; if (c != null && a[c] != null && b[c] != null) d[k] = (a[c] + unwrap(b[c] - a[c]) * u + 360) % 360; }
  }
  return d;
}
// 재생 시각을 흘리고 기체 값을 채운다 — 화면 프레임마다(frame) 그리고 틱마다 불린다.
function pbAdvance() {
  const now = performance.now(), dt = (now - pb.last) / 1000;
  pb.last = now;
  if (pb.playing && !pb.seeking) {
    pb.t += dt * pb.rate;
    if (pb.t >= pb.dur) { pb.t = pb.dur; pb.playing = false; }
  }
  if (pb.on && pb.fl) { S.d = pbFrame(pb.t); S.pos = pb.t; }
}
function pbTick() {
  pbAdvance();
  pbSync();
  if (!pb.on || !pb.fl) return;
  const F = pb.fl, t = pb.t;
  S = { live: true, playback: true, pos: t, d: S.d, home: F.home, mission: [], messages: F.messages.filter((m) => m.t <= t).slice(-40) };
  track = F.track.filter((p) => p.length > 3 && p[3] <= t);
  render();
  if (CAM.on) vpSync();
}
$('pbPlay').onclick = () => { if (!pb.on) return; if (!pb.playing && pb.t >= pb.dur) pb.t = 0; pb.playing = !pb.playing; pb.last = performance.now(); pbSync(); };
$('pbRate').onclick = () => { pb.rate = RATES[(RATES.indexOf(pb.rate) + 1) % RATES.length]; pbSync(); };
$('pbX').onclick = () => pbStop();
$('pbSeek').addEventListener('input', (e) => { pb.seeking = true; pb.t = pb.dur * e.target.value / 1000; pbSync(); });
$('pbSeek').addEventListener('change', () => { pb.seeking = false; pb.last = performance.now(); });

// ── HUD ──────────────────────────────────────────────────────────────
// 자세계는 좌측 패널 남은 높이를 다 채운다 — 상자 비율에 맞춰 보는 창을 늘린다(짧은 변 116).
new ResizeObserver(([e]) => {
  const { width: w, height: h } = e.contentRect;
  if (!w || !h) return;
  const vw = w >= h ? 116 * w / h : 116, vh = w >= h ? 116 : 116 * h / w;
  $('att').setAttribute('viewBox', `${-vw / 2} ${-vh / 2} ${vw} ${vh}`);
  for (const id of ['attClipR', 'attEdge']) {
    const r = $(id); r.setAttribute('x', -vw / 2 + 2); r.setAttribute('y', -vh / 2 + 2);
    r.setAttribute('width', vw - 4); r.setAttribute('height', vh - 4);
  }
  const L = Math.min(60, vw / 2 - 12);   // 기준 막대가 틀 밖으로 안 나가게
  $('attRef').setAttribute('d', `M${-L} 0 H-11 L-6 6 L0 0 L6 6 L11 0 H${L}`);
}).observe(document.querySelector('.hud'));
function renderHud(d) {
  const r = d.roll || 0, p = Math.max(-40, Math.min(40, d.pitch || 0));
  // 지평선 — 1° 가 1.6px. 기체가 오른쪽으로 기울면 지평선은 반대로 돈다
  $('hudHz').style.transform = `rotate(${(-r).toFixed(1)}deg) translateY(${(p * 1.6).toFixed(1)}px)`;
  $('hudRoll').style.transform = `rotate(${(-r).toFixed(1)}deg)`;
}

// ── 계기판 — /live 와 같은 값·같은 판정 (live.js 의 sc·MOT 기준) ──
function renderStrip(d) {
  const sc = (id, c) => { $(id).className = 'sc' + (c ? ' ' + c : ''); };
  const u = (v, n, unit) => v == null || !Number.isFinite(v) ? '—' : `${v.toFixed(n)}<small>${unit}</small>`;
  html('st-cur', u(d.cur, 1, 'A'));
  sc('sc-cur', d.cur > 60 ? 'bad' : d.cur > 45 ? 'warn' : '');
  const mt = d.motors || {}, vs = ['LF', 'RF', 'LB', 'RB'].map((k) => mt[k]).filter((v) => v != null);
  const avg = vs.length ? vs.reduce((a, b) => a + b, 0) / vs.length : null;
  html('st-mavg', u(avg, 0, '%'));
  sc('sc-mavg', avg == null ? '' : avg > 90 ? 'bad' : avg > 85 ? 'warn' : '');
  html('st-alt', u(d.alt, 1, 'm'));
  renderRc(rcFresh(d) ? d.rc_chan : null);
  if (d.prearm_ok === true || d.armed) prearmOkAt = Date.now() / 1000;
  const af = !pb.on && !d.armed && d.prearm_ok === false ? armFail() : null;   // 시동 불가면 그 이유가 우선 — FC 원문 그대로
  const w = af ? { text: af } : fcWarn(), we = $('fcWarn');
  we.hidden = !w;
  if (w) we.textContent = w.text.replace(/^\s*\[[^\]]*\]\s*/, '');   // [모듈] 머리는 뗀다
}
// 조종기 입력 — FC 의 RC_MAP_* 배정 (params 스냅샷): CH1 롤 · CH2 피치 · CH3 스로틀 · CH4 요.
// PWM 1000~2000 을 −1~1 로. 값이 없으면(조종기 꺼짐) 흐리게 가운데.
// 실시간은 RC_CHANNELS 수신 시각(rc_t)이 2초 안일 때만 믿는다. 시계가 어긋나도 값이 바뀌고 있으면 산 것으로 본다
const rcSeen = { t: null, at: 0 };
function rcFresh(d) {
  if (pb.on) return true;
  if (d.rc_t == null) return false;
  const now = Date.now();
  if (d.rc_t !== rcSeen.t) { if (rcSeen.t != null) rcSeen.at = now; rcSeen.t = d.rc_t; }
  return now / 1000 - d.rc_t <= 2 || now - rcSeen.at <= 2000;
}
function renderRc(ch) {
  const has = Array.isArray(ch) && ch.length >= 4 && ch[2] > 0;
  $('rc').classList.toggle('off', !has);
  const n = (i) => has && ch[i] > 0 ? Math.max(-1, Math.min(1, (ch[i] - 1500) / 500)) : 0;
  const dot = (id, x, y) => { const c = $(id); c.setAttribute('cx', (x * 41).toFixed(1)); c.setAttribute('cy', (-y * 41).toFixed(1)); };
  dot('rcL', n(3), n(2)); dot('rcR', n(0), n(1));
}
// FC 경고 — 최근 15초 안의 WARNING 이상 한 줄. 없으면 칸도 없다.
const SEV_N = { EMERG: 0, ALERT: 1, CRIT: 2, ERROR: 3, WARN: 4, WARNING: 4 };
function fcWarn() {
  const ms = S.messages || [], now = pb.on ? S.pos : Date.now() / 1000;
  for (let i = ms.length - 1; i >= 0; i--) {
    const m = ms[i];
    if (now - m.t > 15) break;
    const lv = typeof m.sev === 'number' ? m.sev : m.sev != null ? SEV_N[m.sev] ?? 6 : /^ERR/.test(m.text || '') ? 3 : 6;
    if (lv <= 4 && m.text) return m;
  }
  return null;
}

// 시동 불가 이유 — FC 가 마지막으로 보낸 Preflight Fail 묶음(2초 안) 원문 그대로.
//   FC 는 시동 시도·연결 때만 보낸다. 시동 가능하던 때보다 오래된 원문은 지난 일이라 버린다
//   (그때를 못 봤으면 1분 안 것만). 원문이 없으면 띄우지 않는다
let prearmOkAt = null;
function armFail() {
  const ms = S.messages || [], out = [], now = Date.now() / 1000, since = prearmOkAt ?? now - 60;
  let t0 = null;
  for (let i = ms.length - 1; i >= 0; i--) {
    const m = ms[i], tx = (m.text || '').replace(/^\s*\[[^\]]*\]\s*/, '');
    if (m.t < since) break;
    if (!/^(Preflight Fail|Arming denied)/i.test(tx)) continue;
    if (t0 == null) t0 = m.t; else if (t0 - m.t > 2) break;
    if (!out.includes(tx)) out.unshift(tx);
  }
  return out.length ? out.join(' · ') : null;
}
// PX4 모드 이름 → QGC 에서 부르는 이름(대문자). 없는 것은 AUTO. 만 뗀다.
const MODE_NAME = {
  STABILIZED: 'STABILIZED', ALTCTL: 'ALTITUDE', POSCTL: 'POSITION', 'AUTO.MISSION': 'MISSION',
  'AUTO.LOITER': 'HOLD', 'AUTO.RTL': 'RTL', TERMINATION: 'KILL',
  'AUTO.TAKEOFF': 'TAKEOFF', 'AUTO.VTOL_TAKEOFF': 'TAKEOFF', 'AUTO.LAND': 'LAND',
};
// 모드 색 — 자동 비행은 파랑, 복귀·정지 계열은 노랑, KILL 은 빨강
const MODE_TONE = { MISSION: 'blue', RTL: 'warn', HOLD: 'warn' };
// 모드 글자 — 칸에 들어갈 때까지 줄인다 (STABILIZED 같은 긴 이름)
function fitMode() {
  const e = $('mode');
  e.style.fontSize = '';
  for (let f = parseFloat(getComputedStyle(e).fontSize); e.scrollWidth > e.clientWidth && f > 14; f -= 2) e.style.fontSize = f - 2 + 'px';
}
let modeW = 0;   // 모드 칸 폭 — 속도 자릿수가 늘면 좁아진다. 폭이 바뀔 때만 다시 맞춘다
new ResizeObserver(([e]) => { const w = Math.round(e.contentRect.width); if (w !== modeW) { modeW = w; fitMode(); } }).observe(document.querySelector('.spd .arm'));
// ── 상태 반영 ────────────────────────────────────────────────────────
function render() {
  const on = !!S.live, d = D();
  trav.now = travelled(d);
  updatePred();
  renderHud(d);
  renderStrip(d);
  txt('spd', d.groundspeed != null ? (d.groundspeed * (SPD_KMH ? 3.6 : 1)).toFixed(0) : '0');
  $('spd').classList.toggle('off', d.groundspeed == null);
  const killed = d.system_status === 8;   // KILL — FC 가 비행 종료 상태를 알린다 (스위치·페일세이프)
  const md = killed ? 'KILL' : d.mode ? MODE_NAME[d.mode] || d.mode.replace(/^AUTO\./, '') : '—';
  // RTL — FC 가 스스로 건 것(페일세이프)이면 AUTO.RTL 빨강, 조종사가 건 것이면 MAN.RTL 노랑.
  //    재생은 로그의 판단(rtl_auto)을, 실시간은 HEARTBEAT 상태 CRITICAL/EMERGENCY(페일세이프 중)를 본다.
  const rtl = !killed && md === 'RTL', rtlAuto = rtl && (d.rtl_auto != null ? d.rtl_auto : d.system_status === 5 || d.system_status === 6);
  $('mode').className = killed ? 'bad' : rtl ? (rtlAuto ? 'bad' : 'warn') : MODE_TONE[md] || '';
  const mdShown = rtl ? (rtlAuto ? 'AUTO.RTL' : 'MAN.RTL') : md;
  if ($('mode').textContent !== mdShown) { txt('mode', mdShown); fitMode(); }
  const arm = $('arm');
  txt('arm', !on ? (S.err ? '서버 오류' : '연결 없음') : d.armed ? (d.landed === 2 ? '비행 중' : '시동') : '대기');
  arm.className = !on && S.err ? 'bad' : on && d.armed ? (d.landed === 2 ? 'air' : 'on') : '';
  const vt = d.vtol || '';
  $('gMC').className = vt === 'MC' ? 'on' : '';
  $('gTR').className = /TRANSITION/.test(vt) ? 'on' : '';
  $('gFW').className = vt === 'FW' ? 'on' : '';
  html('bat', d.batt_pct != null ? d.batt_pct + '<small>%</small>' : '—');
  $('batBox').className = 'bat ' + lvl(d.batt_pct, 35, 20);
  $('batFill').setAttribute('width', d.batt_pct != null ? (21 * Math.max(0, Math.min(100, d.batt_pct)) / 100).toFixed(1) : 0);

  txt('sat', d.sats == null ? '—' : String(d.sats));
  txt('errV', d.eph != null ? `${d.eph.toFixed(1)} m` : '—');
  $('stSat').className = 'st ' + (d.fix != null && d.fix < 3 ? 'bad' : lvl(d.sats, 8, 5));
  if (!APP) {   // 연결 경로 표시만 — /api/live/state 의 link ('USB'/'LTE'/'ELRS'/'LOG'). 앱은 appRender 가 링크를 고른다
    const lk = S.live && (S.link === 'USB' || S.link === 'LTE' || S.link === 'ELRS') ? S.link : null;
    $('linkSt').classList.toggle('off', !lk);
    $('linkUse').setAttribute('href', lk === 'USB' ? '#i-usb' : '#i-wifi');
  }


  renderTiles();
  if (mode === 'map' || tab === 'mis') renderMap();
  if (globe && viewMode === 'geo3d') globeFeed();   // [globe]
  misSync();
  if (APP) appRender();
  camOsd();
}


let pollTimer = 0, liveArmed = false, renderErr = false, realArmed = false;   // realArmed — 실기 시동, 링크가 끊겨도 마지막 값을 쥔다   // liveArmed — 재생 중에도 실기의 시동 여부
async function pollLive(now) {
  clearTimeout(pollTimer);
  if (pb.on || SIM.on) return;  // 재생·연습 중 — 화면은 로그·가상 기체가 채운다
  if (idle()) { pollTimer = setTimeout(pollLive, 1000); return; }   // 가려진 원격 창은 rim3 에 묻지 않는다
  try {
    // 지도일 때만 항적을 받는다 — 증분(since)으로, 서버가 앞을 버렸으면 새로 받는다
    const q = (mode === 'map' || viewMode === 'geo3d') ? `since=${trkHave}` : 'track=0';   // [globe]
    const r = await fetch('/api/live/state?' + q, { cache: 'no-store' });
    if (r.ok) {
      S = await r.json();
      if ((mode === 'map' || viewMode === 'geo3d') && Array.isArray(S.track)) {   // [globe]
        if (S.track_from === trkHave) track.push(...S.track); else { track = S.track.slice(); gTrkReset = true; }   // [globe]
        trkHave = S.track_n || track.length;
        if (trkCut > trkHave) trkCut = 0;   // 트래커가 다시 떴다
        const cut = trkCut - (trkHave - track.length);   // Del 로 지운 앞부분 — 다시 받아도 버린다
        if (cut > 0) track.splice(0, cut);
        // 서버와 같은 상한(12000) — 넘으면 앞을 1000 점 덜어 낸다. 조금씩 자르면 지도·3D 항적을 매번 전부 다시 그린다
        if (track.length > TRK_MAX) track.splice(0, track.length - TRK_MAX + 1000);
      }
    } else { r.body?.cancel(); S = { live: false, d: {}, err: true }; }   // 5xx·Cloudflare 오류 — 멈춘 값을 살아 있는 것처럼 두지 않는다
  } catch { S = { live: false, d: {}, err: true }; }
  liveArmed = !!(S.live && S.d && S.d.armed);
  if (S.live) realArmed = liveArmed;
  try { render(); } catch (e) { if (!renderErr) { renderErr = true; console.error(e); } }   // 한 번 터져도 폴은 계속
  // 연결 중에는 응답이 오는 대로 바로 다시 묻는다 — rim3 앱 0.1초(10 Hz), 웹 0.2초, 원격 앱 0.5초
  pollTimer = setTimeout(pollLive, S.live ? (REMOTE ? 500 : APP ? 100 : 200) : 4000);
}
// ── 조종사 시점 — 연습 탭의 눈 버튼. 공간 뷰에서 카메라를 홈(이륙 자리) 지면 위 사람 눈높이에 세우고 기체를 따라 본다.
// 기체는 평소 화면에서 보기 좋게 크게(1 m = 무대 1) 그리지만 땅은 1 m = 무대 G 다 — 이 시점에서는 기체도 땅 축척으로 줄인다
function pilotSet(on) {
  if (on === PILOT.on) return;
  PILOT.on = on;
  $('pilotBtn').classList.toggle('on', on);
  if (on) { PILOT.back = viewMode; if (viewMode !== 'geo3d') pickView('geo3d'); }
  else if (PILOT.back !== 'geo3d' && viewMode === 'geo3d') pickView(PILOT.back);
}
function pilotCam() {
  const act = PILOT.on && viewMode === 'geo3d' && homeG.visible;
  const k = act ? G : 1, fov = act ? PILOT_FOV : 26;
  if (attitude.scale.x !== k) { attitude.scale.setScalar(k); attitude.position.y = act ? FLOOR * (1 - G) : 0; }   // 바퀴가 땅에 닿게 — 줄인 만큼 내린다
  if (camera.fov !== fov) { camera.fov = fov; camera.updateProjectionMatrix(); }
  const main = document.querySelector('.main');
  if (main.classList.contains('pilotmode') !== act) main.classList.toggle('pilotmode', act);   // 모터·크루즈 표지와 홈 거리표는 이 시점에선 뺀다
  if (!act) return;
  camera.clearViewOffset();
  homeG.localToWorld(pEye.set(0, FLOOR + PILOT_EYE * G, -PILOT_BACK * G));   // world +z 북 — 남쪽은 -z
  attitude.getWorldPosition(pAt);
  camera.position.copy(pEye); camera.up.set(0, 1, 0); camera.lookAt(pAt);
}
$('pilotBtn').addEventListener('click', () => pilotSet(!PILOT.on));

// ── 연습 — 조종기(USB 조이스틱) 입력으로 가상 기체를 50 Hz 로 돌린다. FC 에는 아무것도 보내지 않는다.
// 조종 입력은 USB 조이스틱(조종기를 이 PC 에 유선으로)만 쓴다 — FC·링크와 무관. 없으면 조종기 끊김(가상 RTL).
const SIM = { on: false, sim: null, timer: 0, last: 0, n: 0, pad: null, gen: 0, mod: null, home0: null, mis: null };   // mis 미션 재생 { rate, armed }
// 앱 백엔드가 /dev/input/js* 를 읽는다 (shadex/backend/pad.py) — 켜자마자 스위치 위치까지 안다. 0.5초 넘게 못 받으면 끊김
// 연습 중에도 실기 시동만은 본다(트래커 읽기, 1초) — 시동이 걸리면 연습을 끝내고 실기 화면으로 돌아간다
async function simRealLoop(g) {
  while (SIM.on && g === SIM.gen) {
    try {
      const r = await fetch('/api/live/state?track=0', { cache: 'no-store' });
      if (r.ok) { const j = await r.json(); if (j.live) realArmed = !!(j.d && j.d.armed); if (SIM.on && g === SIM.gen && realArmed) { simExit(); return; } }
      else r.body?.cancel();
    } catch { /* 다음 주기 */ }
    await new Promise((ok) => setTimeout(ok, 1000));
  }
}
function simExit() {
  simStop(); tab = 'fly';
  for (const x of $('tabs').children) x.classList.toggle('on', x.dataset.t === tab);
  setView(); renderTiles(); renderInfo(); paneSync();
}
async function simPadLoop(g) {
  while (SIM.on && g === SIM.gen) {
    try { const r = await misApi('/api/pad'); SIM.pad = r.status === 200 && Array.isArray(r.j.ch) ? { ch: r.j.ch, t: performance.now() } : null; }
    catch { SIM.pad = null; }
    await new Promise((ok) => setTimeout(ok, 10));
  }
}
const simInput = () => SIM.pad && performance.now() - SIM.pad.t < 500 ? SIM.pad.ch : null;
if (APP) document.querySelector('#tabs [data-t=sim]').hidden = false;
// sim.js 는 연습 탭을 열 때만 불러온다 — 그 파일이 깨져도 비행 화면은 멀쩡하다
async function simStart() {
  let mod;
  try { mod = await import('/sim.js'); } catch (e) { console.error(e); simExit(); return; }
  if (!SIM.on || realArmed) { if (SIM.on) simExit(); return; }   // 불러오는 사이 다른 탭을 눌렀거나 실기가 시동됐다
  misApi('/api/sim/params').then((r) => { if (SIM.on && r.status === 200) mod.applyParams(r.j.params); }).catch(() => {});   // FC 파라미터 스냅샷 — 못 받으면 sim.js 기본값
  if (pb.on) pbStop();
  clearTimeout(pollTimer);
  SIM.mod = mod; SIM.home0 = SIM.home0 || { ...mod.SIM_HOME };
  SIM.sim = mod.createSim(); SIM.last = performance.now(); SIM.n = 0; SIM.pad = null;
  $('pilotBtn').hidden = false; $('simMisBtn').hidden = false;
  simPadLoop(++SIM.gen); simRealLoop(SIM.gen);
  track = []; trkHave = 0; gTrkReset = true;
  SIM.timer = setInterval(() => {
    const now = performance.now(), dt = Math.min(0.1, (now - SIM.last) / 1000); SIM.last = now;
    const items = (MIS.items || []).map((it) => ({ ...it, alt: it.alt ?? MIS.defAlt })), h = SIM.sim.home;
    if (SIM.mis) {   // 미션 재생 — 배속만큼 0.02 s 씩 나눠 돌리고, 착륙해 시동이 꺼지면 멈춘다
      for (let left = dt * SIM.mis.rate; left > 1e-6 && !(SIM.mis.armed && !SIM.sim.s.armed); left -= 0.02) {
        SIM.sim.step(Math.min(0.02, left), SIM.mod.missionCh(true), items);
        if (SIM.sim.s.armed) SIM.mis.armed = true;
      }
    } else SIM.sim.step(dt, simInput(), items);
    S = { live: true, sim: true, home: [h.lat, h.lon], mission: [], messages: SIM.sim.s.msgs, d: SIM.sim.state() };
    track = SIM.sim.s.track;
    liveArmed = false;
    if (++SIM.n % 5 === 0) { try { render(); } catch (e) { if (!renderErr) { renderErr = true; console.error(e); } } }
  }, 20);
}
// 미션 재생 (연습 탭 M) — 미션 탭의 미션을 그 이륙 지점에서 조종기 없이 날린다. 다시 누르면 평소 연습으로
function simMisSet(on) {
  if (!SIM.on || !SIM.mod) return;
  const items = (MIS.items || []).filter(misPos), t = items.find((it) => it.cmd === 22 || it.cmd === 84) || items[0];
  if (on && (!t || !SIM.mod.missionCh(true))) return;
  Object.assign(SIM.mod.SIM_HOME, on ? { lat: t.lat, lon: t.lon, amsl: demAt(t.lat, t.lon) ?? 0 } : SIM.home0);
  SIM.sim = SIM.mod.createSim(); SIM.last = performance.now();
  SIM.mis = on ? { rate: SIM.mis?.rate || 1, armed: false } : null;
  if (on) for (let i = 0; i < 50; i++) SIM.sim.step(0.02, SIM.mod.missionCh(false), []);   // 시동 스위치가 내려간 상태에서 시작해야 올림을 시동으로 본다
  track = []; trkHave = 0; gTrkReset = true;
  $('simMisBtn').classList.toggle('on', on);
  $('simMisRate').hidden = !on; $('simMisRate').textContent = (SIM.mis?.rate || 1) + '×';
}
$('simMisBtn').addEventListener('click', () => simMisSet(!SIM.mis));
$('simMisRate').addEventListener('click', () => { if (!SIM.mis) return; SIM.mis.rate = RATES[(RATES.indexOf(SIM.mis.rate) + 1) % RATES.length]; $('simMisRate').textContent = SIM.mis.rate + '×'; });
function simStop() {
  if (SIM.mis) simMisSet(false);
  clearInterval(SIM.timer); SIM.on = false; SIM.sim = null; SIM.gen++;
  pilotSet(false); $('pilotBtn').hidden = true; $('simMisBtn').hidden = true;
  S = { live: false, d: {} }; track = []; trkHave = 0; gTrkReset = true;
  render(); pollLive(true);
}
async function loadRec() {
  try {
    const r = await fetch('/api/logs', { cache: 'no-store' });
    const j = await r.json();
    const rows = (Array.isArray(j) ? j : j.logs || []).filter((x) => !x.error && !x.corrupt && x.badge && x.badge !== 'ground');
    rows.sort((a, b) => (b.utc || '').localeCompare(a.utc || ''));
    const max = (k) => rows.reduce((m, x) => x[k] != null && x[k] > m ? x[k] : m, 0);
    R = { n: rows.length, min: rows.reduce((s, x) => s + (x.duration || 0), 0) / 60,
      alt: max('alt_max'), spd: max('speed_max'), cur: max('cur_max'), last: rows[0] };
    if (tab === 'rec') renderTiles();
  } catch {}
}
renderInfo(); render(); pollLive(); loadRec(); setInterval(loadRec, 60000);
// 주소로 바로 열기 — /cockpit#pf 점검, #map 지도
// 웹에서는 점검 탭이 없다 (2026-10-16 제거) — 점검은 rim3 의 SHADEX 앱(마스터)에서만.
if (location.hash === '#pf') document.querySelector('[data-t=pf]')?.click();
if (location.hash === '#map') pickView('geo3d');
addEventListener('keydown', (e) => {
  // 앱·웹: Del 키로 이 창의 항적(꼬리)만 지운다 — 트래커는 그대로, 지운 데까지는 다시 받아도 버린다. 입력 칸에서는 무시
  if (e.key === 'Delete' && !pb.on && !e.target.closest('input, select, textarea')) {
    trkCut = S.track_n || trkHave;
    track = []; gTrkReset = true; trkFit = '';
    render();
    return;
  }
  if (e.key === 'Escape') { if (!$('modal').hidden) $('modal').hidden = true; }
  else if (intro && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); launch(); }   // 좁은 창에서 스페이스가 페이지를 내리지 않게
});

// ── 미션 탭 — 좌측 패널에 항목, 지도에 경로. 웹은 FC 미션(S.mission)을 보기만,
//    rim3 앱은 편집·업로드한다(MIS). 그리기·탭 전환은 한 벌이다.
const MIS_EDIT = APP;   // 웹은 보기만, 앱(rim3)은 편집·업로드
const MIS = { sel: -1, items: [], name: null, link: '', errors: [], warnings: [], busy: false, layer: null, markers: [], names: [], init: false, fitted: false,
  undo: [], defAlt: null, fcp: null };   // undo 바꾸기 전 항목(JSON) · defAlt 새 지점 고도 · fcp FC 세팅 값
const MIS_CMD = { 22: '이륙', 16: '경유', 19: '선회·호버', 21: '착륙', 84: 'VTOL 이륙', 85: 'VTOL 착륙', 178: '속도' };
// 선회·호버(LOITER_TIME) — p1 초, p3 반경 m. 쿼드는 그 자리 정지, 고정익은 반경으로 원을 돈다 (비면 NAV_LOITER_RAD=80).
//   PX4 1.17 은 LOITER_TURNS(18) 를 지원하지 않는다 (mavlink_mission.cpp → MAV_MISSION_UNSUPPORTED). 반경 하한은 서버 검사가 막는다
const MIS_TURN_R = 80;
const MIS_SPD = 178;   // DO_CHANGE_SPEED — 위치 없음(frame 2), p2 = m/s
const misOnMap = () => tab === 'mis';
// 화면에 그릴 항목 — 앱은 편집 중인 것, 웹은 FC 미션 ([[lat, lon, seq, cmd]])
const misView = () => MIS_EDIT ? MIS.items
  : (Array.isArray(S.mission) ? S.mission : []).map((m) => ({ lat: m[0], lon: m[1], seq: m[2], cmd: m[3], alt: m[4], frame: m[5] }));
const misPos = (it) => it.lat != null && it.lon != null && (it.lat !== 0 || it.lon !== 0);

// ── 미션 지형 — Copernicus GLO-30 (30 m 격자, terrain/dem.*, tools/terrain/make_dem.py 로 만든다).
//    미션 고도는 홈 기준 상대고도라 지면 위 = 홈 지면 + 고도 − 그 점의 지면. 홈은 이륙 항목(없으면 첫 지점)이다.
//    지형은 나무·건물 윗면을 일부만 담는다 — 전선·철탑은 없다. 그래서 기준을 넉넉히 둔다.
const MIS_CLEAR = 10;   // 지면 위 이보다 낮으면 빨갛게, 업로드 전 경고
const DEM = { st: 0, m: null, h: null };   // st 0 안 받음 · 1 받는 중 · 2 있음 · 3 없음
function demLoad() {
  if (DEM.st) return;
  DEM.st = 1;
  Promise.all([fetch('/terrain/dem.json?v=2').then((r) => r.json()), fetch('/terrain/dem.bin?v=2').then((r) => r.arrayBuffer())])
    .then(([m, b]) => { DEM.m = m; DEM.h = new Int16Array(b); DEM.st = 2; misTable(); misDraw(); })
    .catch(() => { DEM.st = 3; });
}
// 해발 지면 높이(m) — 격자 밖이면 null. 네 화소를 선형 보간한다
function demAt(lat, lon) {
  const m = DEM.m;
  if (!m) return null;
  const y = (m.lat0 - lat) / m.step, x = (lon - m.lon0) / m.step;
  if (!(y >= 0 && x >= 0 && y <= m.rows - 1 && x <= m.cols - 1)) return null;
  const r = Math.min(Math.floor(y), m.rows - 2), c = Math.min(Math.floor(x), m.cols - 2), fy = y - r, fx = x - c;
  const h = DEM.h, n = m.cols, i = r * n + c;
  return ((h[i] * (1 - fx) + h[i + 1] * fx) * (1 - fy) + (h[i + n] * (1 - fx) + h[i + n + 1] * fx) * fy) * m.scale;
}
// 항목이 겨누는 해발 고도 — 프레임 0 은 해발, 10 은 지면 위, 나머지(3·6)는 홈 기준
function misAmsl(it, home) {
  if (it.alt == null) return null;
  if (it.frame === 0) return it.alt;
  if (it.frame === 10) { const g = demAt(it.lat, it.lon); return g == null ? null : g + it.alt; }
  return home == null ? null : home + it.alt;
}
const misHome = (items) => { const t = items.find((it) => (it.cmd === 22 || it.cmd === 84) && misPos(it)) || items.find(misPos); return t ? demAt(t.lat, t.lon) : null; };
// 지점별 지면 위 높이 — 착륙은 땅에 닿는 것이 목적이라 뺀다
function misClear(items) {
  const home = misHome(items);
  return items.map((it) => {
    if (!misPos(it) || it.cmd === 21 || it.cmd === 85) return null;
    const a = misAmsl(it, home), g = demAt(it.lat, it.lon);
    return a == null || g == null ? null : a - g;
  });
}
// 경로 단면 — [{d, g, a, i}] (거리 m, 지면, 비행 해발, 지점 번호). 다리마다 약 10 m 간격으로 지면을 본다.
//   이륙은 그 자리에서 수직으로 오르고, 착륙은 앞 고도 그대로 날아가 그 자리에서 내린다
function misProfile(items) {
  const home = misHome(items), out = [];
  let prev = null, d = 0, alt = home;
  items.forEach((it, i) => {
    if (!misPos(it)) return;
    const land = it.cmd === 21 || it.cmd === 85, a = land ? alt : (misAmsl(it, home) ?? alt);
    if (prev) {
      const ky = 111320, kx = ky * Math.cos(prev.lat * Math.PI / 180);
      const len = Math.hypot((it.lat - prev.lat) * ky, (it.lon - prev.lon) * kx), n = Math.min(200, Math.max(1, Math.ceil(len / 10)));
      for (let k = 1; k <= n; k++) {
        const f = k / n, g = demAt(prev.lat + (it.lat - prev.lat) * f, prev.lon + (it.lon - prev.lon) * f);
        out.push({ d: d + len * f, g, a: alt == null || a == null ? null : alt + (a - alt) * f, i: k === n ? i : -1 });
      }
      d += len;
    } else out.push({ d: 0, g: demAt(it.lat, it.lon), a: it.cmd === 22 || it.cmd === 84 ? demAt(it.lat, it.lon) : a, i: it.cmd === 22 || it.cmd === 84 ? -1 : i });
    if (!prev && (it.cmd === 22 || it.cmd === 84)) out.push({ d: 0, g: out[0].g, a, i });
    if (land) out.push({ d, g: out[out.length - 1].g, a: out[out.length - 1].g, i: -1 });
    prev = it; alt = land ? out[out.length - 1].g : a;
  });
  return out;
}
// 다리 중간에서 지면 기준보다 낮아지는 곳 — 「N→M 구간」 (지점 자체는 misClear 가 본다)
function misLegLow(items) {
  const p = misProfile(items), low = [];
  let from = p.length ? 1 : 0, min = Infinity;
  for (let k = 1; k < p.length; k++) {
    const q = p[k];
    if (q.d > p[k - 1].d && q.i < 0 && q.a != null && q.g != null) min = Math.min(min, q.a - q.g);
    if (q.i >= 0) {
      if (min < MIS_CLEAR) low.push([from, q.i + 1, Math.round(min)]);
      from = q.i + 1; min = Infinity;
    }
  }
  return low;
}
function misTerrainWarn(items) {
  if (DEM.st !== 2) return [];
  const pts = [], legs = [];
  let min = Infinity;
  misClear(items).forEach((c, i) => { if (c != null && c < MIS_CLEAR) { pts.push(i + 1); min = Math.min(min, c); } });
  for (const [a, b, m] of misLegLow(items)) { legs.push(`${a}→${b}`); min = Math.min(min, m); }
  if (!pts.length && !legs.length) return [];
  return [[`지면 위 최저 ${Math.round(min)} m`, pts.length ? `${pts.join('·')}번` : '', legs.length ? `${legs.join('·')} 구간` : ''].filter(Boolean).join(' · ')];
}
// 좌측 패널 단면 그림 — 지형(회색)·비행선(파랑, 기준 아래는 빨강)
function misProfDraw(items) {
  const box = $('misProf');
  const p = DEM.st === 2 ? misProfile(items) : [];
  const ok = p.filter((q) => q.g != null && q.a != null);
  if (ok.length < 2 || ok[ok.length - 1].d <= 0) { box.innerHTML = ''; return; }
  const W = 300, H = 110, T = 6, B = 16, D = ok[ok.length - 1].d;
  let lo = Math.min(...ok.map((q) => q.g)), hi = Math.max(...ok.map((q) => Math.max(q.a, q.g)));
  if (hi - lo < 20) hi = lo + 20;
  const X = (d) => (d / D * W).toFixed(1), Y = (v) => (T + (hi - v) / (hi - lo) * (H - T - B)).toFixed(1);
  const ground = `M0 ${H - B} ` + ok.map((q) => `L${X(q.d)} ${Y(q.g)}`).join(' ') + ` L${W} ${H - B} Z`;
  let segs = '';
  for (let k = 1; k < ok.length; k++) {
    const a = ok[k - 1], b = ok[k], low = b.d > a.d && Math.min(a.a - a.g, b.a - b.g) < MIS_CLEAR;
    segs += `<line x1="${X(a.d)}" y1="${Y(a.a)}" x2="${X(b.d)}" y2="${Y(b.a)}" class="${low ? 'bad' : ''}"/>`;
  }
  const dots = ok.filter((q) => q.i >= 0).map((q) => `<line class="pt" x1="${X(q.d)}" y1="${Y(q.a)}" x2="${X(q.d)}" y2="${Y(q.a)}"/>`).join('');
  const km = D >= 1000 ? `${(D / 1000).toFixed(1)} km` : `${Math.round(D)} m`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><path d="${ground}"/>${segs}${dots}</svg>` +
    `<div class="ax"><span>${Math.round(hi)} m</span><span>${km}</span></div>`;
}
const misRenum = () => MIS.items.forEach((it, i) => { it.seq = i; });

// 기록·미션 탭은 좌측 패널을 자기 목록으로 바꾼다. 미션 탭은 무대에 지도를 깐다(기체/공간/지도 선택은 그대로).
async function paneSync() {
  const mis = tab === 'mis', recT = tab === 'rec';
  document.body.classList.toggle('mispane', mis); $('misPane').hidden = !mis;
  $('recPane').hidden = !recT;
  document.querySelector('.main').classList.toggle('mismode', mis);
  resize();
  if (lmap) setTimeout(() => lmap.invalidateSize(), 0);   // 좌측 패널 폭이 바뀌었다
  if (recT) { recLoad(); if (APP) { upPaint(); upPoll(); } }
  // 앱에서 처음 미션 탭을 열 때 편집 목록이 비어 있으면 FC 미션을 한 번 읽어 채운다 (빈 표 대신)
  if (mis && MIS_EDIT && !REMOTE && !MIS.items.length && !MIS.autoRead && S.live && !pb.on && !SIM.on) { MIS.autoRead = true; misRead(); }
  if (!mis) { if (lmap && MIS.layer) lmap.removeLayer(MIS.layer); return; }   // lmap 먼저 — 첫 화면(#pf)에서는 MIS 가 아직 없다
  await ensureMap();
  if (tab !== 'mis') return;
  misLayerInit(); demLoad();
  MIS.layer.addTo(lmap);
  lmap.invalidateSize();
  if (!MIS.init) {
    MIS.init = true;
    if (misView().some(misPos)) { MIS.fitted = true; misFit(); } else lmap.setView(SAT_FIELD, 16);
  }
  misSig = ''; misSync();
}

let misSig = '';
function misSync() {
  if (tab !== 'mis') return;
  const d = D(), sig = JSON.stringify([MIS_EDIT ? null : S.mission, d.wp_seq, d.wp_total, d.mis_state]);
  if (sig === misSig) return;
  misSig = sig;
  if (!MIS_EDIT && !MIS.fitted && lmap && misView().some(misPos)) { MIS.fitted = true; misFit(); }
  misTable(); misDraw();
}

function misLayerInit() {
  if (MIS.layer) return;
  MIS.layer = window.L.layerGroup();
  if (!MIS_EDIT) return;   // 웹은 보기만 — 지도에서 점을 더하지 않는다
  let lpT = 0, lpAt = 0, lpXY = null;
  const add = (ll) => {
    if (Date.now() - lpAt < 1000) return;   // 꾹 누름과 우클릭(contextmenu)이 한 동작에 겹쳐 들어오면 한 번으로
    lpAt = Date.now();
    const items = MIS.items, last = items[items.length - 1], sel = items[MIS.sel];
    // 선택한 항목이 있으면 그 뒤(착륙이면 그 앞), 없으면 끝(착륙 앞)
    const ld = (x) => x && (x.cmd === 21 || x.cmd === 85);
    const at = sel ? (ld(sel) ? MIS.sel : MIS.sel + 1) : ld(last) ? items.length - 1 : items.length;
    misInsert(at, ll);
  };
  const box = lmap.getContainer();
  box.addEventListener('pointerdown', (e) => {
    if (!misOnMap() || e.button > 0 || e.target.closest('.leaflet-marker-icon, .leaflet-control')) return;
    lpXY = [e.clientX, e.clientY];
    clearTimeout(lpT);
    lpT = setTimeout(() => {
      const r = box.getBoundingClientRect();
      add(lmap.containerPointToLatLng([lpXY[0] - r.left, lpXY[1] - r.top]));
    }, 600);
  });
  box.addEventListener('pointermove', (e) => { if (lpXY && Math.hypot(e.clientX - lpXY[0], e.clientY - lpXY[1]) > 8) clearTimeout(lpT); });
  for (const t of ['pointerup', 'pointercancel', 'pointerleave']) box.addEventListener(t, () => clearTimeout(lpT));
  lmap.on('contextmenu', (e) => { if (misOnMap()) add(e.latlng); });
  lmap.on('click', () => { if (misOnMap() && MIS.sel >= 0) misSelect(-1); });
}

function misDraw() {
  if (!MIS.layer) return;
  const L = window.L, items = misView(), cur = D().wp_seq;
  MIS.layer.clearLayers(); MIS.markers = [];
  const clr = misClear(items);
  const pts = items.filter(misPos).map((it) => [it.lat, it.lon]);
  if (pts.length > 1) L.polyline(pts, { color: '#3e6ae1', weight: 3, opacity: 0.9, interactive: false }).addTo(MIS.layer);
  if (MIS_EDIT) {   // 구간 가운데 + — 누르면 그 사이에 경유점
    const pos = items.map((it, i) => [it, i]).filter(([it]) => misPos(it));
    for (let k = 1; k < pos.length; k++) {
      const [a] = pos[k - 1], [b, j] = pos[k];
      if (a.lat === b.lat && a.lon === b.lon) continue;
      const ll = [(a.lat + b.lat) / 2, (a.lon + b.lon) / 2];
      L.marker(ll, { icon: L.divIcon({ className: 'mkp', html: '+', iconSize: [18, 18], iconAnchor: [9, 9] }) })
        .on('click', () => setTimeout(() => misInsert(j, { lat: ll[0], lng: ll[1] }), 0)).addTo(MIS.layer);
    }
  }
  // 선회 원 — 고정익 미션(84)일 때 실제로 도는 자리
  if (items.some((x) => x.cmd === 84)) items.forEach((it) => {
    if (it.cmd === 19 && misPos(it)) L.circle([it.lat, it.lon], { radius: Math.abs(it.params && it.params[2] ? it.params[2] : MIS_TURN_R), color: '#3e6ae1', weight: 2, dashArray: '6 6', fill: false, interactive: false }).addTo(MIS.layer);
  });
  items.forEach((it, i) => {
    if (!misPos(it)) return;
    const mk = L.marker([it.lat, it.lon], { draggable: MIS_EDIT, interactive: MIS_EDIT, icon: L.divIcon({ className: 'mk' + (cur === it.seq ? ' cur' : '') + (i === MIS.sel ? ' sel' : ''), html: `<b>${i + 1}</b>${clr[i] == null ? '' : `<i${clr[i] < MIS_CLEAR ? ' class="bad"' : ''}>${Math.round(clr[i])} m</i>`}`, iconSize: [26, 26], iconAnchor: [13, 13] }) });
    if (MIS_EDIT) {
      mk.on('dragstart', misPush);
      mk.on('dragend', () => { const g = mk.getLatLng(); it.lat = +g.lat.toFixed(7); it.lon = +g.lng.toFixed(7); misSelect(i); misCheckSoon(); });
      mk.on('click', () => setTimeout(() => misSelect(i), 0));
    }
    mk.addTo(MIS.layer); MIS.markers.push(mk);
  });
}

function misFit() {
  const pts = misView().filter(misPos);
  if (!lmap || !pts.length) return;
  lmap.fitBounds(window.L.latLngBounds(pts.map((it) => [it.lat, it.lon])), { padding: [60, 60], maxZoom: 18 });
}

function misSelect(i) {
  MIS.sel = i;
  misTable(); misOpt(); misDraw();
}

function misTable() {
  if (MIS.sel >= MIS.items.length) MIS.sel = -1;
  const cur = D().wp_seq, items = misView(), clr = misClear(items);
  const rows = items.map((it, i) =>
    `<div class="r${i === MIS.sel ? ' on' : ''}${cur === it.seq ? ' cur' : ''}"${MIS_EDIT ? ` data-i="${i}"` : ''}><b class="num">${i + 1}</b><span>${esc(it.cmd === MIS_SPD && it.params ? `속도 ${it.params[1]} m/s` : MIS_CMD[it.cmd] || it.cmd)}</span><span class="num">${misPos(it) ? it.alt ?? '' : ''}</span><span class="num${clr[i] != null && clr[i] < MIS_CLEAR ? ' bad' : ''}">${clr[i] == null ? '' : Math.round(clr[i])}</span></div>`).join('');
  html('misTbl', `<div class="r h"><span>번호</span><span>명령</span><span>${MIS_EDIT ? '고도' : ''}</span><span>지면 위</span></div>${rows}`);
  misProfDraw(items);
  if (MIS_EDIT) misUpState();
}

// ── SHADEX 앱 모드 전용 — 미션 편집·공유·하트비트·푸시 대기. 웹(APP=false)에서는 아무것도 만들지 않는다. ──
const LINK = { mode: 'auto', active: null, links: null };
const APP_ST = { share: false, push: 0, n: 0, seen: false, seenK: {}, links: null };   // links: [{kind, q}] 살아 있는 링크와 막대 수
// 🔴 X-SHADEX — 백엔드는 이 헤더 없는 쓰기를 거부한다 (남의 웹페이지가 보내는 요청 차단)
const misApi = async (path, body) => {
  const h = { 'X-SHADEX': '1' };
  const r = await fetch(path, body === undefined ? { cache: 'no-store', headers: h } : { method: 'POST', headers: { ...h, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  let j = null; try { j = await r.json(); } catch { /* 본문 없음 */ }
  return { status: r.status, j: j || {} };
};
// 버튼이 실패하면 잠깐 빨갛게
function btnFail(id) { const b = $(id); if (!b) return; b.classList.add('bad'); clearTimeout(b._t); b._t = setTimeout(() => b.classList.remove('bad'), 4000); }

// 확인 창 — window.confirm 은 렌더러를 멈춘다. 페이지 안 창으로 묻고 Promise 로 답한다
let askZ = null;
function askConfirm(t) {
  return new Promise((z) => { askZ?.(false); askZ = z; $('askM').querySelector('p').textContent = t; $('askM').hidden = false; });
}
function askDone(ok) { $('askM').hidden = true; const z = askZ; askZ = null; z?.(ok); }

// 캠 — /api/cam/live 의 multipart JPEG 를 fetch 로 읽어 프레임마다 blob URL 로 보인다. 끄면 abort 로 끊는다
// 로그 재생 중에는 실시간 대신 그 비행의 기내 녹화(Pi5 → 이 PC 캐시)를 재생 시각에 맞춰 <video> 로 보인다
const CAM = { on: false, osd: true, live: false, ac: null, url: '', last: 0, tick: 0, retry: 0, box: null, cur: null, fts: [] };
const VP = { fl: null, recs: null, recsFail: false, name: '', ready: false, gen: 0, bad: {} };
const REC_FPS = 30;   // 기내 녹화 (pi/cam/shadex_cam.py FPS)
const CAM_OSD_KEY = 'shadexCamOsd';
const CAM_KEY = 'shadexCam2', CAM_MIN = 160, CAM_G = 8;   // 2 — 화면 기준 좌표 (옛 shadexCam 은 무대 기준)
// 정보 오버레이 (2026-11-15 HUD 목업 v3) — 흰색, 영어. 1280×720 좌표의 SVG 가 창 크기에 맞춰 늘고, 글자만 최소 크기를 지킨다
// 위: 모드 · 방위 테이프(◇ 다음 WP) · 링크·배터리 / 가운데: 대기속도·고도 테이프 · 수평선 ±10° · 정면 십자 · 롤 / 아래: 홈 화살표·거리 · WP·거리·ETA
const CAM_OSD = '<div class="osd"><svg class="o-svg" viewBox="0 0 1280 720">' +
  '<defs><linearGradient id="oFade"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".2" stop-color="#fff"/><stop offset=".8" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>' +
  '<mask id="oHdM"><rect x="450" y="0" width="380" height="60" fill="url(#oFade)"/></mask>' +
  '<linearGradient id="oTpF" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".12" stop-color="#fff"/><stop offset=".88" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>' +
  '<mask id="oTpM" maskUnits="userSpaceOnUse" x="0" y="240" width="1280" height="320"><rect x="0" y="240" width="1280" height="320" fill="url(#oTpF)"/></mask></defs>' +
  '<g mask="url(#oHdM)"><g class="o-st"></g></g>' +
  '<text class="o-hv o-tm" x="640" y="36" text-anchor="middle"></text><path d="M640 58 l-6 8 h12z" class="o-f"/>' +
  '<path class="o-wpm o-s" d="M0 58 l6 7 l-6 7 l-6 -7z"/>' +
  '<g class="o-att"><path class="o-s" d="M-170 0 H-40 M40 0 H170 M-40 -52 V-60 H-100 M40 -52 V-60 H100"/><path class="o-s" stroke-dasharray="8 6" d="M-40 52 V60 H-100 M40 52 V60 H100"/></g>' +
  '<path class="o-s" d="M628 400 h24 M640 388 v24"/>' +
  '<g class="o-roll" transform="translate(640 520)"></g><text class="o-rv o-ts" x="640" y="678" text-anchor="middle"></text>' +
  '<g mask="url(#oTpM)"><g class="o-spdt"></g><g class="o-altt"></g></g>' +
  '<path class="o-s" d="M148 260 V540 M1132 260 V540"/>' +
  '<g class="o-sb" transform="translate(152 400)"><path class="o-bx" d="M0 0 l10 -17 h88 v34 h-88z"/><text class="o-spd o-tb" x="54" y="8" text-anchor="middle"></text></g>' +
  '<g class="o-sb" transform="translate(1128 400)"><path class="o-bx" d="M0 0 l-10 -17 h-88 v34 h88z"/><text class="o-alt o-tb" x="-54" y="8" text-anchor="middle"></text></g>' +
  '<text class="o-tl" x="148" y="246" text-anchor="start">SPD</text><text class="o-tl" x="1132" y="246" text-anchor="end">ALT</text>' +
  '<text class="o-ts" x="148" y="564" text-anchor="start"><tspan class="o-tl">GS </tspan><tspan class="o-gs"></tspan></text></svg>' +
  '<span class="o-tl2"><span class="o-md"></span></span>' +
  '<span class="o-tr"><span class="o-lk"><span class="o-l o-lkn"></span><span class="o-bars"><span></span><span></span><span></span><span></span><span></span></span></span>' +
  '<span class="o-bw"><svg viewBox="0 0 30 16"><rect x=".75" y=".75" width="25.5" height="14.5" rx="3.5" fill="none" stroke="currentColor" stroke-width="1.5"/><rect x="27.5" y="5" width="2" height="6" rx="1" fill="currentColor"/><rect class="o-bf" x="3" y="3" width="0" height="10" rx="1.8" fill="currentColor"/></svg><span class="o-bat"></span></span></span>' +
  '<span class="o-bl"><span class="o-ha"><span class="o-hp"><svg viewBox="0 0 64 64" style="transform:translateZ(0px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#0008"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(1px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#9a9a9a"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(2px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#9a9a9a"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(3px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#9a9a9a"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(4px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#9a9a9a"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(5px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#9a9a9a"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(6px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#9a9a9a"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(7px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#9a9a9a"/></svg><svg viewBox="0 0 64 64" style="transform:translateZ(8px)"><path d="M32 2 L58 58 L32 44 L6 58 Z" fill="#fff"/></svg></span></span><span><span class="o-l">HOME</span><span class="o-hd"></span></span></span>' +
  '<span class="o-br"><span><span class="o-l">WP</span><span class="o-wp"></span></span><span class="o-wd"></span><span><span class="o-l">ETA</span><span class="o-eta"></span></span></span></div>';
const CAM_VIEW = '<div id="camView" hidden><img alt=""><video muted playsinline preload="auto"></video>' + CAM_OSD + '<b>멈춤</b><span class="ci"></span><i data-c="nw"></i><i data-c="ne"></i><i data-c="sw"></i><i data-c="se"></i></div>';
const CAM_CSS = `#camSt { cursor: pointer; }
#camSt:not(.on) svg.i { opacity: .35; } #camSt.on { color: var(--acc); }
#camView { position: fixed; left: 0; top: 0; width: 320px; aspect-ratio: 16 / 9; border-radius: 10px; overflow: hidden; box-shadow: 0 2px 10px #0003; background: #000; z-index: 15; touch-action: none; }
#camView[hidden] { display: none; }
#camView img { width: 100%; height: 100%; display: block; object-fit: cover; cursor: move; user-select: none; -webkit-user-drag: none; }
#camView.stall img, #camView.stall video { visibility: hidden; }
#camView video { width: 100%; height: 100%; display: block; object-fit: cover; cursor: move; }
#camView.pb img, #camView:not(.pb) video { display: none; }
#camView .ci { position: absolute; right: 28px; bottom: 6px; font-size: 11px; font-weight: 600; color: #ffffffb3; text-shadow: 0 1px 2px #0008; font-variant-numeric: tabular-nums; pointer-events: none; }
#camView.stall .ci { display: none; }
#camView b { position: absolute; top: 8px; left: 50%; transform: translateX(-50%); display: none; background: var(--bad); color: #fff; font-size: 12px; font-weight: 700; padding: 2px 7px; border-radius: 4px; pointer-events: none; }
#camView.stall b { display: block; }
#camView i { position: absolute; width: 22px; height: 22px; }
#camView i::after { content: ""; position: absolute; width: 8px; height: 8px; border: 0 solid #fffa; }
#camView i[data-c=nw] { left: 0; top: 0; cursor: nwse-resize; } #camView i[data-c=nw]::after { left: 5px; top: 5px; border-left-width: 2px; border-top-width: 2px; }
#camView i[data-c=ne] { right: 0; top: 0; cursor: nesw-resize; } #camView i[data-c=ne]::after { right: 5px; top: 5px; border-right-width: 2px; border-top-width: 2px; }
#camView i[data-c=sw] { left: 0; bottom: 0; cursor: nesw-resize; } #camView i[data-c=sw]::after { left: 5px; bottom: 5px; border-left-width: 2px; border-bottom-width: 2px; }
#camView i[data-c=se] { right: 0; bottom: 0; cursor: nwse-resize; } #camView i[data-c=se]::after { right: 5px; bottom: 5px; border-right-width: 2px; border-bottom-width: 2px; }
#camView .osd { position: absolute; inset: 0; pointer-events: none; color: #fff; font-weight: 600; font-variant-numeric: tabular-nums; text-shadow: 0 0 2px #000c; --k: 0.33; }
#camView.nosd .osd, #camView.stall .osd { display: none; } #camView:not(.nosd) .ci { display: none; }
#camView .o-svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; filter: drop-shadow(0 0 1.5px #000c); }
#camView .o-s { stroke: #fff; stroke-width: 1.5; fill: none; } #camView .o-f { fill: #fff; }
#camView .o-bx { stroke: #fff; stroke-width: 1.5; fill: #0008; }
#camView .o-svg text { fill: #fff; font-weight: 600; }
#camView .o-ts { font-size: max(15px, calc(9px / var(--k))); } #camView .o-tm { font-size: max(20px, calc(11px / var(--k))); }
#camView .o-tb { font-size: 24px; } #camView .o-tl { font-size: max(13px, calc(8px / var(--k))); font-weight: 500; letter-spacing: .06em; }
#camView .osd > span { position: absolute; display: flex; align-items: baseline; gap: calc(22px * var(--k)); font-size: max(11px, calc(20px * var(--k))); line-height: 1; }
#camView .o-l { font-size: max(8px, calc(13px * var(--k))); font-weight: 500; letter-spacing: .06em; margin-right: calc(6px * var(--k)); }
#camView .o-u { font-size: max(8px, calc(13px * var(--k))); font-weight: 600; margin-left: 2px; }
#camView .o-tl2 { left: calc(28px * var(--k)); top: calc(18px * var(--k)); }
#camView .o-bw { display: inline-flex; align-items: center; gap: max(4px, calc(6px * var(--k))); } #camView .o-bw svg { width: max(18px, calc(30px * var(--k))); height: auto; filter: drop-shadow(0 0 1.5px #000c); }
#camView .o-bw.warn { color: var(--warn); } #camView .o-bw.bad { color: var(--bad); }
#camView .o-tr { right: calc(28px * var(--k)); top: calc(18px * var(--k)); align-items: center !important; }
#camView .o-bars { display: inline-flex; gap: max(1px, calc(2px * var(--k))); align-items: flex-end; height: max(8px, calc(15px * var(--k))); }
#camView .o-bars span { width: max(2px, calc(4px * var(--k))); background: #fff; box-shadow: 0 0 2px #000; opacity: .3; }
#camView .o-bars span:nth-child(1) { height: 30%; } #camView .o-bars span:nth-child(2) { height: 50%; } #camView .o-bars span:nth-child(3) { height: 70%; } #camView .o-bars span:nth-child(4) { height: 85%; } #camView .o-bars span:nth-child(5) { height: 100%; }
#camView .o-bars span.on { opacity: 1; }
#camView .o-bl { left: calc(28px * var(--k)); bottom: calc(30px * var(--k)); flex-direction: column; align-items: flex-start; gap: calc(10px * var(--k)); }
#camView .o-br { right: calc(28px * var(--k)); bottom: calc(30px * var(--k)); }
#camView .o-ha { position: relative; width: max(26px, calc(64px * var(--k))); aspect-ratio: 1; perspective: max(65px, calc(160px * var(--k))); }
#camView .o-hp { position: absolute; inset: 0; transform-style: preserve-3d; }
#camView .o-hp svg { position: absolute; inset: 0; width: 100%; height: 100%; }`;
// 웹 — 로그 재생 중에만 캠 버튼이 보이고, 랩서버에 올라간 녹화만 재생 시각에 맞춰 튼다.
// 🔴 웹은 실시간 영상을 열지 않는다 (camMode 의 live 는 APP 만) — 2026-11-10 사용자 결정
function webCamInit() {
  const st = document.createElement('style');
  st.textContent = CAM_CSS;
  document.head.append(st);
  $('linkSt').insertAdjacentHTML('beforebegin', '<span class="st" id="camSt" title="캠" hidden><svg class="i"><use href="#i-cam"/></svg></span>');
  document.body.insertAdjacentHTML('beforeend', CAM_VIEW);
  camInit();
}
function camInit() {
  try { const b = JSON.parse(localStorage.getItem(CAM_KEY)); if (b && b.w > 0) CAM.box = b; } catch { /* 없음 */ }
  try { CAM.osd = localStorage.getItem(CAM_OSD_KEY) !== '0'; } catch { /* 없음 — 켜짐 */ }
  const el = $('camView');
  el.classList.toggle('nosd', !CAM.osd);
  // 방위 눈금 — 5° 마다, 15° 마다 길게, 45° 마다 글자. -180~540 을 깔고 밀어서 보인다 (4 px/°)
  let st = '';
  for (let a = -180; a <= 540; a += 5) {
    const l = a % 15 ? 6 : 12;
    st += `<line class="o-s" x1="${a * 4}" y1="${54 - l}" x2="${a * 4}" y2="54"/>`;
    if (a % 45 === 0) st += `<text class="o-ts o-hl" data-a="${a}" x="${a * 4}" y="36" text-anchor="middle">${a % 90 ? String((a + 360) % 360).padStart(3, '0') : 'NESW'[((a + 360) % 360) / 90]}</text>`;
  }
  el.querySelector('.o-st').innerHTML = st;
  let rl = '';   // 롤 눈금 — 아래 호
  for (const a of [-45, -30, -20, -10, 0, 10, 20, 30, 45]) {
    const t = a * Math.PI / 180, l = a % 30 ? 8 : 14;
    rl += `<line class="o-s" x1="${(120 * Math.sin(t)).toFixed(1)}" y1="${(120 * Math.cos(t)).toFixed(1)}" x2="${((120 + l) * Math.sin(t)).toFixed(1)}" y2="${((120 + l) * Math.cos(t)).toFixed(1)}"/>`;
  }
  el.querySelector('.o-roll').innerHTML = rl + '<path class="o-f o-rp" d="M0 117 l-7 -13 h14z"/>';
  let drag = null;
  const pts = new Map();   // 두 손가락 — 벌리면 커지고 오므리면 작아진다 (가운데 고정)
  const pinch = () => { const [a, b] = [...pts.values()]; return { d: Math.hypot(a.x - b.x, a.y - b.y) || 1 }; };
  const zoom = (b, w) => { w = Math.max(CAM_MIN, w); return { w, x: b.x + (b.w - w) / 2, y: b.y + (b.w - w) * 9 / 32 }; };
  const save = () => { CAM.box = CAM.cur; try { localStorage.setItem(CAM_KEY, JSON.stringify(CAM.cur)); } catch { /* 저장 불가 */ } };
  el.addEventListener('pointerdown', (e) => {
    if (!CAM.cur) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size === 2) drag = { p: pinch().d, b: { ...CAM.cur } };
    else if (pts.size === 1) drag = { c: e.target.tagName === 'I' ? e.target.dataset.c : '', x0: e.clientX, y0: e.clientY, b: { ...CAM.cur } };
    el.setPointerCapture(e.pointerId); e.preventDefault();
  });
  el.addEventListener('pointermove', (e) => {
    if (!drag || !pts.has(e.pointerId)) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const dx = e.clientX - drag.x0, dy = e.clientY - drag.y0, b = drag.b;
    if (drag.p) { if (pts.size < 2) return; CAM.box = zoom(b, b.w * pinch().d / drag.p); }
    else if (!drag.c) CAM.box = { ...b, x: b.x + dx, y: b.y + dy };
    else {   // 네 모서리 — 잡은 모서리의 맞은편을 고정하고 폭으로 키운다 (16:9)
      const w = Math.max(CAM_MIN, b.w + (drag.c[1] === 'e' ? dx : -dx));
      CAM.box = { w, x: drag.c[1] === 'w' ? b.x + b.w - w : b.x, y: drag.c[0] === 'n' ? b.y + (b.w - w) * 9 / 16 : b.y };
    }
    camPlace();
  });
  const end = (e) => {
    pts.delete(e.pointerId);
    if (!drag || pts.size) return;   // 한 손가락이 남으면 다 뗄 때까지 기다린다
    // 끌지 않고 누른 것 = 정보 오버레이 켜고 끄기 (모서리·두 손가락은 빼고)
    const tap = !drag.p && !drag.c && Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 5;
    drag = null; save();
    if (tap) {
      CAM.osd = !CAM.osd;
      el.classList.toggle('nosd', !CAM.osd);
      try { localStorage.setItem(CAM_OSD_KEY, CAM.osd ? '1' : '0'); } catch { /* 저장 불가 */ }
      camOsd();
    }
  };
  el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end);
  let wt = 0;   // 터치패드 핀치 — Chromium 은 ctrl+휠로 준다
  el.addEventListener('wheel', (e) => {
    if (!e.ctrlKey || !CAM.cur || drag) return;
    e.preventDefault();
    CAM.box = zoom(CAM.cur, CAM.cur.w * Math.exp(-e.deltaY / 100));
    camPlace();
    clearTimeout(wt); wt = setTimeout(save, 300);
  }, { passive: false });
  addEventListener('resize', camPlace);   // 창 크기·전체화면 전환
  $('camSt').addEventListener('click', () => camSet(!CAM.on));
  el.querySelector('video').muted = true;
  const im = el.querySelector('img');   // 못 그린 장은 깨진 그림 표시 대신 검게
  im.addEventListener('error', () => { im.style.visibility = 'hidden'; });
  im.addEventListener('load', () => { im.style.visibility = ''; });
}
// 화면 전체 위 오버레이 — 좌측 패널·상단 줄·재생 막대 위까지 옮기고 화면 가득까지 키운다 (가장자리 8px). 16:9 유지.
// 기본은 무대 오른쪽 아래(하단 칸 위)
function camPlace() {
  const el = $('camView');
  if (el.hidden) return;
  const W = innerWidth, H = innerHeight, g = CAM_G, top = g;
  let { x, y, w } = CAM.box || {};
  if (!CAM.box) {
    const m = document.querySelector('.main'), mr = m.getBoundingClientRect(), t = $('tiles');
    const tt = mr.top + (t.children.length ? t.offsetTop : m.clientHeight - 18);
    w = Math.min(m.clientWidth * 0.36, 420); x = mr.right - 12 - w; y = tt - 12 - w * 9 / 16;
  }
  w = Math.max(CAM_MIN, Math.min(w, W - 2 * g, (H - top - g) * 16 / 9));
  const h = w * 9 / 16;
  x = Math.max(g, Math.min(x, W - g - w)); y = Math.max(top, Math.min(y, H - g - h));
  Object.assign(el.style, { left: x + 'px', top: y + 'px', width: w + 'px' });
  el.querySelector('.osd').style.setProperty('--k', (w / 1280).toFixed(3));   // 오버레이 글자·간격은 창 폭에 비례 (목업 1280 기준)
  // 값 상자 — 작은 창에서도 숫자가 12px 아래로 줄지 않게 상자째 키운다
  CAM.bf = Math.max(1, 0.5 / (w / 1280));
  el.querySelectorAll('.o-sb').forEach((g) => { g.setAttribute('transform', g.getAttribute('transform').replace(/ scale\([^)]*\)/, '') + ` scale(${CAM.bf.toFixed(3)})`); });
  CAM.cur = { x, y, w };
}
function camShow() {
  const el = $('camView'), hid = !CAM.on || (!APP && !pb.on);
  if (el.hidden === hid) return;
  el.hidden = hid;
  camPlace();
}
// 정보 오버레이 — 실시간은 지금 텔레메트리, 재생은 그 시각의 로그 값 (render 가 부른다). 링크는 실시간(앱)에서만
// 테이프 눈금 — 눈금 자리(v0)가 바뀔 때만 다시 깔고, 사이는 밀어서 보인다
function camTape(g, val, step, x, side) {
  const ppu = 140 / (step * 3), v0 = Math.round(val / step) * step;
  if (g.dataset.v0 !== String(v0)) {
    g.dataset.v0 = v0;
    let h = '';
    for (let i = -5; i <= 5; i++) {
      const y = 400 - i * step * ppu, y2 = y - step / 2 * ppu;
      h += `<path class="o-s" d="M${x} ${y} h${side * 12} M${x} ${y2} h${side * 6}"/><text class="o-ts" x="${x + side * 18}" y="${y + 6}" text-anchor="${side > 0 ? 'start' : 'end'}">${v0 + i * step}</text>`;
    }
    g.innerHTML = h;
  }
  g.setAttribute('transform', `translate(0 ${((val - v0) * ppu).toFixed(1)})`);
  const hb = 17 * (CAM.bf || 1) + 9;
  g.querySelectorAll('text').forEach((t, i) => { const dy = Math.abs((i - 5) * step - (val - v0)) * ppu; t.style.visibility = dy < hb || dy > 132 ? 'hidden' : ''; });   // 값 상자 밑·테이프 끝은 비운다
}
function camOsd() {
  const el = $('camView');
  if (!el || el.hidden || !CAM.osd) return;
  const d = D(), q = (c) => el.querySelector(c);
  const ok = (x) => x != null && Number.isFinite(x);
  const v = (x, n) => ok(x) ? x.toFixed(n) : '—';
  const nu = (x, n, u) => `${v(x, n)}<span class="o-u">${u}</span>`;
  const n360 = (a) => ((a % 360) + 360) % 360, rel = (a) => ((a % 360) + 540) % 360 - 180;
  q('.o-md').textContent = $('mode').textContent || '';
  // 방위
  const h = d.hdg != null ? d.hdg : d.yaw;
  q('.o-st').setAttribute('transform', `translate(${640 - (h == null ? 0 : n360(h)) * 4} 0)`);
  q('.o-hv').textContent = h == null ? '—' : String(Math.round(n360(h)) % 360).padStart(3, '0');
  el.querySelectorAll('.o-hl').forEach((t) => { t.style.visibility = h != null && Math.abs(+t.dataset.a - n360(h)) < 12 ? 'hidden' : ''; });   // 가운데 값과 겹치는 글자는 숨긴다
  // 링크 · 배터리
  const lk = !pb.on && APP ? (APP_ST.links || []).find((l) => l.kind === LINK.active) : null;
  q('.o-lk').hidden = !lk;
  if (lk) { q('.o-lkn').textContent = lk.kind; q('.o-bars').querySelectorAll('span').forEach((s, i) => s.classList.toggle('on', i < lk.q)); }
  q('.o-bat').innerHTML = d.batt_pct == null ? '—' : `${d.batt_pct}<span class="o-u">%</span>`;   // 웹 상단 배터리와 같은 꼴·같은 기준 (35 % 주황, 20 % 빨강)
  q('.o-bw').className = 'o-bw ' + lvl(d.batt_pct, 35, 20);
  q('.o-bf').setAttribute('width', d.batt_pct != null ? (21 * Math.max(0, Math.min(100, d.batt_pct)) / 100).toFixed(1) : 0);
  // 자세 — 계기판 자세계와 같은 꼴 (기체가 기울면 반대로). 캠이 아래로 달려 실제 지평선과는 맞추지 않는다
  const r = d.roll || 0, p = Math.max(-40, Math.min(40, d.pitch || 0));
  q('.o-att').setAttribute('transform', `translate(640 400) rotate(${(-r).toFixed(1)}) translate(0 ${(p * 6).toFixed(1)})`);
  q('.o-rp').setAttribute('transform', `rotate(${(-Math.max(-50, Math.min(50, r))).toFixed(1)})`);
  q('.o-rv').textContent = ok(d.roll) ? `${Math.abs(r).toFixed(0)}° ${r < 0 ? 'L' : 'R'}` : '—';
  // 속도 · 고도
  camTape(q('.o-spdt'), ok(d.airspeed) ? d.airspeed : 0, 2, 148, 1);
  camTape(q('.o-altt'), ok(d.alt) ? d.alt : 0, 10, 1132, -1);
  q('.o-spd').textContent = v(d.airspeed, 0);
  q('.o-alt').textContent = v(d.alt, 0);
  q('.o-gs').textContent = v(d.groundspeed, 1);
  // 홈 — 기체 기준 방향으로 화살표를 돌린다
  const hb = geo.home != null && geo.home > 1 ? Math.atan2(-geo.e, -geo.n) * 180 / Math.PI : null;
  q('.o-ha').style.visibility = hb != null && h != null ? '' : 'hidden';
  if (hb != null && h != null) q('.o-hp').style.transform = `rotateX(50deg) rotateZ(${rel(hb - h).toFixed(1)}deg)`;
  q('.o-hd').innerHTML = nu(geo.home, 0, 'm');
  // 다음 WP — 번호/총수 · 거리 · 남은 시간(거리 ÷ 지면속도)
  const items = pb.on ? (pb.fl?.mission || []).map((m) => ({ lat: m[0], lon: m[1], seq: m[2] })) : misView();
  const wi = d.wp_seq == null ? -1 : items.findIndex((it) => it.seq === d.wp_seq);
  const wp = wi >= 0 && misPos(items[wi]) && d.lat != null ? items[wi] : null;
  const wd = wp ? hav(d.lat, d.lon, wp.lat, wp.lon) : null;
  q('.o-br').style.visibility = wi >= 0 ? '' : 'hidden';
  q('.o-wp').innerHTML = wi >= 0 ? `${wi + 1}<span class="o-u">/${items.length}</span>` : '';
  q('.o-wd').innerHTML = nu(wd, 0, 'm');
  const eta = wd != null && (d.groundspeed || 0) > 1 ? Math.round(wd / d.groundspeed) : null;
  q('.o-eta').textContent = eta == null ? '—' : `${String(Math.floor(eta / 60)).padStart(2, '0')}:${String(eta % 60).padStart(2, '0')}`;
  const wb = wp && h != null ? rel(Math.atan2((wp.lon - d.lon) * Math.cos(d.lat * Math.PI / 180), wp.lat - d.lat) * 180 / Math.PI - h) : null;
  const wm = q('.o-wpm');
  wm.style.visibility = wb != null && Math.abs(wb) <= 45 ? '' : 'hidden';
  if (wb != null) wm.setAttribute('transform', `translate(${(640 + wb * 4).toFixed(1)} 0)`);
}
function camSet(on) {
  CAM.on = on;
  $('camSt').classList.toggle('on', on);
  if (on && VP.recsFail) VP.recs = null;   // 목록을 못 받았으면 다시 누를 때 다시 묻는다
  camMode();
}
// 켜짐·재생 여부로 실시간 / 녹화를 고른다. 재생 중에는 실시간을 끊고, 재생이 끝나면 다시 붙는다
function camMode() {
  const el = $('camView');
  if (!el) return;
  const live = APP && CAM.on && !pb.on, rec = CAM.on && pb.on;
  if (!APP) $('camSt').hidden = !pb.on;
  el.classList.toggle('pb', rec);
  if (live !== CAM.live) {
    CAM.live = live;
    clearTimeout(CAM.retry); clearInterval(CAM.tick);
    CAM.ac?.abort(); CAM.ac = null;
    el.classList.remove('stall');
    if (live) {
      el.querySelector('b').textContent = '멈춤';
      CAM.last = performance.now(); CAM.fts = [];
      CAM.tick = setInterval(() => { el.classList.toggle('stall', performance.now() - CAM.last > 2000); camInfo(); }, 500);
      camRun();
    } else {
      el.querySelector('img').removeAttribute('src');
      if (CAM.url) URL.revokeObjectURL(CAM.url);
      CAM.url = '';
    }
  }
  if (rec) vpSync(); else vpStop();
  camShow();
}
// 오른쪽 아래 — 해상도 · fps. 실시간은 받은 장 기준(최근 2초), 녹화는 영상 크기와 녹화 fps
function camInfo() {
  const el = $('camView');
  let t = '';
  if (el.classList.contains('pb')) {
    const v = el.querySelector('video');
    if (VP.ready && v.videoWidth) t = `${v.videoWidth}×${v.videoHeight} · ${REC_FPS} fps`;
  } else {
    const im = el.querySelector('img'), f = CAM.fts, now = performance.now();
    while (f.length && now - f[0] > 2000) f.shift();
    if (im.naturalWidth && f.length > 1 && f[f.length - 1] > f[0]) {
      const r = (f.length - 1) / ((f[f.length - 1] - f[0]) / 1000);
      t = `${im.naturalWidth}×${im.naturalHeight} · ${r < 10 ? Math.round(r * 10) / 10 : Math.round(r)} fps`;
    }
  }
  el.querySelector('.ci').textContent = t;
}
function camFrame(bytes) {
  const u = URL.createObjectURL(new Blob([bytes], { type: 'image/jpeg' }));
  $('camView').querySelector('img').src = u;
  if (CAM.url) URL.revokeObjectURL(CAM.url);
  CAM.url = u; CAM.last = performance.now();
  CAM.fts.push(CAM.last); if (CAM.fts.length > 120) CAM.fts.shift();
  $('camView').classList.remove('stall');
}
// ── 재생 중 기내 녹화 ──
// 재생 시각 T = t0_utc(로그 프레임 0 의 UTC) + pb.t. T 를 품은 녹화(t0 ≤ T ≤ t1)를 골라 currentTime = T − 녹화 t0.
// 배속·재생/멈춤은 pb 를 따르고, 0.3 s 넘게 어긋나면(되감기 포함) 다시 찾아 간다. 틱(5 Hz)마다 불린다
function vpTag(t) {
  const el = $('camView');
  el.querySelector('b').textContent = t || '멈춤';
  el.classList.toggle('stall', !!t);
}
function vpStop() {
  const el = $('camView');
  if (!el) return;
  const v = el.querySelector('video');
  VP.gen++; VP.name = ''; VP.ready = false;
  if (v.getAttribute('src')) { v.pause(); v.removeAttribute('src'); v.load(); }
}
async function vpRecs() {
  const F = pb.fl;
  VP.recs = 'loading';
  let recs = null;
  try {
    const r = await fetch('/api/cam/recs', { cache: 'no-store' });
    if (!r.ok) { r.body?.cancel(); throw new Error(); }
    const j = await r.json();
    if (Array.isArray(j)) recs = j;
  } catch { /* 없음 */ }
  if (VP.fl !== F) return;
  VP.recs = recs || []; VP.recsFail = !recs;
  if (CAM.on && pb.on) vpSync();
}
async function vpLoad(name) {
  const g = ++VP.gen, v = $('camView').querySelector('video'), url = '/api/cam/rec/' + encodeURIComponent(name);
  VP.name = name; VP.ready = false;
  if (v.getAttribute('src')) { v.pause(); v.removeAttribute('src'); v.load(); }
  for (;;) {   // 첫 바이트만 물어 받기를 일으키고, 202(받는 중)면 1초마다 다시
    let r = null;
    try { r = await fetch(url, { cache: 'no-store', headers: { Range: 'bytes=0-0' } }); } catch { /* 없음 */ }
    if (r && r.status === 202) { r.body?.cancel(); await sleep(1000); if (g !== VP.gen) return; continue; }
    r?.body?.cancel();
    if (g !== VP.gen) return;
    if (!r || !r.ok) { VP.bad[name] = Date.now(); return; }
    break;
  }
  v.addEventListener('loadedmetadata', () => { if (g === VP.gen) { VP.ready = true; if (CAM.on && pb.on) vpSync(); } }, { once: true });
  v.addEventListener('error', () => { if (g === VP.gen) VP.bad[name] = Date.now(); }, { once: true });
  v.src = url;
}
function vpSync() {
  const v = $('camView').querySelector('video'), F = pb.fl;
  if (!F) return;
  if (VP.fl !== F) { vpStop(); Object.assign(VP, { fl: F, recs: null, recsFail: false, bad: {} }); }   // 재생마다 목록을 한 번
  if (VP.recs === null) vpRecs();
  if (VP.recs === null || VP.recs === 'loading') return vpTag('받는 중');
  const T = F.t0_utc == null ? null : F.t0_utc + pb.t;
  const r = T == null ? null : VP.recs.find((x) => x.t0 <= T && T <= x.t1);
  if (!r) { if (!v.paused) v.pause(); return vpTag('영상 없음'); }
  if (VP.bad[r.name] && Date.now() - VP.bad[r.name] > 10000) { delete VP.bad[r.name]; VP.name = ''; }   // 실패는 10초 뒤 다시
  if (r.name !== VP.name) vpLoad(r.name);
  if (VP.bad[r.name]) return vpTag('영상 없음');
  if (!VP.ready) return vpTag('받는 중');
  const want = T - r.t0;
  if (v.playbackRate !== pb.rate) v.playbackRate = pb.rate;
  if (Math.abs(v.currentTime - want) > 0.3) v.currentTime = want;
  const run = pb.playing && !pb.seeking;
  if (run && v.paused) v.play().catch(() => {});
  else if (!run && !v.paused) v.pause();
  vpTag('');
  camInfo();
}
async function camRun() {
  const ac = new AbortController(), lat = new TextDecoder('latin1');
  CAM.ac = ac;
  try {
    const r = await fetch('/api/cam/live?' + Date.now(), { cache: 'no-store', headers: { 'X-SHADEX': '1' }, signal: ac.signal });
    if (r.status === 409) {   // 다른 PC 가 보는 중 — 먼저 본 쪽이 끌 때까지 그쪽 것
      r.body?.cancel();
      if (CAM.ac !== ac) return;
      camSet(false); btnFail('camSt');
      const b = $('camSt'); b.title = '다른 PC 사용 중'; clearTimeout(b._tt); b._tt = setTimeout(() => { b.title = '캠'; }, 4000);
      return;
    }
    if (!r.ok || !r.body) { r.body?.cancel(); throw new Error(); }
    const rd = r.body.getReader();
    let buf = new Uint8Array(0);
    for (;;) {
      const { done, value } = await rd.read();
      if (done) break;
      const nb = new Uint8Array(buf.length + value.length); nb.set(buf); nb.set(value, buf.length); buf = nb;
      let o = 0;
      for (;;) {   // 부분 머리 … Content-Length: N \r\n\r\n <JPEG N 바이트>
        let he = -1;
        for (let i = o; i + 3 < buf.length; i++) if (buf[i] === 13 && buf[i + 1] === 10 && buf[i + 2] === 13 && buf[i + 3] === 10) { he = i; break; }
        if (he < 0) break;
        const m = /content-length:\s*(\d+)/i.exec(lat.decode(buf.subarray(o, he)));
        if (!m) { o = he + 4; continue; }
        const b0 = he + 4, n = Number(m[1]);
        if (buf.length < b0 + n) break;
        camFrame(buf.slice(b0, b0 + n));
        o = b0 + n;
      }
      if (o) buf = buf.slice(o);
      if (buf.length > 8e6) throw new Error();   // 머리를 못 찾는 흐름
    }
  } catch { if (ac.signal.aborted) return; }
  if (CAM.ac !== ac || !CAM.live) return;
  CAM.ac = null;   // 끊겼다 — 멈춤 표시를 두고 3초마다 다시
  $('camView').classList.add('stall');
  CAM.retry = setTimeout(camRun, 3000);
}

// 피토 보정 — rim3 앱의 점검 탭. 시작하면 FC 표준 절차가 돌고 상태만 읽는다
const PT = { step: 'idle', s: null, timer: 0 };
const ptFmt = (v) => v == null ? '—' : `${v < 0 ? '−' : ''}${Math.abs(v).toFixed(2)} Pa`;
const ptRow = (k, v) => `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
function pitotRender() {
  const el = $('pitot');
  const show = tab === 'pf' && !REMOTE && (PT.step !== 'idle' || (S.live && !D().armed && !pb.on));
  el.hidden = !show;
  if (!show) return;
  const s = PT.s || {}, st = PT.step === 'run' ? s.state : PT.step;
  const box = (m, body = '', cls = '') => `<div class="t">Pitot Cal</div><div class="m ${cls}">${m}</div>${body}`;
  const bar = (p) => `<div class="pb"><i style="width:${Math.max(0, Math.min(100, p))}%"></i></div>`;
  let h, card = true;
  if (st === 'idle') { h = '<button data-p="open">Pitot Cal</button>'; card = false; }
  else if (st === 'cover') h = box('Cover pitot', '<div class="g"><button data-p="go">Start</button><button class="sub" data-p="close">Cancel</button></div>');
  else if (st === 'blow') h = box('Blow into inlet', ptRow('Pressure', `${s.pressure ?? 0} / 50 Pa`) + bar((s.pressure ?? 0) * 2));
  else if (st === 'done') h = box('Done', ptRow('Previous', ptFmt(s.prev)) + ptRow('New', ptFmt(s.new)) + (s.temp != null ? ptRow('Sensor', `${s.temp.toFixed(1)} °C`) : '') + '<button data-p="close">Close</button>', 'ok');
  else if (st === 'failed') h = box(s.restored === false ? 'Failed · Not restored' : 'Failed · Restored', (s.prev != null ? ptRow('Value', ptFmt(s.prev)) : '') + '<button data-p="close">Close</button>', 'bad');
  else h = box('Measuring', bar((s.progress ?? 0) / 0.8));
  el.classList.toggle('card', card);
  if (el._h !== h) { el._h = h; el.innerHTML = h; }
}
async function pitotPoll() {
  try { const r = await misApi('/api/pitot'); if (r.status === 200) PT.s = r.j; } catch { /* 다음 주기 */ }
  if (PT.step !== 'run') return;
  if (PT.s?.state === 'done' || PT.s?.state === 'failed') { clearInterval(PT.timer); PT.timer = 0; }
  pitotRender();
}
async function pitotStart() {
  PT.s = { state: 'start' }; PT.step = 'run'; pitotRender();
  let r = null;
  try { r = await misApi('/api/pitot', {}); } catch { /* 아래에서 실패로 */ }
  if (r?.status !== 200) { PT.s = { state: 'failed', error: r?.j.error }; pitotRender(); return; }
  clearInterval(PT.timer);
  PT.timer = setInterval(pitotPoll, 300);
}
function pitotInit() {
  document.querySelector('.main').insertAdjacentHTML('afterbegin', '<div id="pitot" hidden></div>');
  $('pitot').addEventListener('click', (e) => {
    const a = e.target.closest('[data-p]')?.dataset.p;
    if (a === 'open') PT.step = 'cover';
    else if (a === 'close') { PT.step = 'idle'; PT.s = null; }
    else if (a === 'go') return pitotStart();
    else return;
    pitotRender();
  });
}

function appInit() {
  const st = document.createElement('style');
  st.textContent = `
#pushSt[hidden] { display: none; }
#pitot { position: absolute; top: 100px; right: 18px; width: 230px; z-index: 3; font-size: 13px; color: var(--ink); }
#pitot[hidden] { display: none; }
#pitot.card { background: #f4f4f6ee; border-radius: 12px; padding: 14px 16px; box-shadow: 0 2px 10px #0002; }
#pitot button { display: block; width: 100%; background: #fff; border: 0; border-radius: 10px; padding: 10px; font: inherit; font-size: 14px; font-weight: 700; color: var(--ink); cursor: pointer; box-shadow: 0 1px 4px #0002; }
#pitot .kv + button { margin-top: 8px; }
#pitot .t { font-weight: 700; color: var(--dim); margin-bottom: 6px; }
#pitot .m { font-size: 20px; font-weight: 800; } #pitot .m.ok { color: var(--ok); } #pitot .m.bad { color: var(--bad); }
#pitot .g { display: flex; gap: 8px; margin-top: 10px; } #pitot .g .sub { color: var(--dim); }
#pitot .kv { display: flex; justify-content: space-between; padding: 4px 0; } #pitot .kv b { font-weight: 700; font-variant-numeric: tabular-nums; }
#pitot .pb { height: 6px; border-radius: 3px; background: var(--line); margin-top: 8px; overflow: hidden; } #pitot .pb i { display: block; height: 100%; background: var(--acc); }
#shareSt, #camSt, #esmSt { cursor: pointer; }
${CAM_CSS}
#askM { position: fixed; inset: 0; z-index: 40; background: rgba(23,26,32,.35); display: grid; place-items: center; }
#askM[hidden] { display: none; }
#askM > div { background: var(--bg); border-radius: 12px; padding: 20px; width: min(360px, calc(100% - 32px)); display: grid; gap: 14px; }
#askM p { margin: 0; white-space: pre-line; }
#askM p:first-line { font-weight: 700; }
#askM .r { display: flex; gap: 8px; justify-content: flex-end; }
#askM .r button { border: 0; border-radius: 8px; padding: 9px 18px; font-weight: 600; cursor: pointer; background: var(--card); }
#askM .r button.p { background: #fff; color: var(--ink2); border: 1px solid var(--line); }
#shareSt:not(.on) svg.i { opacity: .35; } #shareSt.on { color: var(--acc); }
#esmSt:not(.on) svg.i { opacity: .35; } #esmSt.on { color: var(--acc); }
.esmT i { display: inline-block; transform: translate(10px, -50%); white-space: nowrap; font-style: normal; font-size: 12px; font-weight: 700; color: #171a20; background: #ffd600; border-radius: 6px; padding: 2px 7px; box-shadow: 0 1px 3px #0003; }
#lost { position: fixed; left: 15vw; top: 15vh; width: 70vw; height: 70vh; z-index: 30; display: grid; place-items: center; pointer-events: none;
 }
#lost[hidden] { display: none; }
#lost > div { display: flex; flex-direction: column; align-items: center; gap: 4vh; }
#rtlBtn { pointer-events: auto; font: inherit; font-size: clamp(16px, 1.6vw, 22px); font-weight: 600; letter-spacing: .1em; padding: .6em 2.4em; border-radius: 10px; cursor: pointer;
  border: 1px solid var(--bad); background: #fff; color: var(--bad); }
#rtlBtn.arm { background: var(--bad); color: #fff; }
#rtlBtn:disabled { cursor: default; opacity: .7; }
#rtlBtn[hidden] { display: none; }
#lost b { color: var(--bad); font-size: clamp(44px, 9vw, 150px); font-weight: 300; letter-spacing: .12em; animation: lostBlink 1s steps(2, start) infinite; }
@keyframes lostBlink { to { opacity: .35; } }
.pbbtn.on { background: var(--acc); border-color: var(--acc); color: #fff; }
.pbbtn:disabled { color: var(--muted); cursor: default; }
.mo { display: grid; grid-template-columns: 56px 1fr; gap: 8px; align-items: center; font-size: 13px; border-top: 1px solid var(--line); padding-top: 10px; }
.mo[hidden] { display: none; }
.mo > span { color: var(--dim); }
.mo .btns { grid-column: 1 / -1; display: flex; gap: 6px; }
.mo .btns .pbbtn { flex: 1; justify-content: center; }
#misDel { color: var(--bad); }
.mo input, .mo select, .mf input { font: inherit; font-size: 13px; padding: 4px 6px; border: 1px solid var(--line); border-radius: 6px; background: #fff; width: 100%; min-width: 0; }
.mf .n { display: grid; grid-template-columns: minmax(0, 1fr) auto auto auto; align-items: center; gap: 2px 6px; border-top: 1px solid var(--line); padding: 4px 0; font-size: 13px; }
.mf .n .o { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; border: 0; background: none; padding: 3px 0; font: inherit; text-align: left; cursor: pointer; min-width: 0; }
.mf .n button.o:hover { color: var(--acc); }
.mf .n .m { color: var(--dim); font-size: 12px; font-variant-numeric: tabular-nums; }
.mf .n .ic { border: 0; background: none; padding: 3px; color: var(--dim); cursor: pointer; display: flex; }
.mf .n .ic.x { color: var(--bad); }
.mf .n .ic svg.i { width: 15px; height: 15px; stroke-width: 1.8; }
.mf .n.ask { background: #fff; border-radius: 6px; padding: 4px 6px; }
.mf .n .q { grid-column: 1 / -1; display: flex; gap: 6px; padding: 4px 0 2px; }
.mf .n .q .pbbtn { flex: 1; justify-content: center; }
.mf .n .q .del { color: var(--bad); }
.ms { display: flex; flex-direction: column; gap: 8px; font-size: 13px; }
.ms[hidden] { display: none; }
.ms .sec { color: var(--dim); font-size: 12px; font-weight: 600; }
.ms .kv { display: grid; grid-template-columns: 1fr 72px 28px; gap: 8px; align-items: center; }
.ms .kv i { font-style: normal; color: var(--dim); }
.ms input.ch { border-color: var(--acc); }
.ms .s .pbbtn { flex: 1; justify-content: center; }
.mkp { display: grid; place-items: center; border-radius: 50%; background: #fff; border: 1.5px solid var(--acc); color: var(--acc); font-weight: 700; font-size: 13px; line-height: 1; opacity: .85; cursor: copy; }
.mf .s { display: flex; gap: 8px; margin-top: 8px; }
#misMsg { font-size: 13px; }
#misMsg .e { color: var(--bad); } #misMsg .w { color: var(--warn); } #misMsg .o { color: var(--ok); }
#linkSt { position: relative; cursor: pointer; }
#linkSt.off svg.i { opacity: .35; }
#linkMenu { position: absolute; top: 30px; right: -8px; z-index: 50; background: #fff; border-radius: 12px; box-shadow: 0 8px 28px rgba(0,0,0,.14), 0 0 0 1px rgba(0,0,0,.05); padding: 6px; min-width: 130px; }
#linkMenu[hidden] { display: none; }
#linkMenu a { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 9px 12px; border-radius: 8px; font-weight: 700; font-size: 15px; color: var(--ink); cursor: pointer; }
#linkMenu a:hover { background: #f0f2f6; }
#linkMenu a.on { color: var(--acc); }
#linkSt > svg.i { display: none; }
#linkBars { display: flex; align-items: center; gap: 14px; }
#linkBars:empty::before { content: '—'; color: var(--muted); }
.lk { display: flex; align-items: center; gap: 6px; font-weight: 600; font-size: 13px; }
.lk.q1 { color: var(--bad); } .lk.q2 { color: var(--warn); }
.sig { display: flex; align-items: flex-end; gap: 2px; height: 14px; }
.sig i { width: 3px; background: var(--line); border-radius: 1px; }
.sig i:nth-child(1) { height: 4px; } .sig i:nth-child(2) { height: 6.5px; } .sig i:nth-child(3) { height: 9px; } .sig i:nth-child(4) { height: 11.5px; } .sig i:nth-child(5) { height: 14px; }
.sig i.on { background: currentColor; }`;
  document.head.append(st);

  $('linkSt').insertAdjacentHTML('beforebegin',
    '<span class="st" id="pushSt" hidden>푸시 대기 <span class="num" id="pushN"></span></span>' +
    '<span class="st" id="camSt" title="캠"><svg class="i"><use href="#i-cam"/></svg></span>' +
    '<span class="st" id="shareSt" title="공유"><svg class="i"><use href="#i-share"/></svg></span>' +
    '<span class="st" id="esmSt" title="전파"><svg class="i"><use href="#i-rf"/></svg></span>');
  document.body.insertAdjacentHTML('beforeend', '<div id="lost" hidden><div><b id="lostT">LINK LOST</b><button id="rtlBtn">RTL</button></div></div>');
  $('linkSt').insertAdjacentHTML('beforeend',
    '<div id="linkMenu" hidden><a data-m="auto">자동<span></span></a><a data-m="USB">USB<span></span></a><a data-m="LTE">LTE<span></span></a><a data-m="ELRS">ELRS<span></span></a></div>');
  pitotInit();
  $('linkSt').insertAdjacentHTML('afterbegin', '<span id="linkBars"></span>');
  $('linkSt').addEventListener('click', async (e) => {
    const a = e.target.closest('#linkMenu a');
    if (!a) { $('linkMenu').hidden = !$('linkMenu').hidden; return; }
    $('linkMenu').hidden = true;
    const r = await misApi('/api/linkctl', { mode: a.dataset.m });
    if (r.status === 200 && r.j.mode) Object.assign(LINK, r.j); else btnFail('linkSt');
    appRender();
  });
  addEventListener('click', (e) => { if (!e.target.closest('#linkSt')) $('linkMenu').hidden = true; });
  $('esmSt').addEventListener('click', () => esmSet(!ESM.on));
  $('shareSt').addEventListener('click', async () => {
    const r = await misApi('/api/share', { on: !APP_ST.share });
    if (r.status === 200 && typeof r.j.on === 'boolean') APP_ST.share = r.j.on; else btnFail('shareSt');
    appRender();
  });
  // 캠 — 보는 동안만 Pi5 가 LTE 로 보낸다 (녹화는 시동 따라 Pi5 가 알아서). 끄면 fetch 를 끊어 송출이 멈춘다
  document.body.insertAdjacentHTML('beforeend', CAM_VIEW);   // 화면 전체 위 오버레이 (대화상자·LINK LOST 만 위)
  camInit();
  document.body.insertAdjacentHTML('beforeend', '<div id="askM" hidden><div><p></p><div class="r"><button type="button" data-a="0">취소</button><button type="button" class="p" data-a="1">확인</button></div></div></div>');
  $('askM').addEventListener('click', (e) => { const a = e.target.closest('[data-a]'); if (a) askDone(a.dataset.a === '1'); else if (e.target.id === 'askM') askDone(false); });
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('askM').hidden) askDone(false); });
  // 하행이 끊겼을 때 사람이 고르는 RTL — 두 번 눌러야 나간다. 상행은 살아 있을 수 있어 앱은 보내기만 한다
  $('rtlBtn').addEventListener('click', async () => {
    const b = $('rtlBtn');
    clearTimeout(b._t);
    if (!b.classList.contains('arm')) {
      b.classList.add('arm'); b.textContent = 'RTL 실행';
      b._t = setTimeout(rtlReset, 5000);
      return;
    }
    b.disabled = true; b.classList.remove('arm');
    // 백엔드가 링크 서비스를 확인하고 보낸 뒤, 3초 안에 FC 모드가 RTL 로 바뀌는지 본다 (하행이 끊겼으면 확인 못 함)
    let r = null;
    try { r = await misApi('/api/rtl', {}); } catch { /* 아래에서 실패 표시 */ }
    b.textContent = !r ? 'RTL 실패 · 앱 백엔드 없음' : r.status !== 200 ? 'RTL 실패 · ' + (r.j.error || r.status)
      : r.j.confirmed ? 'RTL 확인' : 'RTL 보냄 · 응답 없음';
    b._t = setTimeout(rtlReset, 6000);
  });
  // 기록 패널 머리에 업로드(FC 로그 → 랩서버) 버튼
  $('recX').insertAdjacentHTML('beforebegin', '<button class="up" id="pbUp"><svg class="i"><use href="#i-up"/></svg><span class="ring"><i class="spin"></i><b class="pct"></b></span><svg class="i warn"><use href="#i-warn"/></svg><b class="cnt"></b></button>');
  $('pbUp').onclick = upStart;
  appOn = true;
  appLoop(); linkLoop();
  if (MIS_EDIT) misEditInit();
}

// rim3 앱의 미션 편집 — 좌측 미션 패널에 버튼·편집 칸을 더한다
function misEditInit() {
  $('misH').innerHTML = '<div class="rf"><button id="misFile">파일</button><button id="misSet">세팅</button></div>' +
    '<button class="up" id="misUndo" title="되돌리기" disabled><svg class="i"><use href="#i-undo"/></svg></button>' +
    (REMOTE ? '' : '<button class="up" id="misRead" title="FC 읽기"><svg class="i"><use href="#i-down"/></svg></button>' +   // FC 읽기·쓰기는 rim3 만
    '<button class="up" id="misUp" title="업로드"><svg class="i"><use href="#i-up"/></svg></button>');
  $('misH').insertAdjacentHTML('afterend', '<div class="mf" id="misMf" hidden></div><div class="mf ms" id="misSf" hidden></div>');
  $('misProf').insertAdjacentHTML('afterend', '<div class="mo" id="misOpt" hidden></div><div id="misMsg"></div>');
  if (!REMOTE) { $('misRead').onclick = misRead; $('misUp').onclick = misUpload; }
  $('misFile').onclick = misFileToggle;
  $('misSet').onclick = misSetToggle;
  $('misUndo').onclick = misUndo;
  $('misMf').addEventListener('click', misFileClick);
  $('misSf').addEventListener('change', (e) => {
    const el = e.target, v = el.value === '' ? null : Number(el.value);
    if (el.id === 'misDefAlt') MIS.defAlt = v > 0 ? v : null;
    else if (el.id === 'misSpd') misSpeed(v > 0 ? v : null);
  });
  $('misSf').addEventListener('input', misFcDirty);
  $('misSf').addEventListener('click', (e) => { if (e.target.id === 'misFcW') misFcWrite(); });
  $('misTbl').addEventListener('click', (e) => {
    const r = e.target.closest('.r[data-i]');
    if (r) misSelect(Number(r.dataset.i));
  });
  $('misOpt').addEventListener('change', (e) => {
    const el = e.target, it = MIS.items[MIS.sel];
    if (!it) return;
    const f = el.dataset.f;
    misPush();
    if (f === 'spd') {
      const v = Number(el.value);
      if (v > 0) it.params[1] = v; else { MIS.undo.pop(); misUndoState(); }
      misTable(); misOpt(); misSetSync();
    } else if (f === 'cmd') {
      it.cmd = Number(el.value); it.params = it.params || [null, null, null, null];
      it.params[0] = it.cmd === 19 ? (it.params[0] ?? 10) : null;
      if (it.cmd !== 19) it.params[2] = null;
      misTable(); misOpt(); misDraw();
    } else if (f === 'alt') { it.alt = Number(el.value); misTable(); }
    else if (f === 'hold') it.params[0] = el.value === '' ? null : Number(el.value);
    else if (f === 'rad') { it.params[2] = el.value === '' ? null : Number(el.value); misDraw(); }
    else if (f === 'lat' || f === 'lon') {
      const v = Number(el.value);
      if (el.value === '' || !isFinite(v)) { misOpt(); return; }
      it[f] = +v.toFixed(7); misDraw();
    }
    misCheckSoon();
  });
  $('misOpt').addEventListener('click', (e) => {
    const a = e.target.closest('[data-a]')?.dataset.a, i = MIS.sel, items = MIS.items;
    if (!a || i < 0) return;
    const j = a === 'up' ? i - 1 : a === 'down' ? i + 1 : i;
    if (j < 0 || j >= items.length) return;
    misPush();
    if (a === 'del') { items.splice(i, 1); MIS.sel = -1; }
    else if (a === 'dup') { items.splice(i + 1, 0, JSON.parse(JSON.stringify(items[i]))); MIS.sel = i + 1; }
    else { [items[i], items[j]] = [items[j], items[i]]; MIS.sel = j; }
    misRedraw(); misSetSync();
  });

  misTable();
}

function misOpt() {
  const box = $('misOpt'), it = MIS.items[MIS.sel];
  box.hidden = !it;
  if (!it) { box.innerHTML = ''; return; }
  const n = MIS.items.length, btns = `<div class="btns"><button class="pbbtn" data-a="up"${MIS.sel ? '' : ' disabled'}>↑</button>` +
    `<button class="pbbtn" data-a="down"${MIS.sel < n - 1 ? '' : ' disabled'}>↓</button><button class="pbbtn" data-a="dup">복제</button>` +
    `<button class="pbbtn" id="misDel" data-a="del">삭제</button></div>`;
  if (it.cmd === MIS_SPD) { box.innerHTML = `<span>속도</span><input type="number" min="0.5" step="0.5" data-f="spd" value="${it.params[1] ?? ''}">${btns}`; return; }
  const opts = Object.entries(MIS_CMD).filter(([c]) => Number(c) !== MIS_SPD).map(([c, n]) => `<option value="${c}"${Number(c) === it.cmd ? ' selected' : ''}>${n}</option>`).join('') +
    (MIS_CMD[it.cmd] ? '' : `<option value="${it.cmd}" selected disabled>${it.cmd}</option>`);
  const hold = it.cmd === 19 ? `<span>초</span><input type="number" min="0" step="1" data-f="hold" value="${it.params && it.params[0] != null ? it.params[0] : ''}">` +
    `<span>반경</span><input type="number" min="${MIS_TURN_R}" step="10" placeholder="${MIS_TURN_R}" data-f="rad" value="${it.params && it.params[2] ? it.params[2] : ''}">` : '';
  box.innerHTML = `<span>명령</span><select data-f="cmd">${opts}</select>` +
    `<span>고도</span><input type="number" step="0.5" data-f="alt" value="${it.alt ?? ''}">${hold}` +
    `<span>위도</span><input type="number" step="0.0000001" data-f="lat" value="${it.lat}">` +
    `<span>경도</span><input type="number" step="0.0000001" data-f="lon" value="${it.lon}">` +
    btns;
}

function misMsg(h) { $('misMsg').innerHTML = h; }
function misIssues() {
  return MIS.errors.map((m) => `<div class="e">${esc(m)}</div>`).join('') + MIS.warnings.map((m) => `<div class="w">${esc(m)}</div>`).join('');
}

function misUpState() {
  const b = $('misUp'); if (!b) return;
  // 재생 중에는 로그의 시동 값이 보이므로 아예 막는다
  b.disabled = pb.on || !!D().armed || MIS.busy || !MIS.items.length || MIS.errors.length > 0;
  misFcDirty();
}

let misChkT = 0, misChkN = 0;
function misCheckSoon() { MIS.errors = []; MIS.warnings = []; misUpState(); clearTimeout(misChkT); misChkT = setTimeout(misCheck, 400); }
async function misCheck() {
  const n = ++misChkN;
  if (!MIS.items.length) { MIS.errors = []; MIS.warnings = []; misMsg(''); misUpState(); return null; }
  const r = await misApi('/api/mission/check', { items: MIS.items });
  if (n !== misChkN) return null;
  MIS.errors = Array.isArray(r.j.errors) ? r.j.errors : (r.j.ok === false && r.j.error ? [r.j.error] : []);
  MIS.warnings = (Array.isArray(r.j.warnings) ? r.j.warnings : []).concat(misTerrainWarn(MIS.items));
  misMsg(misIssues()); misUpState();
  return r.j;
}

async function misRead() {
  misMsg('');
  const r = await misApi('/api/mission');
  if (r.status === 403) { btnFail('misRead'); return; }
  if (!r.j.ok) { misMsg(`<div class="e">${esc(r.j.error || '읽기 실패')}</div>`); return; }
  misPush();
  MIS.items = r.j.items || []; MIS.link = r.j.link || ''; MIS.name = null;
  MIS.sel = -1; misRenum(); misTable(); misOpt(); misDraw(); misFit(); misCheckSoon(); misSetSync();
}

// 되돌리기 — 바꾸기 직전의 항목을 쌓아 둔다
function misPush() { MIS.undo.push(JSON.stringify(MIS.items)); if (MIS.undo.length > 50) MIS.undo.shift(); misUndoState(); }
function misUndoState() { const b = $('misUndo'); if (b) b.disabled = !MIS.undo.length; }
function misRedraw() { misRenum(); misTable(); misOpt(); misDraw(); misCheckSoon(); }
function misUndo() {
  if (!MIS.undo.length) return;
  MIS.items = JSON.parse(MIS.undo.pop()); MIS.sel = -1;
  misUndoState(); misRedraw(); misSetSync();
}
// at 자리에 경유점 — 기본 고도, 없으면 앞쪽 비행 항목의 고도
function misInsert(at, ll) {
  const ref = MIS.items.slice(0, at).reverse().find((x) => misPos(x) && x.cmd !== 21 && x.cmd !== 85);
  misPush();
  MIS.items.splice(at, 0, { seq: 0, cmd: 16, frame: 3, lat: +ll.lat.toFixed(7), lon: +ll.lng.toFixed(7), alt: MIS.defAlt ?? (ref ? ref.alt : 10), params: [null, null, null, null] });
  MIS.sel = at;
  misRedraw();
}

// 파일·세팅 칸은 하나만 열린다 (p: 'file' | 'set' | null)
function misPanels(p) {
  $('misMf').hidden = p !== 'file'; $('misSf').hidden = p !== 'set';
  $('misFile').classList.toggle('on', p === 'file'); $('misSet').classList.toggle('on', p === 'set');
}

// ── 세팅 — 미션(기본 고도·비행 속도)과 FC(RTL 고도·순항 속도) ──
const MIS_FCP = { RTL_RETURN_ALT: 'RTL 고도', MPC_XY_CRUISE: '순항 속도' };
const misSpdItem = () => MIS.items.find((x) => x.cmd === MIS_SPD);
function misSetToggle() {
  const open = $('misSf').hidden;
  misPanels(open ? 'set' : null);
  if (open) { misSetRender(); if (!REMOTE) misFcRead(); }
}
function misSetRender() {
  const sp = misSpdItem(), f = MIS.fcp || {}, v = (x) => x == null ? '' : +x.toFixed(2);
  const fc = (n, id, unit, min, max, step) => `<label class="kv"><span>${MIS_FCP[n]}</span><input type="number" id="${id}" data-p="${n}" min="${min}" max="${max}" step="${step}" value="${v(f[n])}"${f[n] == null ? ' disabled' : ''}><i>${unit}</i></label>`;
  $('misSf').innerHTML = '<div class="sec">미션</div>' +
    `<label class="kv"><span>기본 고도</span><input type="number" id="misDefAlt" min="1" step="0.5" value="${v(MIS.defAlt)}"><i>m</i></label>` +
    `<label class="kv"><span>비행 속도</span><input type="number" id="misSpd" min="0.5" step="0.5" value="${v(sp && sp.params[1])}"><i>m/s</i></label>` +
    (REMOTE ? '' : '<div class="sec">FC</div>' + fc('RTL_RETURN_ALT', 'misRtl', 'm', 5, 120, 1) + fc('MPC_XY_CRUISE', 'misCru', 'm/s', 1, 8, 0.5) +
    '<div class="s"><button class="pbbtn" id="misFcW" disabled>FC 쓰기</button></div>');
  misFcDirty();
}
// 항목이 바뀌면 열린 세팅 칸의 비행 속도를 맞춘다 (입력 중인 칸은 그대로)
function misSetSync() {
  const el = $('misSpd'), sp = misSpdItem();
  if (el && !$('misSf').hidden && document.activeElement !== el) el.value = sp ? sp.params[1] : '';
}
// 비행 속도 — 이륙 바로 뒤의 속도 항목 하나. 비우면 뺀다(FC 순항 속도로 난다)
function misSpeed(v) {
  const items = MIS.items, cur = items.findIndex((x) => x.cmd === MIS_SPD);
  if (v == null && cur < 0) return;
  misPush();
  if (v == null) MIS.items = items.filter((x) => x.cmd !== MIS_SPD);
  else if (cur >= 0) items[cur].params[1] = v;
  else items.splice(items.findIndex((x) => x.cmd === 22 || x.cmd === 84) + 1, 0, { seq: 0, cmd: MIS_SPD, frame: 2, lat: 0, lon: 0, alt: 0, params: [1, v, -1, 0] });
  MIS.sel = -1; misRedraw();
}
async function misFcRead() {
  if (!S.live || pb.on) return;
  const r = await misApi('/api/mission/params');
  if (r.status === 403) { btnFail('misSet'); return; }
  if (!r.j.ok) { misMsg(`<div class="e">${esc(r.j.error || 'FC 읽기 실패')}</div>`); return; }
  MIS.fcp = r.j.values;
  if (!$('misSf').hidden) misSetRender();
}
function misFcChanges() {
  const out = {};
  for (const el of $('misSf').querySelectorAll('input[data-p]')) {
    const v = Number(el.value), o = MIS.fcp && MIS.fcp[el.dataset.p];
    const ch = o != null && el.value !== '' && isFinite(v) && Math.abs(v - o) > 1e-4;
    el.classList.toggle('ch', ch);
    if (ch) out[el.dataset.p] = v;
  }
  return out;
}
function misFcDirty() {
  const b = $('misFcW');
  if (b) b.disabled = MIS.busy || pb.on || !!D().armed || !Object.keys(misFcChanges()).length;
}
async function misFcWrite() {
  const ch = misFcChanges();
  if (!Object.keys(ch).length || MIS.busy || pb.on || D().armed) return;
  if (!await askConfirm('FC 쓰기\n' + Object.entries(ch).map(([n, v]) => `${MIS_FCP[n]} ${+MIS.fcp[n].toFixed(2)} → ${v}`).join('\n'))) return;
  if (MIS.busy || pb.on || D().armed) return;   // 묻는 사이 바뀌었다
  MIS.busy = true; misUpState(); misMsg('');
  try {
    const r = await misApi('/api/mission/params', { values: ch });
    if (r.status === 403) { btnFail('misFcW'); return; }
    if (r.status === 409) { misMsg(`<div class="e">${r.j.error === 'busy' ? '다른 작업 중' : '시동 중'}</div>`); return; }
    if (!r.j.ok) { misMsg(`<div class="e">${esc(r.j.error || 'FC 쓰기 실패')}</div>`); return; }
    MIS.fcp = r.j.values;
    const push = { pending: '푸시 대기', done: '푸시 완료', failed: '푸시 실패' }[r.j.push] || '';
    misMsg(`<div class="${r.j.readback_ok ? 'o' : 'e'}">${r.j.readback_ok ? '되읽기 일치' : '되읽기 불일치'}</div>` +
      (r.j.commit ? `<div>커밋 ${esc(r.j.commit)}${push ? ` · ${push}` : ''}</div>` : ''));
  } finally { MIS.busy = false; misSetRender(); misUpState(); }
}

// ── 파일 — 저장 목록 열기·저장·이름 바꾸기·삭제 ──
function misFileToggle() {
  const open = $('misMf').hidden;
  misPanels(open ? 'file' : null);
  if (open) misFileList();
}
async function misFileList() {
  const r = await misApi('/api/missions');
  MIS.names = Array.isArray(r.j) ? r.j : [];
  const meta = (m) => [m.at, m.dist != null ? `${m.dist} m` : '', m.alt_max != null ? `최고 ${m.alt_max} m` : ''].filter(Boolean).join(' · ');
  $('misMf').innerHTML = MIS.names.map((m) => `<div class="n" data-n="${esc(m.name)}"><button class="o"><span>${esc(m.name)}</span><span class="m">${esc(meta(m))}</span></button>` +
    `<span class="num">${m.count ?? ''}</span><button class="ic" data-a="ren" title="이름 바꾸기"><svg class="i"><use href="#i-pen"/></svg></button>` +
    `<button class="ic x" data-a="del" title="삭제"><svg class="i"><use href="#i-x"/></svg></button></div>`).join('') +
    `<div class="s"><input id="misName" placeholder="이름" value="${esc(MIS.name || '')}"><button class="pbbtn" id="misSave">저장</button></div>`;
}
async function misFileClick(e) {
  if (e.target.id === 'misSave') return misSaveFile();
  const row = e.target.closest('.n'), a = e.target.closest('[data-a]')?.dataset.a;
  if (!row) return;
  const name = row.dataset.n;
  if (a === 'ren') return misRenRow(row);
  if (a === 'del') {
    if (!row.querySelector('.q')) { row.classList.add('ask'); row.insertAdjacentHTML('beforeend', '<div class="q"><button class="pbbtn del" data-a="delok">삭제</button><button class="pbbtn" data-a="no">취소</button></div>'); }
    return;
  }
  if (a === 'no') return misFileList();
  if (a === 'delok') {
    const r = await misApi('/api/missions/delete', { name });
    if (!r.j.ok) misMsg(`<div class="e">${esc(r.j.error || '삭제 실패')}</div>`);
    else if (MIS.name === name) MIS.name = null;
    return misFileList();
  }
  if (!e.target.closest('button.o')) return;
  const f = await misApi('/api/missions/' + encodeURIComponent(name));
  if (!f.j.ok) { misMsg(`<div class="e">${esc(f.j.error || '열기 실패')}</div>`); return; }
  misPush();
  MIS.items = f.j.items || []; MIS.name = f.j.name || name; MIS.link = ''; MIS.defAlt = f.j.default_alt ?? null;
  MIS.sel = -1; misRenum(); misTable(); misOpt(); misDraw(); misFit(); misCheckSoon();
  misPanels(null);
}
// 이름 칸을 입력으로 바꾼다 — Enter·바깥 누르면 바꾸고, Esc 는 그대로. 앞 번호는 서버가 지킨다
function misRenRow(row) {
  const name = row.dataset.n, num = (name.match(/^\d+-/) || [''])[0], old = name.slice(num.length);
  row.querySelector('button.o').outerHTML = `<input class="o" value="${esc(old)}">`;
  const inp = row.querySelector('input.o');
  inp.focus(); inp.select();
  let done = false;
  const fin = async (ok) => {
    if (done) return;
    done = true;
    const to = inp.value.trim();
    if (ok && to && to !== old) {
      const r = await misApi('/api/missions/rename', { name, to });
      if (r.j.ok) { if (MIS.name === name) MIS.name = r.j.name; }
      else misMsg(`<div class="e">${esc(r.j.error === 'exists' ? '같은 이름 있음' : r.j.error || '이름 바꾸기 실패')}</div>`);
    }
    misFileList();
  };
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') fin(true); else if (e.key === 'Escape') fin(false); });
  inp.addEventListener('blur', () => fin(true));
}
async function misSaveFile() {
  const name = $('misName').value.trim();
  if (!name || !MIS.items.length) return;
  const s = await misApi('/api/missions/save', { name, items: MIS.items, default_alt: MIS.defAlt });
  if (s.j.ok) { MIS.name = s.j.name; misMsg(`<div class="o">${esc(s.j.name)}</div>`); misPanels(null); }
  else misMsg(`<div class="e">${esc(s.j.error || '저장 실패')}</div>`);
}

async function misUpload() {
  if (MIS.busy || pb.on || D().armed || !MIS.items.length) return;
  MIS.busy = true; misUpState(); misMsg('');
  try {
    const c = await misCheck();
    if (!c || MIS.errors.length) return;
    const txt = `항목 ${MIS.items.length} · 링크 ${MIS.link || '—'}` + (MIS.warnings.length ? `\n경고\n${MIS.warnings.join('\n')}` : '');
    if (!await askConfirm(`업로드\n${txt}`) || pb.on || D().armed) return;
    const r = await misApi('/api/mission/upload', { items: MIS.items, name: MIS.name, default_alt: MIS.defAlt });
    if (r.status === 403) { btnFail('misUp'); return; }
    if (r.status === 409) { misMsg(`<div class="e">${r.j.error === 'busy' ? '다른 작업 중' : '시동 중'}</div>`); return; }
    // 미확인 — 응답이 끊겨 새 미션이 들어갔는지 모른다. 「이전 미션 그대로」로 읽히면 안 된다
    if (!r.j.ok && r.j.unverified) {
      misMsg(`<div class="e">업로드 미확인 · FC 미션 다시 읽기</div><div class="e">${esc(r.j.error || '')}</div>` +
        (r.j.diffs || []).map((d) => `<div class="e">${esc(typeof d === 'string' ? d : JSON.stringify(d))}</div>`).join(''));
      return;
    }
    if (!r.j.ok) { misMsg(`<div class="e">${esc(r.j.error || '업로드 실패')} · FC 미션 이전 그대로</div>`); return; }
    const push = { pending: '푸시 대기', done: '푸시 완료', failed: '푸시 실패' }[r.j.push] || '';
    const diffs = r.j.diffs || [];
    misMsg(`<div class="${r.j.readback_ok ? 'o' : 'e'}">${r.j.readback_ok ? '되읽기 일치' : `되읽기 불일치 ${diffs.length}`}</div>` +
      diffs.map((d) => `<div class="e">${esc(typeof d === 'string' ? d : JSON.stringify(d))}</div>`).join('') +
      `<div>이전 ${r.j.prev_count ?? '—'} → 이후 ${MIS.items.length}${r.j.commit ? ` · 커밋 ${esc(r.j.commit)}` : ''}${push ? ` · ${push}` : ''}</div>`);
  } finally { MIS.busy = false; misUpState(); }
}

// 응답을 기다린 뒤 다음을 건다 — setInterval 처럼 느린 요청(systemctl·timeout)이 겹쳐 쌓이지 않게
async function linkLoop() { if (!idle()) try { await linkPoll(); } catch { /* 다음 주기 */ } setTimeout(linkLoop, 2000); }
async function appLoop() { if (!idle()) try { await appPoll(); } catch { /* 다음 주기 */ } setTimeout(appLoop, REMOTE ? 2000 : 1000); }
if (REMOTE) document.addEventListener('visibilitychange', () => { if (!document.hidden && !pb.on) pollLive(); });
async function linkPoll() {
  try {
    const r = await misApi('/api/linkctl');
    if (r.status === 200 && r.j.mode) Object.assign(LINK, r.j); else LINK.active = null;
  } catch { LINK.active = null; }
  appRender();
}

async function appPoll() {
  const n = APP_ST.n++;
  if (n % 3 === 0) {
    try { const r = await misApi('/api/share'); if (typeof r.j.on === 'boolean') APP_ST.share = r.j.on; } catch { /* 다음 주기 */ }
    try { APP_ST.push = (await misApi('/api/push')).j.pending || 0; } catch { /* 다음 주기 */ }
  }
  try { const r = await misApi('/api/links'); APP_ST.links = Array.isArray(r.j.links) ? r.j.links : null; APP_ST.piBat = r.j.pi_bat || null; } catch { APP_ST.links = null; APP_ST.piBat = null; }
  appRender();
}

function rtlReset() { const b = $('rtlBtn'); clearTimeout(b._t); b.disabled = false; b.classList.remove('arm'); b.textContent = 'RTL'; }

function appRender() {
  if (!appOn) return;
  $('shareSt').classList.toggle('on', APP_ST.share);
  $('pushSt').hidden = !(APP_ST.push > 0);
  txt('pushN', String(APP_ST.push));
  if (LINK.active) APP_ST.seen = true;
  // 한 번 붙었다가 끊긴 때만. 전부 끊김 > ELRS(수동 조종 불가 — RTL 버튼) > LTE. USB 는 지상용이라 안 본다
  const up = (k) => !!(LINK.links && LINK.links[k] && LINK.links[k].up);
  for (const k of ['LTE', 'ELRS']) if (up(k)) APP_ST.seenK[k] = true;
  const lost = SIM.on ? '' : APP_ST.seen && !LINK.active ? 'LINK LOST'
    : LINK.active && LINK.links && APP_ST.seenK.ELRS && !up('ELRS') ? 'ELRS LOST'
    : LINK.active && LINK.links && APP_ST.seenK.LTE && !up('LTE') ? 'LTE LOST' : '';
  const rtl = lost && lost !== 'LTE LOST';
  if (!rtl && !$('rtlBtn').hidden) rtlReset();
  $('rtlBtn').hidden = !rtl || REMOTE;   // 🔴 RTL 은 rim3 앱만 — 원격(ku·gram·sw)은 뷰어
  txt('lostT', lost);
  $('lost').hidden = !lost;
  camShow();
  pitotRender();
  $('linkSt').classList.toggle('off', !LINK.active);
  // 살아 있는 링크마다 이름 + 막대 5칸 (2칸 주황, 1칸 빨강)
  html('linkBars', (APP_ST.links || []).map((l) =>
    `<span class="lk${l.q <= 2 ? ' q' + l.q : ''}">${esc(l.kind)}<span class="sig">${[1, 2, 3, 4, 5].map((i) => `<i${i <= l.q ? ' class="on"' : ''}></i>`).join('')}</span></span>`).join(''));
  for (const a of $('linkMenu').children) { a.classList.toggle('on', a.dataset.m === LINK.mode); a.lastChild.textContent = a.dataset.m === LINK.mode ? '✓' : ''; }
  const pb = APP_ST.piBat;   // Pi5 배터리 — 충전 파랑, 30% 이하 빨강, 40% 이하 노랑
  $('piBat').hidden = !pb;
  if (pb) { txt('piBat', pb.pct + '%'); $('piBat').className = 'st num' + (pb.chg ? ' chg' : pb.pct <= 30 ? ' bad' : pb.pct <= 40 ? ' warn' : ''); }
  misUpState();
}
if (APP) appInit(); else webCamInit();
// 🔴 지상국 하트비트의 근거 — 이 줄까지 모듈이 끝까지 돌았을 때만 1초마다 알린다 (preload 가 받아 main → 백엔드).
//    모듈이 불러오다 죽으면(깨진 화면) 신호가 없어 하트비트가 멈추고, FC 는 10초 뒤 데이터링크 failsafe 를 건다.
if (APP) setInterval(() => window.dispatchEvent(new Event('shadex-tick')), 1000);
