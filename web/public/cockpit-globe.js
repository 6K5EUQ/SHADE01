// ── 3D 위성 뷰 (브이월드 + CesiumJS) ──────────────────────────────────
// 콕핏의 4번째 뷰. cockpit.js 에서 3D 뷰를 처음 열 때만 import 된다 — 안 열면 안 돈다.
// 이 파일 하나와 cockpit.* 의 `[globe]` 표시 훅만 지우면 깨끗이 제거된다.
//
// 지도·지형: 브이월드 위성 WMTS(타일) + 표준 3D Tiles 건물(TG9ENA). 둘 다 브라우저가
//   api.vworld.kr / cdn.vworld.kr 에서 직접 스트리밍한다 — 서버에 저장·캐시하지 않는다(약관).
// Cesium 은 cdnjs 에서 로드한다(저장소에 넣지 않음). 3D 뷰는 인터넷이 있을 때만 쓰는 뷰다.

const CESIUM_VER = '1.146.0';
const CESIUM_BASE = `https://cdnjs.cloudflare.com/ajax/libs/cesium/${CESIUM_VER}/`;
const VW_SAT = (key) => `https://api.vworld.kr/req/wmts/1.0.0/${key}/Satellite/{z}/{y}/{x}.jpeg`;
const VW_BUILDINGS = 'https://cdn.vworld.kr/TDServer/services/map4/TG9ENA.json';
// 높이는 전부 해발(m)을 그대로 쓴다 — 브이월드 건물 바닥이 해발 기준이다(창원 타일 135개, DEM 과 중앙값 −4 m).
// 지오이드 보정을 더하면 기체·미션이 건물보다 25 m 높게 그려진다.

// 바닥 지형 — 우리 DEM(Copernicus 30 m, /terrain/dem.*). 격자 밖은 해수면(0).
async function loadDem() {
  const [m, b] = await Promise.all([fetch('/terrain/dem.json').then((r) => r.json()), fetch('/terrain/dem.bin').then((r) => r.arrayBuffer())]);
  const h = new Int16Array(b);
  return (lat, lon) => {
    const y = (m.lat0 - lat) / m.step, x = (lon - m.lon0) / m.step;
    if (!(y >= 0 && x >= 0 && y <= m.rows - 1 && x <= m.cols - 1)) return 0;
    const r = Math.min(Math.floor(y), m.rows - 2), c = Math.min(Math.floor(x), m.cols - 2), fy = y - r, fx = x - c, n = m.cols, i = r * n + c;
    return ((h[i] * (1 - fx) + h[i + 1] * fx) * (1 - fy) + (h[i + n] * (1 - fx) + h[i + n + 1] * fx) * fy) * m.scale;
  };
}
function demTerrain(C, at) {
  const W = 33, ts = new C.GeographicTilingScheme();
  return new C.CustomHeightmapTerrainProvider({
    width: W, height: W, tilingScheme: ts,
    callback: (x, y, lv) => {
      const r = ts.tileXYToRectangle(x, y, lv), out = new Float32Array(W * W);
      for (let j = 0; j < W; j++) {
        const lat = C.Math.toDegrees(r.north - (r.north - r.south) * j / (W - 1));
        for (let i = 0; i < W; i++) out[j * W + i] = at(lat, C.Math.toDegrees(r.west + (r.east - r.west) * i / (W - 1)));
      }
      return out;
    },
  });
}

let loadingCesium = null;
function loadCesium() {
  if (window.Cesium) return Promise.resolve();
  if (loadingCesium) return loadingCesium;
  window.CESIUM_BASE_URL = CESIUM_BASE;   // Workers/Assets 를 cdnjs 같은 폴더에서 받게
  loadingCesium = new Promise((res, rej) => {
    const css = document.createElement('link');
    css.rel = 'stylesheet'; css.href = `${CESIUM_BASE}Widgets/widgets.css`;
    document.head.append(css);
    const s = document.createElement('script');
    s.src = `${CESIUM_BASE}Cesium.js`;
    s.onload = res; s.onerror = () => rej(new Error('Cesium 로드 실패'));
    document.head.append(s);
  });
  return loadingCesium;
}

// cockpit.js 가 부른다. 컨테이너와 옵션(key, modelUrl)을 받아 뷰 하나를 만들어 돌려준다.
export async function createGlobe(container, opt) {
  const [at] = await Promise.all([loadDem().catch(() => null), loadCesium()]);
  const C = window.Cesium;
  const KEY = opt.key;

  const viewer = new C.Viewer(container, {
    baseLayer: new C.ImageryLayer(new C.UrlTemplateImageryProvider({
      url: VW_SAT(KEY), maximumLevel: 19, credit: '브이월드(국토교통부)',
    })),
    terrainProvider: at ? demTerrain(C, at) : new C.EllipsoidTerrainProvider(),   // DEM 을 못 받으면 평면
    baseLayerPicker: false, geocoder: false, homeButton: false, sceneModePicker: false,
    navigationHelpButton: false, animation: false, timeline: false, fullscreenButton: false,
    selectionIndicator: false, infoBox: false, vrButton: false,
    requestRenderMode: true, maximumRenderTimeChange: Infinity,
  });
  // 가볍게 — 하늘·안개·태양 끔
  const sc = viewer.scene;
  sc.skyBox.show = false; sc.sun.show = false; sc.moon.show = false;
  sc.skyAtmosphere.show = false; sc.fog.enabled = false; sc.globe.showGroundAtmosphere = false;
  sc.globe.maximumScreenSpaceError = 3;
  sc.backgroundColor = C.Color.fromCssColorString('#0b0d12');
  viewer.resolutionScale = Math.min(window.devicePixelRatio || 1, 1);

  // 브이월드 3D 건물 — 표준 3D Tiles. 버전 0.0 이라 Cesium 이 거부하면 건물만 빠지고 나머진 돈다.
  C.Cesium3DTileset.fromUrl(VW_BUILDINGS, { maximumScreenSpaceError: 16 })
    .then((ts) => { sc.primitives.add(ts); sc.requestRender(); })
    .catch((e) => console.warn('[globe] 브이월드 3D건물 로드 실패 — 영상·지형만:', e));

  // 기체·홈·항적·미션 엔티티 (위치는 render() 마다 직접 대입)
  const ac = viewer.entities.add({
    show: false,
    model: { uri: opt.modelUrl, minimumPixelSize: 48, maximumScale: 300 },
  });
  const home = viewer.entities.add({
    show: false,
    point: { pixelSize: 10, color: C.Color.WHITE, outlineColor: C.Color.fromCssColorString('#3e6ae1'), outlineWidth: 2 },
  });
  let trkPts = [];
  viewer.entities.add({
    polyline: { positions: new C.CallbackProperty(() => trkPts, false), width: 3,
      material: C.Color.fromCssColorString('#8fb0ff'), arcType: C.ArcType.NONE },
  });
  const misG = new C.CustomDataSource('mission');
  viewer.dataSources.add(misG);

  // 첫 시점 — 비행장(server.js ADSB_LAT/LON). 라이브 좌표가 오면 기체로 카메라를 넘긴다.
  viewer.camera.setView({
    destination: C.Cartesian3.fromDegrees(128.5538, 35.1811, 1800),
    orientation: { heading: 0, pitch: C.Math.toRadians(-55), roll: 0 },
  });

  let active = false, placed = false;

  function render(s) {
    if (!active) return;
    // 기체
    if (s.ac) {
      const pos = C.Cartesian3.fromDegrees(s.ac.lon, s.ac.lat, s.ac.h);
      ac.position = pos;
      ac.orientation = C.Transforms.headingPitchRollQuaternion(pos,
        new C.HeadingPitchRoll(C.Math.toRadians(s.ac.heading), C.Math.toRadians(s.ac.pitch), C.Math.toRadians(s.ac.roll)));
      ac.show = true;
      if (!placed) { placed = true; viewer.trackedEntity = ac; }   // 첫 좌표에 카메라를 기체에 건다
    } else {
      ac.show = false;
    }
    // 홈
    if (s.home) { home.position = C.Cartesian3.fromDegrees(s.home.lon, s.home.lat, s.home.h); home.show = true; }
    else home.show = false;
    // 항적
    trkPts = s.track.map((p) => C.Cartesian3.fromDegrees(p[0], p[1], p[2]));
    // 미션 — 점·번호 + 경유선
    misG.entities.removeAll();
    const line = [];
    for (const m of s.mission) {
      if (m.h == null) continue;
      const p = C.Cartesian3.fromDegrees(m.lon, m.lat, m.h);
      line.push(p);
      misG.entities.add({ position: p,
        point: { pixelSize: 7, color: C.Color.fromCssColorString('#ffcf4d'), outlineColor: C.Color.BLACK, outlineWidth: 1 },
        label: { text: String(m.seq), font: '12px sans-serif', fillColor: C.Color.WHITE,
          pixelOffset: new C.Cartesian2(0, -14), style: C.LabelStyle.FILL_AND_OUTLINE, outlineWidth: 2, outlineColor: C.Color.BLACK } });
    }
    if (line.length > 1) misG.entities.add({ polyline: { positions: line, width: 2,
      material: C.Color.fromCssColorString('#ffcf4d'), arcType: C.ArcType.NONE } });
    sc.requestRender();
  }

  function setActive(on) {
    active = on;
    if (on) { viewer.resize(); sc.requestRender(); }
  }

  function destroy() { try { viewer.destroy(); } catch {} }

  return { render, setActive, destroy };
}
