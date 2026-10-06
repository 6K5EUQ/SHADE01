// ELRS 2.4GHz 수동 탐지 화면 — /api/uav-detect/state 를 폴링해 그린다.
// 묶음 = rim3 의 캡처 1회 {seq, t0(epoch s), dur(s), uid(0~1), pkts:[[ms, ch, snr, cfo]]}.

const POLL_MS = 1000;
const MAP_S = 30;          // 홉 지도 폭
const TILE_S = 10;         // 수치 칸이 모으는 폭
const F0 = 2400.4, NCH = 80;

const $ = id => document.getElementById(id);
let batches = [], seq = 0, st = null, skew = 0, busy = false;
// 측정값 유지: 다음 묶음이 올 때까지 마지막 telem/해독을 계속 보여준다.
let heldTelem = {}, heldSeq = 0, heldDecode = null;

// 켜고 끄기는 라이브 push 와 같은 키로 막는다. 처음 누를 때 한 번 묻고
// sessionStorage 에 둔다 (라이브 화면의 pin 과 같은 방식).
function liveKey() {
  let k = '';
  try { k = sessionStorage.getItem('live_key') || ''; } catch {}
  if (!k) {
    k = prompt('탐지 키') || '';
    if (k) { try { sessionStorage.setItem('live_key', k); } catch {} }
  }
  return k;
}

async function setRun(on) {
  const k = liveKey();
  if (!k) return;
  busy = true; power();
  try {
    const r = await fetch(`/api/uav-detect/run?run=${on ? 1 : 0}`, {
      method: 'POST', headers: { 'X-Live-Key': k },
    });
    if (r.status === 403) { try { sessionStorage.removeItem('live_key'); } catch {} alert('키가 맞지 않는다'); }
  } catch {}
  busy = false;
  poll();
}

async function poll() {
  try {
    const r = await fetch(`/api/uav-detect/state?since=${seq}`, { cache: 'no-store' });
    st = await r.json();
    if (st.seq < seq) batches = [];            // 서버 재시작
    skew = st.now - Date.now() / 1000;
    for (const b of st.batches) batches.push(b);
    seq = st.seq;
    const cut = st.now - 60;
    batches = batches.filter(b => b.t0 > cut);
  } catch { st = null; }
  draw();
}

function power() {
  const b = $('power');
  const on = !!(st && st.run);
  b.disabled = busy;
  b.classList.toggle('on', on);
  b.textContent = busy ? '…' : on ? '탐지 중지' : '탐지';
}

function fmtTime(s) {
  const d = new Date(s * 1000), z = n => String(n).padStart(2, '0');
  return `${z(d.getHours())}:${z(d.getMinutes())}:${z(d.getSeconds())}`;
}

function tiles(now) {
  const rec = batches.filter(b => b.t0 > now - TILE_S);
  const pk = rec.flatMap(b => b.pkts);
  const dur = rec.reduce((a, b) => a + b.dur, 0);
  const uids = rec.filter(b => b.uid != null && b.pkts.length >= 8);
  const snr = pk.map(p => p[2]).sort((a, b) => a - b);
  const set = (id, v) => { $(id).firstChild.nodeValue = v; };
  set('vRate', dur && pk.length ? Math.round(pk.length / dur) : '—');
  set('vCh', pk.length ? new Set(pk.map(p => p[1])).size : '—');
  set('vUid', uids.length ? Math.round(100 * uids.reduce((a, b) => a + b.uid * b.pkts.length, 0)
                                         / uids.reduce((a, b) => a + b.pkts.length, 0)) : '—');
  set('vSnr', snr.length ? Math.round(20 * Math.log10(snr[snr.length >> 1])) : '—');
}

function status(now) {
  const dot = $('dot'), s = $('state');
  dot.className = 'ud-dot'; s.className = 'ud-state';
  if (!st) { s.classList.add('warn'); s.textContent = '서버 끊김'; return; }
  if (!st.run) { s.textContent = '꺼짐'; return; }   // 탐지가 꺼져 있다
  if (st.sdr) { dot.classList.add('warn'); s.classList.add('warn'); s.textContent = 'SDR 오류'; return; }
  if (!st.capturing && !batches.length) { s.textContent = '시작 중…'; return; }
  const last = [...batches].reverse().find(b => b.pkts.length);
  const lastB = batches[batches.length - 1];
  if (last && lastB && last.seq === lastB.seq) {
    dot.classList.add('on');
    s.textContent = fmtTime(last.t0 + last.pkts[last.pkts.length - 1][0] / 1000);
  } else {
    s.textContent = last ? `미탐지 · ${fmtTime(last.t0)}` : '미탐지';
  }
}

// 식별 패널 — 탐지된 링크가 무엇인지. 패킷이 있어야 띄운다.
function ident(now) {
  const dl = $('idlist');
  const rec = batches.filter(b => b.t0 > now - TILE_S);
  const pk = rec.flatMap(b => b.pkts);
  const uids = rec.filter(b => b.uid != null && b.pkts.length >= 8);
  const uidPct = uids.length
    ? Math.round(100 * uids.reduce((a, b) => a + b.uid * b.pkts.length, 0)
                      / uids.reduce((a, b) => a + b.pkts.length, 0)) : null;
  if (!pk.length) { dl.innerHTML = '<dd style="grid-column:1/3;color:var(--dim)">신호 없음</dd>'; return; }
  // UID 일치가 높으면 우리 바인드로 본다 (rim3 가 이 UID 홉 순서로 계산).
  const known = uidPct != null && uidPct >= 80;
  const rows = [
    ['프로토콜', 'ExpressLRS 2.4GHz', ''],
    ['레이트', '333Hz Full · SF5', ''],
    ['대역폭', '812.5 kHz', ''],
    ['코딩', 'CR LI 4/8 · OTA8', ''],
    ['홉', `80채널 · ${new Set(pk.map(p => p[1])).size}개 관측`, ''],
    ['UID 일치', known ? `${uidPct}% · 등록 기체` : uidPct != null ? `${uidPct}%` : '—',
      known ? 'ok' : uidPct != null ? 'warn' : ''],
  ];
  dl.innerHTML = rows.map(([k, v, cls]) =>
    `<dt>${k}</dt><dd class="${cls}">${v}</dd>`).join('');
}

// MAVLink msgid -> 이름 (common.xml). 모르는 id 는 재조립 오정렬 잔여라 숨긴다.
const MAV_NAMES = {
  0: '하트비트', 1: '시스템 상태', 24: 'GPS', 30: '자세', 33: '위치',
  36: '서보 출력', 42: '미션', 65: 'RC 채널', 74: 'HUD', 141: '고도',
  147: '배터리', 230: '추정기 상태', 241: '진동', 245: '확장 상태', 253: '텍스트',
};
// 전시할 telem 값: 키 -> [이름, 단위, 소수]
const TELEM_FIELDS = {
  volt: ['배터리', ' V', 2], cur: ['전류', ' A', 1],
  roll: ['롤', '°', 1], pitch: ['피치', '°', 1], yaw: ['요', '°', 1],
  asp: ['대기속도', ' m/s', 1], gsp: ['대지속도', ' m/s', 1],
  alt: ['고도', ' m', 1], climb: ['상승률', ' m/s', 1],
  lat: ['위도', '', 6], lon: ['경도', '', 6],
};

// 해독 패널 — CR_LI 로 바이트까지 푼 결과. 최근 10초를 합친다.
function decode(now) {
  const box = $('decode'), tl = $('telemlist'), ml = $('mavlist');
  const rec = batches.filter(b => b.t0 > now - TILE_S);
  let crcN = rec.reduce((a, b) => a + (b.crc_n || 0), 0);
  let crcOk = rec.reduce((a, b) => a + (b.crc_ok || 0), 0);
  let mav = {};
  for (const b of rec) for (const [k, v] of Object.entries(b.mav || {})) mav[k] = (mav[k] || 0) + v;
  // telem 은 필드별 마지막값을 유지한다 — 다음 값이 올 때까지 계속 보여준다.
  if (!batches.length) { heldTelem = {}; heldDecode = null; heldSeq = 0; }
  for (const b of batches) if (b.seq > heldSeq) Object.assign(heldTelem, b.telem || {});
  if (batches.length) heldSeq = batches[batches.length - 1].seq;
  if (crcN) heldDecode = { crcN, crcOk, mav };          // 새 묶음이 오면 갱신
  else if (heldDecode) ({ crcN, crcOk, mav } = heldDecode);  // 공백이면 마지막값 유지
  const telem = heldTelem;

  if (!crcN) { box.hidden = true; return; }
  box.hidden = false;
  box.querySelector('h2').innerHTML =
    `해독 — MAVLink <span class="ud-crc">CRC ${Math.round(100 * crcOk / crcN)}%</span>`;

  const tr = [];
  for (const [k, [name, unit, dp]] of Object.entries(TELEM_FIELDS)) {
    if (!(k in telem)) continue;
    let v = telem[k];
    if ('roll pitch yaw'.includes(k)) v = v * 180 / Math.PI;   // rad -> °
    tr.push(`<dt>${name}</dt><dd>${v.toFixed(dp)}${unit}</dd>`);
  }
  tl.innerHTML = tr.join('');

  const named = Object.entries(mav).filter(([k]) => MAV_NAMES[k])
    .sort((a, b) => b[1] - a[1]);
  ml.innerHTML = named.length
    ? named.map(([k, n]) => `<li>${MAV_NAMES[k]}<span>${n}</span></li>`).join('')
    : '<li><span>식별된 메시지 없음</span></li>';
}

function map(now) {
  const cv = $('map'), dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== W * dpr || cv.height !== H * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const css = getComputedStyle(document.documentElement);
  const L = 64, R = 12, T = 8, B = 24, pw = W - L - R, ph = H - T - B;
  const x = t => L + pw * (1 - (now - t) / MAP_S);
  const y = ch => T + ph * (1 - (ch + 0.5) / NCH);

  g.font = '12px ' + css.getPropertyValue('--mono');
  g.fillStyle = css.getPropertyValue('--dim');
  g.strokeStyle = css.getPropertyValue('--border');
  g.lineWidth = 1;
  g.textAlign = 'right'; g.textBaseline = 'middle';
  for (const f of [2400, 2420, 2440, 2460, 2480]) {
    const yy = T + ph * (1 - (f - F0 + 0.5) / NCH);
    g.beginPath(); g.moveTo(L, yy); g.lineTo(W - R, yy); g.stroke();
    g.fillText(f + ' MHz', L - 6, yy);
  }
  g.textAlign = 'center'; g.textBaseline = 'top';
  for (let s = 0; s <= MAP_S; s += pw < 400 ? 10 : 5) g.fillText(s ? `-${s}s` : '0', x(now - s), H - B + 6);

  g.save();
  g.beginPath(); g.rect(L, T, pw, ph); g.clip();
  g.fillStyle = 'rgba(88,166,255,0.07)';
  for (const b of batches) g.fillRect(x(b.t0), T, x(b.t0 + b.dur) - x(b.t0), ph);
  g.fillStyle = css.getPropertyValue('--ok');
  const d = pw < 400 ? 2 : 3;
  for (const b of batches) {
    for (const p of b.pkts) g.fillRect(x(b.t0 + p[0] / 1000) - d / 2, y(p[1]) - d / 2, d, d);
  }
  g.restore();
}

function draw() {
  const now = Date.now() / 1000 + skew;
  status(now); power(); tiles(now); ident(now); decode(now); map(now);
}

$('power').addEventListener('click', () => setRun(!(st && st.run)));

poll();
setInterval(poll, POLL_MS);
setInterval(draw, 200);
addEventListener('resize', draw);
