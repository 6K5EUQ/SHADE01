// 미션 사전 검토 — 미션을 연습 탭과 같은 가상 기체(web/public/sim.js)로 미리 날려 본다. FC 에는 아무것도 보내지 않는다.
//
//   node tools/simcheck/mission.mjs <mission.plan | fc_mission.json> [옵션]
//     --wind 3,270      평균풍 m/s, 불어오는 방향° (기본 0)
//     --gust 1          돌풍 표준편차 m/s (기본 0.8 × 평균풍 / 2, 최소 0.3)
//     --runs 20         돌풍을 바꿔 가며 몇 번 (기본 10)
//     --battery 23.4V | 80%   시작 배터리 (기본 만충)
//     --params FILE     FC 파라미터 스냅샷 (기본 params/ 의 최신 post 스냅샷)
//     --aspd-k 1.05 --dpres 10   피토 오차 (실제/교정 대기속도 배율, 차압 영점 Pa) — 11/20·11/23 은 1.00~1.11, −40~+17 Pa
//     --json            결과를 JSON 으로
//
// 판정은 FC 의 문턱값(VT_QC_*, VT_FW_MIN_ALT, FW_AIRSPD_STALL …)과의 여유로 낸다. 고정익 자동 비행(84/85·경유·선회)은
// 아직 실비행 로그로 검증하지 못했다 — 쿼드 미션(11/17 6편)과 수동 고정익(11/20·11/23 6편)만 맞춰 봤다.
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
const here = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(here, '../..');
const M = await import(path.join(ROOT, 'web/public/sim.js'));

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const flag = (k) => args.includes(k);
if (!args[0] || args[0].startsWith('--')) { console.error('usage: node tools/simcheck/mission.mjs <mission.plan|fc_mission.json> [--wind M,DIR] [--runs N] ...'); process.exit(2); }

// ── 파라미터 ──
function readParams(f) {
  const fc = {};
  for (const l of fs.readFileSync(f, 'utf8').split('\n')) { const x = l.trim().split(/\s+/); if (x.length >= 4 && !l.startsWith('#') && Number.isFinite(+x[3])) fc[x[2]] = +x[3]; }
  return fc;
}
const pfile = opt('--params', null) || (() => {
  const d = path.join(ROOT, 'params');
  return path.join(d, fs.readdirSync(d).filter((n) => n.startsWith('px4_params_') && n.endsWith('.params') && !n.includes('-pre-')).sort().pop());
})();
const fc = readParams(pfile);
if (opt('--aspd-k')) fc.SIM_ASPD_K = +opt('--aspd-k');
if (opt('--dpres')) fc.SIM_DPRES_ERR = +opt('--dpres');
M.applyParams(fc);

// ── 미션 ──
const raw = JSON.parse(fs.readFileSync(args[0], 'utf8'));
let items, home;
if (raw.mission) {   // QGC .plan
  home = raw.mission.plannedHomePosition;
  items = raw.mission.items.filter((x) => x.type === 'SimpleItem').map((x) => ({ cmd: x.command, lat: x.params[4], lon: x.params[5], alt: x.params[6], params: x.params.slice(0, 4).map((v) => v ?? 0) }));
} else if (raw.items) {   // SHADEX 가 FC 에서 읽은 미션: [lat, lon, seq, cmd, alt, frame]
  items = raw.items.map(([lat, lon, , cmd, alt]) => ({ cmd, lat, lon, alt, params: [0, 0, 0, 0] }));
  const t = items.find((x) => x.lat || x.lon); home = [t.lat, t.lon, 0];
} else throw new Error('미션 형식을 모른다');
M.SIM_HOME.lat = home[0]; M.SIM_HOME.lon = home[1]; M.SIM_HOME.amsl = home[2] || 0;

const [wm, wd] = (opt('--wind', '0,0')).split(',').map(Number);
const gust = opt('--gust', null) != null ? +opt('--gust') : Math.max(0.3, 0.4 * wm);
const runs = +opt('--runs', 10);
const batt = opt('--battery', null);

// ── 조종기 — 스틱 가운데, 스로틀 아래, 모드 스위치 = MISSION 칸, 천이·킬 꺼짐 ──
const slotPwm = (n) => Math.round(1500 + ((n - 1) / 5 * 2 - 1) * 500);   // rc_update.cpp 6칸의 가운데
const misSlot = [1, 2, 3, 4, 5, 6].find((i) => fc[`COM_FLTMODE${i}`] === 3);
if (!misSlot) throw new Error('COM_FLTMODE* 에 MISSION(3) 칸이 없다');
const base = Array(16).fill(1500);
const ch = (armUp) => {
  const c = base.slice();
  c[fc.RC_MAP_THROTTLE - 1] = fc[`RC${fc.RC_MAP_THROTTLE}_MIN`] ?? 989;
  c[fc.RC_MAP_ARM_SW - 1] = armUp ? 2011 : 988;
  c[fc.RC_MAP_FLTMODE - 1] = slotPwm(misSlot);
  c[fc.RC_MAP_TRANS_SW - 1] = 988;
  if (fc.RC_MAP_KILL_SW) c[fc.RC_MAP_KILL_SW - 1] = 988;
  return c;
};

function fly() {
  M.WIND.mean = wm; M.WIND.dir = wd; M.WIND.gust = gust;
  const sim = M.createSim(), s = sim.s, dt = 0.02;
  s.wDir = wd;
  if (batt) {
    const soc = batt.endsWith('%') ? parseFloat(batt) / 100 : (parseFloat(batt) / fc.BAT1_N_CELLS - 3.6) / 0.6;
    s.mah = fc.BAT1_CAPACITY * (1 - Math.min(1, Math.max(0, soc)));
  }
  const mah0 = s.mah;
  for (let i = 0; i < 50; i++) sim.step(dt, ch(false), items);
  const r = { t: 0, ok: false, events: [], minFwAlt: Infinity, trLoss: 0, maxPitch: 0, maxRoll: 0, minIas: Infinity, descent: 0, maxDist: 0, minVolt: Infinity, maxAlt: 0 };
  let trStart = null, trEnd = null, armedOnce = false;
  for (let t = 0; t < 1800; t += dt) {
    sim.step(dt, ch(true), items);
    const d = sim.state();
    r.t = t;
    if (s.armed) armedOnce = true;
    if (s.vtol === 'TRANSITION_TO_FW') { if (trStart == null) trStart = s.trH0; trEnd = t; }
    if (trStart != null && (s.vtol === 'TRANSITION_TO_FW' || (s.vtol === 'FW' && t - trEnd < 5))) r.trLoss = Math.max(r.trLoss, trStart - s.h);
    if (s.vtol === 'MC') trStart = null;
    if (s.vtol !== 'MC' && s.armed) {
      r.minFwAlt = Math.min(r.minFwAlt, s.h); r.maxPitch = Math.max(r.maxPitch, Math.abs(s.pitch)); r.maxRoll = Math.max(r.maxRoll, Math.abs(s.roll));
    }
    if (s.vtol === 'FW' && s.armed) { r.minIas = Math.min(r.minIas, s.ias); if (s.qcRef != null) r.descent = Math.max(r.descent, s.qcRef - s.h); }
    if (!s.landed) { r.maxDist = Math.max(r.maxDist, Math.hypot(s.n, s.e)); r.maxAlt = Math.max(r.maxAlt, s.h); r.minVolt = Math.min(r.minVolt, d.volt); }
    if (armedOnce && !s.armed) { r.ok = true; break; }
  }
  r.events = s.msgs.map((m) => m.text).filter((x) => /Quadchute|Failsafe|timeout|denied|impact|took over/i.test(x));
  r.mah = s.mah - mah0; r.pct = Math.max(0, 100 * (1 - s.mah / fc.BAT1_CAPACITY)); r.land = Math.hypot(s.n, s.e);
  const last = [...items].reverse().find((x) => x.cmd === 21 || x.cmd === 85);
  if (last) { const cosL = Math.cos(home[0] * Math.PI / 180); r.landErr = Math.hypot((last.lat - home[0]) * 111320 - s.n, (last.lon - home[1]) * 111320 * cosL - s.e); }
  return r;
}

const R = Array.from({ length: runs }, fly);
const q = (k, f = (a) => a) => { const v = R.map((r) => r[k]).filter(Number.isFinite).sort((a, b) => a - b); return v.length ? { med: f(v[Math.floor(v.length / 2)]), worst: v } : null; };
const worstMax = (k) => Math.max(...R.map((r) => r[k]).filter(Number.isFinite));
const worstMin = (k) => Math.min(...R.map((r) => r[k]).filter(Number.isFinite));
const fwUsed = R.some((r) => Number.isFinite(r.minFwAlt));
const lim = { QC_T: fc.VT_QC_T_ALT_LOSS, QC: fc.VT_QC_ALT_LOSS, MINALT: fc.VT_FW_MIN_ALT, QCP: fc.VT_FW_QC_P, QCR: fc.VT_FW_QC_R, STALL: fc.FW_AIRSPD_STALL, MIN: fc.FW_AIRSPD_MIN };
const checks = [];
const add = (name, val, limit, ok, unit = 'm') => checks.push({ name, val, limit, ok, unit });
add('완료', `${R.filter((r) => r.ok && !r.events.some((e) => /Quadchute|Failsafe/.test(e))).length}/${runs}`, '', R.every((r) => r.ok && !r.events.some((e) => /Quadchute|Failsafe/.test(e))), '');
if (fwUsed) {
  add('천이 고도 손실 (최악)', worstMax('trLoss').toFixed(1), `VT_QC_T_ALT_LOSS ${lim.QC_T}`, worstMax('trLoss') < 0.75 * lim.QC_T);
  add('고정익 최저 고도 (최악)', worstMin('minFwAlt').toFixed(1), `VT_FW_MIN_ALT ${lim.MINALT}`, worstMin('minFwAlt') > lim.MINALT + 5);
  add('고정익 고도 손실 (최악)', worstMax('descent').toFixed(1), `VT_QC_ALT_LOSS ${lim.QC}`, worstMax('descent') < 0.75 * lim.QC);
  add('피치 (최악)', worstMax('maxPitch').toFixed(1), `VT_FW_QC_P ${lim.QCP}`, worstMax('maxPitch') < 0.8 * lim.QCP, '°');
  add('롤 (최악)', worstMax('maxRoll').toFixed(1), `VT_FW_QC_R ${lim.QCR}`, worstMax('maxRoll') < 0.8 * lim.QCR, '°');
  add('최저 대기속도 (최악)', worstMin('minIas').toFixed(1), `실속 ${lim.STALL} · 최소 ${lim.MIN}`, worstMin('minIas') > lim.MIN - 1, 'm/s');
}
add('배터리 사용 (최악)', Math.round(worstMax('mah')), `남은 ${worstMin('pct').toFixed(0)} %`, worstMin('pct') > 30, 'mAh');
add('최저 전압 (최악)', worstMin('minVolt').toFixed(2), '21.0 V', worstMin('minVolt') > 21.0, 'V');
if (R[0].landErr != null) add('착륙점 오차 (최악)', worstMax('landErr').toFixed(1), '', worstMax('landErr') < 5);
const out = { mission: path.basename(args[0]), params: path.basename(pfile), wind: { mean: wm, from: wd, gust }, runs, time_s: q('t', Math.round)?.med, max_dist_m: Math.round(worstMax('maxDist')), max_alt_m: +worstMax('maxAlt').toFixed(1), checks, events: [...new Set(R.flatMap((r) => r.events))] };
if (flag('--json')) { console.log(JSON.stringify(out, null, 1)); process.exit(0); }
console.log(`미션 ${out.mission} · 파라미터 ${out.params} · 바람 ${wm} m/s (${wd}°에서) 돌풍 ${gust.toFixed(1)} · ${runs}회`);
console.log(`비행 ${out.time_s} s · 최대 거리 ${out.max_dist_m} m · 최고 고도 ${out.max_alt_m} m`);
for (const c of checks) console.log(`${c.ok ? '  ' : '✗ '}${c.name.padEnd(16)} ${String(c.val).padStart(7)} ${c.unit.padEnd(4)} ${c.limit}`);
if (out.events.length) console.log('메시지: ' + out.events.join(' | '));
process.exit(checks.every((c) => c.ok) ? 0 : 1);
