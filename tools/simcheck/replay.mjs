// Replay a flown log through web/public/sim.js — same sticks/switches, the day's wind, the log's own FC parameters.
//   node tools/simcheck/replay.mjs <feed.json> [--wind log|none|M,DIR] [--win SEC] [--out trace.json]
//   free run (default): the whole flight from arming, one sim, never corrected.
//   --win SEC: every SEC seconds of steady multicopter / fixed-wing flight the sim is put on the logged state
//              and run SEC seconds alone; the error at the end of each window is reported.
import fs from 'fs';
import { fileURLToPath } from 'url';
const here = fileURLToPath(new URL('.', import.meta.url));
const M = await import(here + '../../web/public/sim.js');
const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const F = JSON.parse(fs.readFileSync(args[0]));
const fc = F.params;
const WIND0 = opt('--wind', 'log');
if ((WIND0 === 'fit' || WIND0 === 'local') && F.fit) { fc.SIM_ASPD_K = F.fit.k; fc.SIM_DPRES_ERR = F.fit.dp || 0; }
M.applyParams(fc);
if (F.gp0) { M.SIM_HOME.lat = F.gp0[0]; M.SIM_HOME.lon = F.gp0[1]; M.SIM_HOME.amsl = F.gp0[2]; }   // 홈 = 그날 이륙점
const FORCE = (opt('--force', '') || '').split(',');
const WIN = +opt('--win', 0), WIND = opt('--wind', 'log'), OUT = opt('--out', null);

const bs = (ts, t) => { let lo = 0, hi = ts.length - 1; if (t <= ts[0]) return 0; if (t >= ts[hi]) return hi; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (ts[m] <= t) lo = m; else hi = m; } return lo; };
const lin = (ts, vs, t) => { const i = bs(ts, t); if (i >= ts.length - 1 || t <= ts[0]) return vs[i]; const a = (t - ts[i]) / (ts[i + 1] - ts[i]); return vs[i] + (vs[i + 1] - vs[i]) * a; };
const hold = (ts, vs, t) => vs[bs(ts, t)];
const angLin = (ts, vs, t) => { const i = bs(ts, t); if (i >= ts.length - 1) return vs[i]; const a = (t - ts[i]) / (ts[i + 1] - ts[i]); let d = vs[i + 1] - vs[i]; d = ((d + 540) % 360) - 180; return vs[i] + d * a; };
const RC = [1, 2, 3, 4].map((i) => [fc[`RC${i}_MIN`], fc[`RC${i}_TRIM`], fc[`RC${i}_MAX`]]);
const MAP = [fc.RC_MAP_ROLL, fc.RC_MAP_PITCH, fc.RC_MAP_THROTTLE, fc.RC_MAP_YAW];
const pwm = (x, i) => { const [lo, tr, hi] = RC[i]; return i === 2 ? lo + (x + 1) / 2 * (hi - lo) : x >= 0 ? tr + x * (hi - tr) : tr + x * (tr - lo); };
function channels(t) {
  const ch = hold(F.rc_t, F.rc, t).slice();
  for (let i = 0; i < 4; i++) ch[MAP[i] - 1] = pwm(lin(F.m_t, F.m[i], t), i);
  return ch;
}
let LOCAL = null;
function setWind(t) {
  if (WIND === 'local' && LOCAL) { M.WIND.mean = Math.hypot(LOCAL[0], LOCAL[1]); return (Math.atan2(-LOCAL[1], -LOCAL[0]) * 180 / Math.PI + 360) % 360; }
  if (WIND === 'fit' && F.fit) {
    const wn = F.fit.t.length ? lin(F.fit.t, F.fit.n, t) : F.fit.wn, we = F.fit.t.length ? lin(F.fit.t, F.fit.e, t) : F.fit.we;
    M.WIND.mean = Math.hypot(wn, we); return (Math.atan2(-we, -wn) * 180 / Math.PI + 360) % 360;
  }
  if ((WIND === 'log' || WIND === 'fit') && F.w_t) { const wn = lin(F.w_t, F.w[0], t), we = lin(F.w_t, F.w[1], t); M.WIND.mean = Math.hypot(wn, we); return (Math.atan2(-we, -wn) * 180 / Math.PI + 360) % 360; }
  if (WIND === 'none' || WIND === 'log' || WIND === 'fit') { M.WIND.mean = 0; return 0; }   // 로그에 바람 추정이 없으면 무풍
  const [m, d] = WIND.split(',').map(Number); M.WIND.mean = m; return d;
}
M.WIND.gust = 0;
const real = (t) => {
  const vs = (k) => hold(F.vs_t, F.vs[k], t);
  return { n: lin(F.lp_t, F.lp[0], t), e: lin(F.lp_t, F.lp[1], t), h: lin(F.lp_t, F.lp[2], t), vn: lin(F.lp_t, F.lp[3], t), ve: lin(F.lp_t, F.lp[4], t), vu: lin(F.lp_t, F.lp[5], t),
    roll: lin(F.at_t, F.at[0], t), pitch: lin(F.at_t, F.at[1], t), yaw: (angLin(F.at_t, F.at[2], t) + 360) % 360,
    nav: vs(0), armed: vs(1) === 2, fw: vs(2) === 2, trans: vs(3) === 1, landed: hold(F.ld_t, F.ld, t) === 1, ias: F.as_t ? lin(F.as_t, F.as, t) : 0 };
};
const NAVM = { 1: 'ALTCTL', 2: 'POSCTL', 3: 'AUTO.MISSION', 5: 'AUTO.RTL', 15: 'STABILIZED', 4: 'AUTO.LOITER', 18: 'AUTO.LAND' };
const dt = 0.02;
const tArm = (() => { for (let i = 0; i < F.vs_t.length; i++) if (F.vs[1][i] === 2 && F.vs_t[i] >= 0) return F.vs_t[i]; return 0; })();
const tEnd = F.rc_t[F.rc_t.length - 1];
const items = (F.mi || []).map((x) => ({ cmd: x.cmd, lat: x.lat, lon: x.lon, alt: x.alt, params: [x.hold, 0, x.lr] }));

function newSim() {
  const sim = M.createSim();
  // arm-switch edge: the log starts already armed, so the sim sees the switch go up
  const c0 = channels(0); c0[fc.RC_MAP_ARM_SW - 1] = 988; c0[MAP[2] - 1] = RC[2][0];
  for (let i = 0; i < 25; i++) sim.step(dt, c0, items);
  return sim;
}
const trace = [];
const res = [];
if (!WIN) {
  const sim = newSim(), s = sim.s;
  const r0 = real(tArm); s.yaw = r0.yaw; const o = { n: r0.n, e: r0.e, h: r0.h };
  if (F.b_t) {   // 시작 잔량 — 시동 직전(부하 거의 없음) 전압을 시뮬 전압 곡선 6S·(3.6 + 0.6·잔량)에 맞춘다
    const v0 = lin(F.b_t, F.b[0], Math.max(F.b_t[0], tArm - 0.5)) + lin(F.b_t, F.b[1], tArm) * 0.0137;
    const soc = Math.min(1, Math.max(0, (v0 / fc.BAT1_N_CELLS - 3.6) / 0.6));
    s.mah = fc.BAT1_CAPACITY * (1 - soc);
  }
  for (let t = tArm; t < tEnd; t += dt) {
    s.wDir = setWind(t);
    sim.step(dt, channels(t), items);
    if (Math.round(t / dt) % 25 === 0) {
      const r = real(t);
      const d = sim.state(), b = F.b_t ? [lin(F.b_t, F.b[0], t), lin(F.b_t, F.b[1], t), lin(F.b_t, F.b[2], t)] : [0, 0, 0];
      trace.push({ t: +t.toFixed(2), s: [s.n, s.e, s.h, s.vn, s.ve, s.vu, s.yaw, s.roll, s.pitch, s.ias || 0, s.cur || 0, d.volt, s.mah], rb: b, vt: s.vtol, mode: s.mode, armed: s.armed,
        r: [r.n - o.n, r.e - o.e, r.h - o.h, r.vn, r.ve, r.vu, r.yaw, r.roll, r.pitch, r.ias], rfw: r.fw, rtr: r.trans, rnav: r.nav, rland: r.landed });
    }
  }
  console.log(JSON.stringify({ msgs: s.msgs.map((m) => m.text) }));
} else {
  // windows: steady multicopter (not landed, not transition) or steady fixed-wing, manual modes only
  const sim = newSim(), s = sim.s;
  for (let t0 = tArm + 5; t0 + WIN < tEnd; t0 += WIN) {
    const a = real(t0), b = real(t0 + WIN);
    if (!a.armed || a.landed || a.trans || b.trans || a.fw !== b.fw || b.landed || ![1, 2, 15].includes(a.nav) || a.nav !== b.nav || a.h < 3) continue;
    if (WIND === 'local' && F.fit && a.fw) {   // 그 순간의 바람 — 대지속도 − k·교정대기속도·기수, 앞뒤 3초 평균
      let sn = 0, se = 0, c = 0;
      for (let u = t0 - 3; u <= t0 + 3; u += 0.2) { const r = real(u), y = r.yaw * Math.PI / 180; sn += r.vn - F.fit.k * r.ias * Math.cos(y); se += r.ve - F.fit.k * r.ias * Math.sin(y); c++; }
      LOCAL = [sn / c, se / c];
    } else LOCAL = F.fit ? [F.fit.wn, F.fit.we] : [0, 0];
    M.syncTo(sim, { ...a, mode: NAVM[a.nav], vtol: a.fw ? 'FW' : 'MC', ch: channels(t0) });
    const path = [];
    for (let t = t0; t < t0 + WIN - 1e-9; t += dt) {
      s.wDir = setWind(t);
      if (FORCE.includes('roll')) s.roll = real(t).roll;
      if (FORCE.includes('yaw')) s.yaw = real(t).yaw;
      sim.step(dt, channels(t), items);
      if (FORCE.includes('roll')) s.roll = real(t + dt).roll;
      if (Math.round((t - t0) / dt) % 50 === 49) { const r = real(t + dt); path.push([+(t + dt - t0).toFixed(1), s.n - r.n, s.e - r.e, Math.hypot(s.vn, s.ve) - Math.hypot(r.vn, r.ve), ((s.yaw - r.yaw + 540) % 360) - 180, s.roll - r.roll, (s.ias || 0) - r.ias]); }
    }
    const e = { t0, fw: a.fw, mode: NAVM[a.nav], dh: s.h - b.h, dpos: Math.hypot(s.n - b.n, s.e - b.e),
      dspd: Math.hypot(s.vn, s.ve) - Math.hypot(b.vn, b.ve), dvu: s.vu - b.vu, dyaw: ((s.yaw - b.yaw + 540) % 360) - 180,
      move: Math.hypot(b.n - a.n, b.e - a.e), dhr: b.h - a.h, path, yaw0: a.yaw };
    res.push(e);
  }
  console.log(JSON.stringify({ windows: res.length }));
}
if (OUT) fs.writeFileSync(OUT, JSON.stringify(WIN ? res : trace));
