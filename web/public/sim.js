// 연습 — 조종기(USB 조이스틱)로 가상 기체를 날린다. FC 에는 아무것도 보내지 않는다.
//
// 입력: RadioMaster Boxer(EdgeTX) USB 조이스틱 — 축 0~7 = CH1~8, 버튼 0~ = CH9~ (EdgeTX Classic), shadex/backend/pad.py.
// 기체 반응은 PX4 v1.17 의 모드 동작을 흉내 낸다. 값은 FC 파라미터 스냅샷
// (params/px4_params_20261116-200454-post-mfe.params) 과 실비행 로그 48편(2026-08-24~10-13)에서 왔다:
//   홈 35.18109, 128.55382 (해발 39 m) — 이륙 지점 중앙값
//   자세 지연 0.20 s · 속도 지연 0.3 s · 호버 전류 46 A (12.8 mAh/s) · 시작 전압 ~25 V
// 고정익·천이는 실비행 로그가 거의 없어 제원과 파라미터로 근사한다.

export const SIM_HOME = { lat: 35.18109, lon: 128.55382, amsl: 39.3 };

const P = {
  // RC (RC_MAP_*, RCn_MIN/TRIM/MAX)
  ROLL: 1, PITCH: 2, THR: 3, YAW: 4, ARM: 5, FLTMODE: 6, TRANS: 8, KILL: 9,
  RC: { 1: [989, 1503, 2012], 2: [989, 1498, 2010], 3: [989, 989, 2012], 4: [989, 1500, 2012] },
  FLTMODES: [3, 8, 1, 2, 2, 5],           // COM_FLTMODE1~6 → MISSION STAB ALTCTL POSCTL POSCTL RTL
  SW_TH: 0.75,                            // RC_ARMSWITCH_TH · RC_KILLSWITCH_TH · RC_TRANS_TH
  RC_LOSS_T: 1.0,                         // COM_RC_LOSS_T → NAV_RCL_ACT=2 (RTL)
  DISARM_LAND: 2, DISARM_PRFLT: 10,
  // 멀티콥터
  THR_HOVER: 0.65, MAN_TILT: 35, TILT_AIR: 30, MAN_Y: 90, VEL_MAN: 5, ACC_HOR: 2, XY_CRUISE: 8,
  Z_UP: 3, Z_DN: 1.5, LAND_SPEED: 0.6, LAND_ALT2: 5, TKO_ALT: 20, NAV_ACC_RAD: 3,
  // 자동 비행 (미션·RTL) — FlightTaskAuto
  Z_AUTO_UP: 3, Z_AUTO_DN: 1.5, LAND_ALT1: 10, TKO_SPEED: 1, TKO_RAMP_T: 3, SPOOLUP: 1, YAWR_AUTO: 60, YAWA_AUTO: 20, YAW_ERR: 12, JERK_AUTO: 2, MC_ALT_RAD: 0.8,
  ATT_TAU: 0.12, VEL_TAU: 0.3, Z_TAU: 0.4,
  // 고정익
  STALL: 10, ASPD_MIN: 15, TRIM: 20, ASPD_MAX: 25, R_LIM: 27, P_MAX: 20, CLMB: 2, SINK: 5, THR_TRIM: 0.45,
  LOITER_R: 120,
  // VTOL
  ARSP_TRANS: 15, ARSP_BLEND: 8, F_TR_OL_TM: 6, QC_T_ALT_LOSS: 20, F_TRANS_THR: 0.6, PSHER_SLEW: 0.15, TRANS_MIN_TM: 2, TRANS_TIMEOUT: 15,
  B_DEC: 0.8, B_DEC_I: 0.1, B_TRANS_DUR: 20, B_TRANS_RAMP: 3, PSP_OFF: 0, FW_MIN_ALT: 15, QC_P: 50, QC_R: 70, QC_ALT_LOSS: 15,
  RTL_ALT: 50, RTL_DESCEND: 50, RTL_LOITER_R: 120,
  // 배터리 6S 16000 mAh
  CAP: 16000, CELLS: 6,
};
const G = 9.81, D2R = Math.PI / 180, R2D = 180 / Math.PI;
const PUSH_A = 4.0;                       // 크루즈 모터 100% 의 가속 (m/s²) — FW_THR_TRIM 에서 순항 FW_AIRSPD_TRIM 이 되게
let DRAG = 0, MC_DRAG = 0;
// 쿼드 전진 항력 — 9/15 실비행(2026-09-15_08_42_40): 대지속도 p95 12.4 m/s 에서 기울기 p99 13°
const derive = () => { DRAG = PUSH_A * P.THR_TRIM / (P.TRIM * P.TRIM); MC_DRAG = G * Math.tan(13 * D2R) / 12.4; };
derive();
// FC 파라미터 이름 → P. 앱 백엔드 /api/sim/params 가 저장소의 최신 스냅샷(params/px4_params_*.params)을 준다
const PMAP = {
  RC_MAP_ROLL: 'ROLL', RC_MAP_PITCH: 'PITCH', RC_MAP_THROTTLE: 'THR', RC_MAP_YAW: 'YAW', RC_MAP_ARM_SW: 'ARM',
  RC_MAP_FLTMODE: 'FLTMODE', RC_MAP_TRANS_SW: 'TRANS', RC_MAP_KILL_SW: 'KILL', RC_ARMSWITCH_TH: 'SW_TH',
  COM_RC_LOSS_T: 'RC_LOSS_T', COM_DISARM_LAND: 'DISARM_LAND', COM_DISARM_PRFLT: 'DISARM_PRFLT',
  MPC_THR_HOVER: 'THR_HOVER', MPC_MAN_TILT_MAX: 'MAN_TILT', MPC_TILTMAX_AIR: 'TILT_AIR', MPC_MAN_Y_MAX: 'MAN_Y',
  MPC_VEL_MANUAL: 'VEL_MAN', MPC_ACC_HOR: 'ACC_HOR', MPC_XY_CRUISE: 'XY_CRUISE', MPC_Z_VEL_MAX_UP: 'Z_UP',
  MPC_Z_VEL_MAX_DN: 'Z_DN', MPC_LAND_SPEED: 'LAND_SPEED', MPC_LAND_ALT2: 'LAND_ALT2', MIS_TAKEOFF_ALT: 'TKO_ALT',
  NAV_ACC_RAD: 'NAV_ACC_RAD', MPC_Z_V_AUTO_UP: 'Z_AUTO_UP', MPC_Z_V_AUTO_DN: 'Z_AUTO_DN', MPC_LAND_ALT1: 'LAND_ALT1', MPC_TKO_SPEED: 'TKO_SPEED',
  MPC_TKO_RAMP_T: 'TKO_RAMP_T', COM_SPOOLUP_TIME: 'SPOOLUP', MPC_YAWRAUTO_MAX: 'YAWR_AUTO', MPC_YAWRAUTO_ACC: 'YAWA_AUTO', MIS_YAW_ERR: 'YAW_ERR', MPC_JERK_AUTO: 'JERK_AUTO', NAV_MC_ALT_RAD: 'MC_ALT_RAD', FW_AIRSPD_STALL: 'STALL', FW_AIRSPD_MIN: 'ASPD_MIN', FW_AIRSPD_TRIM: 'TRIM',
  FW_AIRSPD_MAX: 'ASPD_MAX', FW_R_LIM: 'R_LIM', FW_P_LIM_MAX: 'P_MAX', FW_T_CLMB_MAX: 'CLMB', FW_T_SINK_MAX: 'SINK',
  FW_THR_TRIM: 'THR_TRIM', NAV_LOITER_RAD: 'LOITER_R', FW_PSP_OFF: 'PSP_OFF',
  VT_ARSP_TRANS: 'ARSP_TRANS', VT_ARSP_BLEND: 'ARSP_BLEND', VT_F_TR_OL_TM: 'F_TR_OL_TM', VT_QC_T_ALT_LOSS: 'QC_T_ALT_LOSS', VT_F_TRANS_THR: 'F_TRANS_THR', VT_PSHER_SLEW: 'PSHER_SLEW', VT_TRANS_MIN_TM: 'TRANS_MIN_TM',
  VT_TRANS_TIMEOUT: 'TRANS_TIMEOUT', VT_B_DEC_MSS: 'B_DEC', VT_B_DEC_I: 'B_DEC_I', VT_B_TRANS_DUR: 'B_TRANS_DUR',
  VT_B_TRANS_RAMP: 'B_TRANS_RAMP', VT_FW_MIN_ALT: 'FW_MIN_ALT', VT_FW_QC_P: 'QC_P', VT_FW_QC_R: 'QC_R', VT_QC_ALT_LOSS: 'QC_ALT_LOSS',
  RTL_RETURN_ALT: 'RTL_ALT', RTL_DESCEND_ALT: 'RTL_DESCEND', RTL_LOITER_RAD: 'RTL_LOITER_R', BAT1_CAPACITY: 'CAP', BAT1_N_CELLS: 'CELLS',
};
export function applyParams(fc) {
  if (!fc) return 0;
  let n = 0;
  for (const [k, key] of Object.entries(PMAP)) if (Number.isFinite(fc[k])) { P[key] = fc[k]; n++; }
  for (let i = 1; i <= 4; i++) if ([`RC${i}_MIN`, `RC${i}_TRIM`, `RC${i}_MAX`].every((k) => Number.isFinite(fc[k]))) P.RC[i] = [fc[`RC${i}_MIN`], fc[`RC${i}_TRIM`], fc[`RC${i}_MAX`]];
  const fm = [1, 2, 3, 4, 5, 6].map((i) => fc[`COM_FLTMODE${i}`]);
  if (fm.every(Number.isFinite)) P.FLTMODES = fm;
  derive();
  return n;
}
// 기체 고유값 — 파라미터에 없는 것. 8/25 log_98(KST 18:11 천이 추락): 크루즈가 돌자 기수가 들렸고 고도 제어가 쿼드 출력을
// 12% 까지 내리자 앞 모터 두 개가 0 에 붙어 기수를 못 눌렀다. 크루즈 100% 의 기수 들림 = 쿼드 앞뒤 출력차 0.2 로 본다.
const PUSH_M = 0.2;        // 크루즈 추력선이 무게중심 위 — 기수 들림 모멘트 (쿼드 앞뒤 출력차 단위)
const ELEV_M = 0.3;        // 엘리베이터가 낼 수 있는 모멘트 — FW_AIRSPD_MIN 에서, 속도² 비례
const UNMET_K = 120;       // 못 누른 모멘트 → 기수 들림 속도 (°/s per 단위)
export const WIND = { mean: 2.0, dir: 300, gust: 0.8, tau: 3 };   // 평균 2 m/s 북서풍 + 돌풍(표준편차 0.8 m/s, 3초 상관)
const randn = () => Math.sqrt(-2 * Math.log(Math.random() || 1e-9)) * Math.cos(2 * Math.PI * Math.random());
// STABILIZED 스로틀 — MPC_THR_CURVE=0(기본): 스틱 가운데가 호버 출력(MPC_THR_HOVER), 위·아래로 선형
const stabThr = (th) => th < 0.5 ? th * 2 * P.THR_HOVER : P.THR_HOVER + (th - 0.5) * 2 * (1 - P.THR_HOVER);
const MODE_OF = { 1: 'ALTCTL', 2: 'POSCTL', 3: 'AUTO.MISSION', 5: 'AUTO.RTL', 8: 'STABILIZED' };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const wrap180 = (a) => ((a + 540) % 360) - 180;
const lag = (x, want, tau, dt) => x + (want - x) * (1 - Math.exp(-dt / tau));
const toward = (x, want, rate) => x + clamp(want - x, -rate, rate);

// ── 조종기 — 입력 ch 는 CH1~16 µs (앱 백엔드가 USB 조이스틱에서 읽어 준다) ──────────
const stick = (ch, n) => {   // -1~1 (트림 기준), 스로틀은 0~1
  const [lo, tr, hi] = P.RC[n], v = ch[n - 1];
  if (n === P.THR) return clamp((v - lo) / (hi - lo), 0, 1);
  const x = v >= tr ? (v - tr) / (hi - tr) : (v - tr) / (tr - lo);
  return Math.abs(x) < 0.02 ? 0 : clamp(x, -1, 1);
};
const sw = (ch, n) => clamp((ch[n - 1] - 1000) / 1000, 0, 1) > P.SW_TH;
const slot = (ch) => {   // rc_update.cpp — 6 칸
  const v = clamp((ch[P.FLTMODE - 1] - 1500) / 500, -1, 1), n = 6, h = 1 / n, lo = -1.05, hi = 1.05;
  return Math.min(n, Math.floor(((((v - lo) * n) + h) / (hi - lo)) + h) + 1);
};

// ── 가상 기체 ────────────────────────────────────────────────────────
export function createSim() {
  const s = {
    n: 0, e: 0, h: 0, vn: 0, ve: 0, vu: 0, roll: 0, pitch: 0, yaw: 0, yawRate: 0,
    armed: false, kill: false, landed: true, mode: 'POSCTL', vtol: 'MC', trT: 0, push: 0, thr: 0,
    mah: 0, cur: 0, armT: 0, landT: 0, rcLost: false, rcLostT: 0, failsafe: false, prevSlot: null, prevArm: null,
    prevTrans: false, holdN: 0, holdE: 0, holdH: 0, hdgHold: null, altHold: 0, spdSp: P.TRIM,
    rtl: null, mis: null, wp: 0, wpT: 0, loiter: null, qcRef: null, msgs: [], track: [], trackT: 0, ch: null, chT: 0,
    windN: 0, windE: 0, gN: 0, gE: 0, wDir: WIND.dir, turbR: 0, turbP: 0, pdev: 0, mot: null, unmet: 0, btT: null, trH0: 0, items: [],
  };
  const say = (text, sev = 6) => { s.msgs.push({ t: Date.now() / 1000, sev, text }); if (s.msgs.length > 40) s.msgs.shift(); };
  const air = () => !s.landed;
  const fw = () => s.vtol === 'FW';
  const setMode = (m, why) => {
    if (m === s.mode) return;
    s.mode = m; s.failsafe = !!why;
    if (why) say(why, 4);
    s.holdN = s.n; s.holdE = s.e; s.holdH = s.h; s.hdgHold = null; s.altHold = s.h;
    s.tN = s.tE = undefined; s.taN = s.taE = 0;   // 자동 비행 궤적은 지금 속도에서 새로 시작
    if (m === 'AUTO.RTL') s.rtl = { phase: 'climb' };
    if (m === 'AUTO.MISSION') { s.mis = { i: 0 }; s.wpT = 0; s.aligned = false; s.landing = false; s.landAlt = undefined; s.tkoUp = false; s.spool = 0; }
    if (m === 'AUTO.LOITER') s.loiter = { n: s.n, e: s.e, h: s.h };
  };
  const arm = () => {
    if (s.kill) { say('Arming denied: flight termination active', 3); return; }
    s.armed = true; s.armT = 0; s.landT = 0; s.mah = s.mah; say('Armed by RC switch');
  };
  const disarm = (why) => { s.armed = false; s.push = 0; s.thr = 0; s.vtol = 'MC'; say(why || 'Disarmed'); };
  const quadchute = (why) => {
    s.vtol = 'MC'; s.push = 0; s.qcRef = null; s.pdev = 0; s.btT = null; s.altHold = s.h; say(`Quadchute: ${why}`, 2);
    setMode('AUTO.RTL', 'Failsafe activated: Return');
  };
  const reset = () => {
    Object.assign(s, { n: 0, e: 0, h: 0, vn: 0, ve: 0, vu: 0, roll: 0, pitch: 0, yaw: 0, armed: false, kill: false, landed: true,
      vtol: 'MC', push: 0, thr: 0, mah: 0, failsafe: false, track: [], msgs: [] });
  };

  // 수평 — 목표 속도(북·동)로 가속 한도 안에서 따라간다. 자세는 그 가속에서 나온다.
  function mcVel(wn, we, dt, acc = P.ACC_HOR) {
    const an = clamp((wn - s.vn) / P.VEL_TAU, -acc, acc), ae = clamp((we - s.ve) / P.VEL_TAU, -acc, acc);
    s.vn += an * dt; s.ve += ae * dt;
    const c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R);
    // 돌풍만큼 밀리고(위치 제어가 다음 틱에 되잡는다), 자세는 공기 기준 항력까지 이겨야 하니 바람 쪽으로 기운다
    s.vn += 0.3 * MC_DRAG * s.gN * dt; s.ve += 0.3 * MC_DRAG * s.gE * dt;
    const rn = s.vn - s.windN, re = s.ve - s.windE;
    const af = an * c + ae * si + MC_DRAG * (rn * c + re * si), ar = -an * si + ae * c + MC_DRAG * (-rn * si + re * c);
    s.pitch = lag(s.pitch, clamp(-Math.atan(af / G) * R2D, -P.TILT_AIR, P.TILT_AIR), P.ATT_TAU, dt);
    s.roll = lag(s.roll, clamp(Math.atan(ar / G) * R2D, -P.TILT_AIR, P.TILT_AIR), P.ATT_TAU, dt);
  }
  // 자세로 직접 — STAB·ALTCTL 의 수평
  function mcTilt(rs, ps, dt) {
    s.roll = lag(s.roll, rs * P.MAN_TILT, P.ATT_TAU, dt);
    s.pitch = lag(s.pitch, -ps * P.MAN_TILT, P.ATT_TAU, dt);
    const c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R);
    const af = G * Math.tan(-s.pitch * D2R), ar = G * Math.tan(s.roll * D2R);
    s.vn += (af * c - ar * si - MC_DRAG * (s.vn - s.windN)) * dt;
    s.ve += (af * si + ar * c - MC_DRAG * (s.ve - s.windE)) * dt;
  }
  function mcZ(want, dt) { s.vu = toward(lag(s.vu, want, P.Z_TAU, dt), want, 4 * dt); }
  function yawTo(hdg, dt, rate = 60) { s.yaw = (s.yaw + clamp(wrap180(hdg - s.yaw), -rate * dt, rate * dt) + 360) % 360; }
  // 목표 지점으로 — 멀티콥터
  function mcGoto(tn, te, th, spd, dt) {
    const dn = tn - s.n, de = te - s.e, dist = Math.hypot(dn, de);
    const v = Math.min(spd, Math.sqrt(2 * P.ACC_HOR * 0.8 * dist));
    mcVel(dist > 0.1 ? dn / dist * v : 0, dist > 0.1 ? de / dist * v : 0, dt);
    if (dist > 5) yawTo(Math.atan2(de, dn) * R2D, dt);
    mcZ(clamp((th - s.h) / 2, -P.Z_DN, P.Z_UP), dt);
    return dist;
  }
  // ── 자동 비행 (PX4 FlightTaskAuto) ──
  // 착륙 하강 속도 — MPC_LAND_ALT1 위는 MPC_Z_V_AUTO_DN, MPC_LAND_ALT2 아래는 MPC_LAND_SPEED, 사이는 선형
  const landSpeed = () => s.h >= P.LAND_ALT1 ? P.Z_AUTO_DN : s.h <= P.LAND_ALT2 ? P.LAND_SPEED
    : P.LAND_SPEED + (P.Z_AUTO_DN - P.LAND_SPEED) * (s.h - P.LAND_ALT2) / (P.LAND_ALT1 - P.LAND_ALT2);
  // 수직 — 이륙 중 MPC_LAND_ALT1 아래는 MPC_TKO_SPEED·가속 TKO_SPEED/TKO_RAMP_T, 그 위는 MPC_Z_V_AUTO_UP. 목표에 가까울수록 줄인다
  //   (9/17 실비행 656·658: 1.0 m/s 로 10 m, 그 위 최대 ~2 m/s, 남은 고도 × 0.22 로 다가간다)
  function autoZ(th, dt, takeoff = false) {
    const err = th - s.h;
    let want = clamp(0.22 * err + Math.sign(err) * 0.05, -P.Z_AUTO_DN, P.Z_AUTO_UP), acc = 1.0;
    if (takeoff && s.h < P.LAND_ALT1) { want = Math.min(want, P.TKO_SPEED); acc = 1.5 * P.TKO_SPEED / Math.max(P.TKO_RAMP_T, 0.1); }
    s.vu = toward(s.vu, want, acc * dt);
  }
  // 기수 — 최대 MPC_YAWRAUTO_MAX, 가속 MPC_YAWRAUTO_ACC 로 돌고(180° ≈ 6 s, 실비행 656 과 같다),
  // MPC_YAW_MODE=4: 오차가 MIS_YAW_ERR 안이 될 때까지 출발하지 않는다
  function autoYaw(hdg, dt) {
    const err = wrap180(hdg - s.yaw), a = P.YAWA_AUTO;
    const want = Math.sign(err) * Math.min(P.YAWR_AUTO, Math.sqrt(2 * a * Math.abs(err)));   // 멈출 수 있는 속도까지만
    s.yawR = toward(s.yawR || 0, want, a * dt);
    s.yaw = (s.yaw + s.yawR * dt + 360) % 360;
    return Math.abs(wrap180(hdg - s.yaw)) < P.YAW_ERR;
  }
  // 목표 속도 궤적 — 가속 MPC_ACC_HOR, 가속 변화 MPC_JERK_AUTO 로 다듬은 뒤(PX4 궤적 생성기) 속도 제어가 따라간다
  function trajVel(wn, we, dt) {
    const cn = s.tN ?? s.vn, ce = s.tE ?? s.ve;
    // 가속은 0.3 s 지연으로 붙이고(가속 변화 제한), 속도는 0.6 s 로 따라간다 — 감쇠비 ≈ 0.7, 진동 없이
    const an = clamp((wn - cn) / 0.6, -P.ACC_HOR, P.ACC_HOR), ae = clamp((we - ce) / 0.6, -P.ACC_HOR, P.ACC_HOR);
    const ta = Math.max(0.1, 0.15 * P.ACC_HOR / Math.max(P.JERK_AUTO, 0.1));
    s.taN = lag(s.taN || 0, an, ta, dt); s.taE = lag(s.taE || 0, ae, ta, dt);
    s.tN = cn + s.taN * dt; s.tE = ce + s.taE * dt;
    mcVel(s.tN, s.tE, dt);
  }
  function autoGoto(tn, te, th, spd, dt) {
    const dn = tn - s.n, de = te - s.e, dist = Math.hypot(dn, de);
    if (dist > P.NAV_ACC_RAD) { if (autoYaw(Math.atan2(de, dn) * R2D, dt)) s.aligned = true; } else s.yawR = 0;
    const go = s.aligned || dist <= P.NAV_ACC_RAD;
    // 감속 — 실비행(11/17 656·658): 8 m/s 에서 약 25 m 앞부터 줄이고(≈1.3 m/s²) 마지막 몇 m 는 거리에 비례해 다가간다
    const v = go ? Math.min(spd, Math.sqrt(2 * 1.3 * Math.max(0, dist - 0.5)), 0.6 * dist) : 0;
    trajVel(dist > 0.1 ? dn / dist * v : 0, dist > 0.1 ? de / dist * v : 0, dt);
    autoZ(th, dt);
    return dist;
  }
  // 고정익 — 경사각·상승률·속도 목표
  function fwFly(bank, climb, spd, dt) {
    const tas = Math.hypot(s.vn - s.windN, s.ve - s.windE) || P.TRIM;
    s.roll = lag(s.roll, clamp(bank, -P.R_LIM, P.R_LIM), 0.4, dt);
    s.yawRate = G * Math.tan(s.roll * D2R) / Math.max(tas, 5) * R2D;
    s.yaw = (s.yaw + s.yawRate * dt + 360) % 360;
    mcZ(clamp(climb, -P.SINK, P.CLMB), dt);
    const g = Math.atan2(s.vu, tas);
    s.pitch = lag(s.pitch, clamp(g * R2D + 3, -25, P.P_MAX), 0.4, dt);
    // 속도 — 크루즈 모터가 항력·상승을 감당한다
    const thrWant = clamp((DRAG * spd * spd + G * Math.sin(g) + (spd - tas) * 0.5) / PUSH_A, 0, 1);
    s.push = toward(s.push, thrWant, 0.6 * dt);
    fwSpeed(tas, dt);
  }
  function fwSpeed(tas, dt) {
    const g = Math.atan2(s.vu, Math.max(tas, 1));
    const a = PUSH_A * s.push - DRAG * tas * tas - G * Math.sin(g);
    const v = Math.max(0, tas + a * dt), c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R);
    s.vn = s.windN + v * c; s.ve = s.windE + v * si;
    if (v < P.STALL) s.vu -= (P.STALL - v) * 0.8 * dt;   // 실속 — 고도를 잃는다
  }
  const fwGoto = (tn, te, th, spd, dt) => {
    const dn = tn - s.n, de = te - s.e, dist = Math.hypot(dn, de);
    const want = Math.atan2(de, dn) * R2D;
    fwFly(wrap180(want - s.yaw) * 1.2, (th - s.h) / 5, spd, dt);
    return dist;
  };
  const fwLoiter = (cn, ce, th, r, spd, dt) => {   // 시계 방향 선회
    const dn = s.n - cn, de = s.e - ce, d = Math.hypot(dn, de) || 1;
    const tang = Math.atan2(de, dn) * R2D + 90, err = d - r;
    const want = tang + clamp(err * 0.8, -60, 60);
    const tas = Math.max(Math.hypot(s.vn - s.windN, s.ve - s.windE), 5);
    const ff = Math.atan(tas * tas / (G * r)) * R2D;
    fwFly(ff + wrap180(want - s.yaw) * 1.0, (th - s.h) / 5, spd, dt);
  };

  // 날개 양력 / 무게 — 순항(FW_AIRSPD_TRIM, 받음각 2°)에서 1. 속도² 비례, 받음각 1° 당 10%, 실속(FW_AIRSPD_STALL)이 상한
  const wingLift = (tas, aoa = 0) => clamp(Math.min((tas / P.TRIM) ** 2 * (1 + 0.1 * (clamp(aoa, -8, 15) - 2)), (tas / P.STALL) ** 2), 0, 2);

  // 쿼드 믹서 — 출력 0~1. MC_AIRMODE=1(롤·피치): 모터가 0·1 에 붙으면 전체 출력을 올리거나 내려서라도 자세를 지킨다.
  // 그래도 안 되면 자세 명령을 줄인다(= 못 누른 모멘트). tp + 는 기수 들기(앞 ↑ 뒤 ↓), tr + 는 오른쪽 롤(왼 ↑ 오 ↓).
  function mix(c, tr, tp) {
    const d = [-tr + tp, tr + tp, -tr - tp, tr - tp];   // RF LF RB LB
    let k = 1;
    const lo = () => Math.min(...d.map((x) => c + k * x)), hi = () => Math.max(...d.map((x) => c + k * x));
    const span = Math.max(...d) - Math.min(...d);
    if (span > 1) k = 1 / span;
    if (lo() < 0) c -= lo();
    if (hi() > 1) c -= hi() - 1;
    c = clamp(c, 0, 1);
    const m = d.map((x) => clamp(c + k * x, 0, 1));
    return { c: m.reduce((x, y) => x + y, 0) / 4, m, k };
  }

  // 천이 — PX4 v1.17 standard.cpp · FlightTaskTransition.cpp · vtol_type.cpp 그대로
  //   앞으로: 크루즈를 VT_PSHER_SLEW 로 VT_F_TRANS_THR 까지, 기수 FW_PSP_OFF, 쿼드는 고도만(날개가 드는 만큼 준다).
  //          VT_ARSP_BLEND~TRANS 에서 쿼드 비중 1→0. VT_ARSP_TRANS·VT_TRANS_MIN_TM 이면 끝.
  //   뒤로:  크루즈 즉시 0. 목표 감속 VT_B_DEC_MSS(자동 비행은 내릴 점까지 거리로, 최대 2배)에 모자란 만큼만 기수를 든다
  //          (적분 VT_B_DEC_I, 상한 0.3 rad). 쿼드 비중은 VT_B_TRANS_RAMP 초에 0→1. 대지속도 < MPC_XY_CRUISE 또는 VT_B_TRANS_DUR 이면 끝.
  //   STABILIZED 면 고도를 안 잡는다 — 스로틀 스틱이 쿼드 출력.
  //   크루즈 추력이 기수를 든다(PUSH_M) — 쿼드 앞뒤 출력차와 엘리베이터가 누른다. 못 누르면 기수가 들린다.
  function transStep(rs, ps, th, dt) {
    const tas = Math.hypot(s.vn - s.windN, s.ve - s.windE);
    const c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R);
    const fwd = (s.vn - s.windN) * c + (s.ve - s.windE) * si, side0 = -(s.vn - s.windN) * si + (s.ve - s.windE) * c;
    const pitch = s.pitch + s.pdev, gamma = Math.atan2(s.vu, Math.max(tas, 1)) * R2D;
    const lift = wingLift(tas, pitch - gamma);
    s.trT += dt;
    s.yaw = (s.yaw + stickYaw * 30 * dt + 360) % 360;
    s.roll = lag(s.roll, rs * 15, P.ATT_TAU, dt);
    let a, mcW;
    if (s.vtol === 'TRANSITION_TO_FW') {
      s.push = toward(s.push, P.F_TRANS_THR, P.PSHER_SLEW * dt);
      s.pitch = lag(s.pitch, P.PSP_OFF, P.ATT_TAU, dt);
      a = PUSH_A * s.push * Math.cos(pitch * D2R) - DRAG * fwd * Math.abs(fwd) * (1 + 0.03 * Math.abs(pitch));
      const m = P.ARSP_TRANS - P.ARSP_BLEND;
      mcW = m > 0 && tas >= P.ARSP_BLEND && s.trT > P.TRANS_MIN_TM ? clamp(1 - (tas - P.ARSP_BLEND) / m, 0, 1) : 1;
    } else {
      s.push = 0;
      const drag = DRAG * fwd * Math.abs(fwd) * (1 + 0.03 * Math.abs(pitch));
      let decSp = P.B_DEC;
      if (s.btT && fwd > 0.5) {   // 자동 비행 — 내릴 점까지 남은 거리로 감속을 정한다
        const along = (s.btT.n - s.n) * c + (s.btT.e - s.e) * si;
        decSp = along > 0 ? Math.min(fwd * fwd / (2 * along), 2 * P.B_DEC) : 2 * P.B_DEC;
      }
      s.bInt = clamp((s.bInt || 0) + P.B_DEC_I * (decSp - s.dec) * dt, 0, 0.3);
      s.pitch = lag(s.pitch, s.bInt * R2D, P.ATT_TAU, dt);
      mcW = P.B_TRANS_RAMP > 0 ? clamp(s.trT / P.B_TRANS_RAMP, 0, 1) : 1;
      a = -drag - G * Math.tan(Math.max(0, pitch) * D2R) * mcW;
    }
    s.dec = -a;
    const v = Math.max(0, fwd + a * dt), side = lag(side0, 0, 0.5, dt);
    s.vn = s.windN + v * c - side * si; s.ve = s.windE + v * si + side * c;
    // 쿼드 출력 — 고도 유지면 날개가 못 받치는 만큼 + 상승률 오차, STABILIZED 면 스로틀 스틱. 둘 다 쿼드 비중만큼만 나간다
    const want = clamp((s.altHold - s.h) / 2, -P.Z_DN, P.Z_UP);
    const cDem = s.mode === 'STABILIZED' ? stabThr(th) : clamp(P.THR_HOVER * (1 - lift + 2.5 * (want - s.vu) / G), 0, 1);
    // 기수 모멘트 — 크루즈가 들고, 엘리베이터(속도² · 쿼드 비중이 빠진 만큼 더 쓴다)와 쿼드 앞뒤 차가 누른다
    const elev = ELEV_M * clamp((tas / P.ASPD_MIN) ** 2, 0, 2);
    const need = Math.max(0, PUSH_M * s.push - elev);
    const r = mix(cDem * mcW, 0, -need * mcW);
    const got = mcW > 0 ? r.k * need * mcW : 0;
    s.unmet = Math.max(0, need - got);
    s.pdev = s.unmet > 0.005 ? s.pdev + s.unmet * UNMET_K * dt : lag(s.pdev, 0, 0.8, dt);
    s.thr = r.c; s.mot = r.m;
    s.vu += (G * (lift + r.c / P.THR_HOVER - 1) - 0.15 * s.vu) * dt;
    // 끝 · 퀵슈트(천이 중에도 — vtol_type.cpp check_quadchute_condition)
    if (s.vtol === 'TRANSITION_TO_FW') {
      if (tas >= P.ARSP_TRANS && s.trT >= P.TRANS_MIN_TM) { s.vtol = 'FW'; s.altHold = s.h; s.hdgHold = s.yaw; s.qcRef = s.h; s.spdSp = P.TRIM; s.pdev = 0; s.mot = null; say('Transition complete'); }
      else if (s.trT > P.F_TR_OL_TM && tas < P.ARSP_BLEND) quadchute('transition timeout');
      else if (s.trT > P.TRANS_TIMEOUT) quadchute('transition timeout');
      else if (s.mode !== 'STABILIZED' && s.trH0 - s.h > P.QC_T_ALT_LOSS) quadchute('transition altitude loss');
    } else {
      const gs = Math.hypot(s.vn, s.ve);
      if (gs < P.XY_CRUISE || s.trT > P.B_TRANS_DUR) { s.vtol = 'MC'; s.holdN = s.n; s.holdE = s.e; s.holdH = s.h; s.altHold = s.h; s.bInt = 0; s.pdev = 0; s.btT = null; say('Back transition complete'); }
    }
    if (/TRANSITION/.test(s.vtol)) {
      if (s.h < P.FW_MIN_ALT) quadchute('minimum altitude breached');
      else if (Math.abs(s.pitch + s.pdev) > P.QC_P) quadchute('maximum pitch exceeded');
      else if (Math.abs(s.roll) > P.QC_R) quadchute('maximum roll exceeded');
    }
  }
  const abortToMc = () => {
    s.vtol = 'MC'; s.push = 0; s.pdev = 0; s.mot = null;
    s.holdN = s.n; s.holdE = s.e; s.holdH = s.h; s.altHold = s.h;
  };
  const startTrans = (to, target = null) => {
    s.trT = 0; s.altHold = s.h; s.bInt = 0; s.dec = 0; s.trH0 = s.h; s.btT = to === 'MC' ? target : null;
    s.vtol = to === 'FW' ? 'TRANSITION_TO_FW' : 'TRANSITION_TO_MC';
    if (to === 'FW') say('Transition to fixed-wing'); else say('Transition to multicopter');
  };

  let stickYaw = 0;
  function step(dt, ch, items) {
    s.items = items || [];
    s.clock = (s.clock || 0) + dt; const now = s.clock;
    // 바람 — 평균풍 방향이 천천히 돌고, 돌풍은 3초 상관 잡음. 자세 흔들림은 돌풍 세기에 비례
    const q = Math.sqrt(2 * dt / WIND.tau);
    s.gN += -s.gN / WIND.tau * dt + WIND.gust * q * randn(); s.gE += -s.gE / WIND.tau * dt + WIND.gust * q * randn();
    s.wDir += randn() * 2 * Math.sqrt(dt);
    s.windN = -WIND.mean * Math.cos(s.wDir * D2R) + s.gN; s.windE = -WIND.mean * Math.sin(s.wDir * D2R) + s.gE;
    const tq = Math.sqrt(2 * dt / 0.4), ts = s.landed ? 0 : 0.5 * WIND.gust;
    s.turbR += -s.turbR / 0.4 * dt + ts * tq * randn(); s.turbP += -s.turbP / 0.4 * dt + ts * tq * randn();
    // 조종기 끊김 — 1초 뒤 RTL (NAV_RCL_ACT=2)
    if (ch) { s.ch = ch; s.chT = now; s.chWall = Date.now() / 1000; if (s.rcLost) { s.rcLost = false; say('RC signal regained'); } }
    else if (s.ch && now - s.chT > P.RC_LOSS_T && !s.rcLost) {
      s.rcLost = true;
      if (s.armed && air()) setMode('AUTO.RTL', 'Failsafe activated: No manual control → Return');
      else say('Manual control lost', 4);
    }
    const c = s.rcLost || !s.ch ? null : s.ch;
    const rs = c ? stick(c, P.ROLL) : 0, ps = c ? stick(c, P.PITCH) : 0, th = c ? stick(c, P.THR) : 0, ys = c ? stick(c, P.YAW) : 0;
    stickYaw = ys;
    if (c) {
      // 킬 · 시동 · 모드 · 천이 스위치 — 바뀐 순간만 본다
      const k = sw(c, P.KILL);
      if (k && !s.kill) { s.kill = true; say('Kill engaged', 2); }
      if (!k && s.kill) { s.kill = false; say('Kill disengaged'); }
      const a = sw(c, P.ARM);
      if (s.prevArm != null && a !== s.prevArm) { if (a && !s.armed) arm(); else if (!a && s.armed) disarm('Disarmed by RC switch'); }
      s.prevArm = a;
      const sl = slot(c);
      if (sl !== s.prevSlot) { const m = MODE_OF[P.FLTMODES[sl - 1]]; if (m) setMode(m); s.prevSlot = sl; }
      const tr = sw(c, P.TRANS);
      if (tr !== s.prevTrans && s.armed && air() && !s.mode.startsWith('AUTO')) {
        // PX4 standard.cpp update_vtol_state — 천이 중 끄면 역천이 없이 즉시 쿼드(크루즈 0, 쿼드 비중 1),
        // 역천이 중 켜면 다시 천이. 고정익에서 끄면 정상 역천이
        if (tr && (s.vtol === 'MC' || s.vtol === 'TRANSITION_TO_MC')) startTrans('FW');
        else if (!tr && s.vtol === 'FW') startTrans('MC');
        else if (!tr && s.vtol === 'TRANSITION_TO_FW') abortToMc();
      }
      s.prevTrans = tr;
    }

    const on = s.armed && !s.kill;
    if (!on) {
      // 모터가 멈췄다 — 공중이면 떨어진다
      s.push = 0; s.thr = 0; s.cur = 0.5;
      if (air()) { s.vu -= G * dt; s.vn *= 1 - 0.1 * dt; s.ve *= 1 - 0.1 * dt; }
    } else if (/TRANSITION/.test(s.vtol)) {
      transStep(rs, ps, th, dt);
    } else if (fw()) {
      fwStep(rs, ps, th, ys, dt);
    } else {
      mcStep(rs, ps, th, ys, dt);
    }

    // 적분 · 지면
    s.n += s.vn * dt; s.e += s.ve * dt; s.h += s.vu * dt;
    if (s.h <= 0) {
      const hard = s.vu < -3;
      s.h = 0; if (s.vu < 0) s.vu = 0;
      if (fw() || hard || !on) { s.vn = 0; s.ve = 0; }
      if (!s.landed && (s.vu <= 0.01) && (!on || th < 0.55 || s.mode.startsWith('AUTO'))) {
        s.landed = true; s.landT = 0; s.vn = 0; s.ve = 0; s.roll = 0; s.pitch = 0;
        if (hard) say(`Ground impact ${(-s.vu).toFixed(1)} m/s`, 2);
        else if (on) say('Landing detected');
        if (s.vtol !== 'MC') { s.vtol = 'MC'; s.push = 0; }
      }
    } else if (s.landed && s.h > 0.3) { s.landed = false; say('Takeoff detected'); }
    if (s.landed) { s.vn = 0; s.ve = 0; s.roll = lag(s.roll, 0, 0.2, dt); s.pitch = lag(s.pitch, 0, 0.2, dt); }
    // 자동 끄기 — 착지 후 2초, 시동 후 10초 안 뜨면
    if (s.armed && s.landed) {
      s.landT += dt; s.armT += dt;
      const flown = s.everAir;
      if (flown && s.landT > P.DISARM_LAND) { disarm('Disarmed by landing'); s.everAir = false; if (s.mode.startsWith('AUTO')) setMode(c ? MODE_OF[P.FLTMODES[slot(c) - 1]] || 'POSCTL' : 'POSCTL'); }
      else if (!flown && s.armT > P.DISARM_PRFLT) disarm('Disarmed by auto preflight disarming');
    }
    if (air() && s.armed) s.everAir = true;
    // 퀵슈트 — 고정익 중 고도·자세
    if (fw() && on) {
      if (s.h < P.FW_MIN_ALT) quadchute('minimum altitude breached');
      else if (Math.abs(s.roll) > P.QC_R || Math.abs(s.pitch) > P.QC_P) quadchute('maximum attitude exceeded');
      else if (s.qcRef != null && s.qcRef - s.h > P.QC_ALT_LOSS) quadchute('loss of altitude');
    }
    // 쿼드 출력 — 천이는 transStep 이 믹서를 돌렸다. 쿼드는 자세 변화율만큼 앞뒤·좌우 차를 줘서 같은 믹서로
    if (on && s.vtol === 'MC' && !s.landed) {
      s.trq = lag(s.trq || 0, clamp((s.roll - (s.prevR ?? s.roll)) / dt * 0.004 + s.turbR * 0.02, -0.3, 0.3), 0.15, dt);
      s.tpq = lag(s.tpq || 0, clamp((s.pitch - (s.prevP ?? s.pitch)) / dt * 0.004 + s.turbP * 0.02, -0.3, 0.3), 0.15, dt);
      s.mot = mix(s.thr, s.trq, s.tpq).m;
    } else if (!/TRANSITION/.test(s.vtol) || !on) s.mot = null;
    s.prevR = s.roll; s.prevP = s.pitch;
    // 배터리
    const mcLoad = on && !fw() ? (s.landed ? (s.armed ? 0.12 : 0) : clamp(s.thr / P.THR_HOVER, 0, 2)) : 0;
    // 전력 기준 — 11/17 실비행 19편: 쿼드 호버 약 1110 W(47~54 A, 전압이 떨어질수록 전류가 는다), 8 m/s 전진은 수 % 적다
    const volt = P.CELLS * (3.6 + 0.6 * clamp(1 - s.mah / P.CAP, 0, 1)) - (s.cur || 0) * 0.008;   // 11/17: 81% 24.5 V · 46% 23.1 V · 17% 22.2 V (부하 중)
    const fwdRelief = 1 - 0.05 * Math.min(1, Math.hypot(s.vn - s.windN, s.ve - s.windE) / 8);
    const watts = 1110 * Math.pow(mcLoad, 1.5) * fwdRelief + 840 * Math.pow(s.push, 1.5);
    s.cur = !s.armed ? 0.5 : 1.5 + watts / Math.max(volt, 18);
    s.mah += s.cur * dt / 3.6;
    // 항적
    s.trackT += dt;
    if (air() && s.trackT > 0.5) { s.trackT = 0; s.track.push([...ll(), s.h]); if (s.track.length > 12000) s.track.splice(0, 1000); }
  }

  function mcStep(rs, ps, th, ys, dt) {
    const m = s.mode;
    if (s.landed && m !== 'STABILIZED' && !(th > 0.6 || m.startsWith('AUTO'))) { s.thr = 0.12; s.vu = 0; s.altHold = 0; return; }
    if (m === 'STABILIZED') {
      mcTilt(rs, ps, dt);
      s.yaw = (s.yaw + ys * P.MAN_Y * dt + 360) % 360;
      s.thr = stabThr(th);
      const tilt = Math.cos(s.roll * D2R) * Math.cos(s.pitch * D2R);
      s.vu += (G * (s.thr / P.THR_HOVER * tilt - 1) - 0.6 * s.vu) * dt;
      return;
    }
    if (m === 'ALTCTL' || m === 'POSCTL') {
      const z = th > 0.6 ? (th - 0.6) / 0.4 * P.Z_UP : th < 0.4 ? -(0.4 - th) / 0.4 * P.Z_DN : 0;
      if (z !== 0) { mcZ(z, dt); s.altHold = s.h; } else mcZ(clamp((s.altHold - s.h) / 1.5, -P.Z_DN, P.Z_UP), dt);
      s.yaw = (s.yaw + ys * P.MAN_Y * dt + 360) % 360;
      if (m === 'ALTCTL') mcTilt(rs, ps, dt);
      else {
        const c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R), f = ps * P.VEL_MAN, r = rs * P.VEL_MAN;
        mcVel(f * c - r * si, f * si + r * c, dt);
      }
      s.thr = P.THR_HOVER * (1 + s.vu * 0.05);
      return;
    }
    s.thr = P.THR_HOVER;
    if (m === 'AUTO.RTL') return mcRtl(dt);
    if (m === 'AUTO.MISSION') return misStep(dt);
    if (m === 'AUTO.LAND') { trajVel(0, 0, dt); s.vu = toward(s.vu, -landSpeed(), 1.0 * dt); return; }
    // AUTO.LOITER
    const L = s.loiter || { n: s.n, e: s.e, h: s.h };
    mcGoto(L.n, L.e, L.h, P.XY_CRUISE, dt);
  }

  function fwStep(rs, ps, th, ys, dt) {
    const m = s.mode;
    if (m === 'STABILIZED') {
      const tas = Math.hypot(s.vn - s.windN, s.ve - s.windE);
      s.roll = lag(s.roll, rs * P.R_LIM, 0.4, dt);
      s.pitch = lag(s.pitch, -ps * P.P_MAX + 2, 0.4, dt);
      s.yaw = (s.yaw + G * Math.tan(s.roll * D2R) / Math.max(tas, 5) * R2D * dt + 360) % 360;
      s.vu = lag(s.vu, tas * Math.sin((s.pitch - 2) * D2R), 0.8, dt);
      s.push = toward(s.push, th, 1.5 * dt);
      s.qcRef = s.h; s.altHold = s.h;
      fwSpeed(tas, dt);
      return;
    }
    if (m === 'ALTCTL' || m === 'POSCTL') {
      const climb = ps < 0 ? -ps * P.CLMB : ps > 0 ? -ps * P.SINK : 0;   // 스틱을 당기면 상승
      if (climb === 0) { if (s.altHold == null) s.altHold = s.h; } else s.altHold = s.h;
      const spd = th >= 0.5 ? P.TRIM + (th - 0.5) / 0.5 * (P.ASPD_MAX - P.TRIM) : P.ASPD_MIN + th / 0.5 * (P.TRIM - P.ASPD_MIN);
      let bank = rs * P.R_LIM;
      if (m === 'POSCTL') { if (rs === 0) { if (s.hdgHold == null) s.hdgHold = s.yaw; bank = wrap180(s.hdgHold - s.yaw) * 1.2; } else s.hdgHold = null; }
      fwFly(bank, climb || (s.altHold - s.h) / 5, spd, dt);
      if (climb === 0) s.qcRef = Math.max(s.qcRef ?? s.h, s.altHold); else s.qcRef = s.h;
      return;
    }
    if (m === 'AUTO.RTL') return fwRtl(dt);
    if (m === 'AUTO.MISSION') return misStep(dt);
    const L = s.loiter || { n: s.n, e: s.e, h: s.h };
    fwLoiter(L.n, L.e, L.h, P.LOITER_R, P.TRIM, dt);
  }

  // RTL — 쿼드: 50 m 로 올라 홈으로, 내려와 착륙 / 고정익: 홈 위 120 m 선회로 50 m 까지 내려와 역천이 후 착륙
  function mcRtl(dt) {
    const R = s.rtl || (s.rtl = { phase: 'climb' });
    const dist = Math.hypot(s.n, s.e);
    if (R.phase === 'climb') { trajVel(0, 0, dt); autoZ(P.RTL_ALT, dt); if (s.h >= P.RTL_ALT - 1 || dist < 10) { R.phase = 'home'; s.aligned = false; } return; }
    if (R.phase === 'home') { R.h = R.h ?? Math.max(s.h, dist < 10 ? s.h : P.RTL_ALT); const d = autoGoto(0, 0, R.h, P.XY_CRUISE, dt); if (d < 2 && Math.hypot(s.vn, s.ve) < 1.0) R.phase = 'land'; return; }
    trajVel(-s.n * 0.5, -s.e * 0.5, dt);
    s.vu = toward(s.vu, -landSpeed(), 1.0 * dt);
  }
  function fwRtl(dt) {
    const dist = Math.hypot(s.n, s.e), h = Math.max(P.RTL_ALT, s.h > P.RTL_ALT ? s.h : P.RTL_ALT);
    if (dist > P.RTL_LOITER_R * 1.5) { fwGoto(0, 0, h, P.TRIM, dt); s.qcRef = s.h; return; }
    fwLoiter(0, 0, P.RTL_DESCEND, P.RTL_LOITER_R, P.TRIM, dt); s.qcRef = s.h;
    if (Math.abs(s.h - P.RTL_DESCEND) < 3) { startTrans('MC', { n: 0, e: 0 }); s.rtl = { phase: 'home' }; }
  }

  // 미션 — 앱 미션 탭의 항목을 그대로 (22 이륙 · 16 경유 · 19 선회·호버 · 21 착륙 · 84/85 천이 · 178 속도)
  function misStep(dt) {
    const it = s.items, M = s.mis || (s.mis = { i: 0 });
    if (!it.length) { setMode('AUTO.LOITER'); return; }
    if (M.i >= it.length) { setMode('AUTO.LOITER'); say('Mission finished, loitering'); return; }
    const x = it[M.i], cmd = x.cmd, p = x.params || [];
    const pos = x.lat != null && x.lon != null && (x.lat || x.lon);
    const [tn, te] = pos ? ne(x.lat, x.lon) : [s.n, s.e];
    const alt = x.alt ?? s.h;
    const next = () => { M.i++; s.wpT = 0; s.wp = M.i; s.aligned = false; s.landing = false; s.landAlt = undefined; };
    s.wp = M.i;
    if (cmd === 178) { if (p[1] > 0) s.spdSp = p[1]; next(); return; }
    if (cmd === 84 || cmd === 85) {
      if (cmd === 84 && s.vtol === 'MC') startTrans('FW');
      else if (cmd === 85 && s.vtol === 'FW') startTrans('MC');
      if ((cmd === 84 && s.vtol === 'FW') || (cmd === 85 && s.vtol === 'MC')) next();
      else if (/TRANSITION/.test(s.vtol)) transStep(0, 0, 0.5, dt);
      return;
    }
    if (fw()) {
      const spd = s.spdSp >= P.ASPD_MIN ? s.spdSp : P.TRIM;
      if (cmd === 19) {
        fwLoiter(tn, te, alt, Math.abs(p[2] || 80), spd, dt);
        if (Math.hypot(tn - s.n, te - s.e) < Math.abs(p[2] || 80) * 1.3) { s.wpT += dt; if (s.wpT > (p[0] || 0)) next(); }
        return;
      }
      if (cmd === 21) { startTrans('MC', { n: tn, e: te }); return; }
      const d = fwGoto(tn, te, alt, spd, dt);
      s.qcRef = s.h;
      if (d < Math.max(P.NAV_ACC_RAD, 25)) next();
      return;
    }
    const spd = s.spdSp > 0 && s.spdSp < P.ASPD_MIN ? s.spdSp : P.XY_CRUISE;
    if (cmd === 22) {
      // 이륙 — 수직으로 오른 뒤(COM_SPOOLUP_TIME 뒤 출발) 이륙 좌표로 옮겨 간다 (mission.cpp)
      // 실비행 6편: 미션 시작 후 약 4.7 s 에 뜬다 — COM_SPOOLUP_TIME + 이륙 램프(MPC_TKO_RAMP_T) 앞부분
      if (s.landed && (s.spool = (s.spool || 0) + dt) < P.SPOOLUP + 0.8 * P.TKO_RAMP_T) { s.vu = 0; return; }
      if (!s.tkoUp) { trajVel(0, 0, dt); autoZ(alt, dt, true); if (s.h >= alt - P.MC_ALT_RAD) { s.tkoUp = true; s.aligned = false; } return; }
      const d = autoGoto(tn, te, alt, spd, dt);
      if (d < P.NAV_ACC_RAD) { s.tkoUp = false; s.spool = 0; next(); }
      return;
    }
    if (cmd === 21) {
      if (!s.landing) { const d = autoGoto(tn, te, s.landAlt ?? (s.landAlt = s.h), spd, dt); if (d < 2 && Math.hypot(s.vn, s.ve) < 1.0) s.landing = true; return; }
      trajVel((tn - s.n) * 0.5, (te - s.e) * 0.5, dt);
      s.vu = toward(s.vu, -landSpeed(), 1.0 * dt);
      return;
    }
    const d = autoGoto(tn, te, alt, spd, dt);
    if (d < P.NAV_ACC_RAD && Math.abs(alt - s.h) < P.MC_ALT_RAD + 0.4) {
      if (cmd === 19) { s.wpT += dt; if (s.wpT >= (p[0] || 0)) next(); } else next();
    }
  }

  const cosL = Math.cos(SIM_HOME.lat * D2R);
  const ll = () => [SIM_HOME.lat + s.n / 111320, SIM_HOME.lon + s.e / (111320 * cosL)];
  const ne = (lat, lon) => [(lat - SIM_HOME.lat) * 111320, (lon - SIM_HOME.lon) * 111320 * cosL];

  // 트래커 /api/live/state 의 d 와 같은 모양
  function state() {
    const [lat, lon] = ll(), on = s.armed && !s.kill, pct = clamp(100 * (1 - s.mah / P.CAP), 0, 100);
    const ch = s.rcLost ? null : s.ch, mc = on && s.vtol !== 'FW';
    const idle = on && s.vtol === 'MC' && s.landed ? 12 : 0;
    const mot = (i) => (mc && s.mot ? Math.round(s.mot[i] * 1000) / 10 : idle);
    const sv = !on || s.vtol === 'MC' ? { AR: 0, AL: 0, E1: 0, E2: 0, R: 0 } : (() => {
      const r = ch ? stick(ch, P.ROLL) : 0, p = ch ? stick(ch, P.PITCH) : 0, y = ch ? stick(ch, P.YAW) : 0;
      return { AR: r * 0.8, AL: r * 0.8, E1: -p * 0.8, E2: -p * 0.8, R: y * 0.8 };
    })();
    const tas = s.vtol === 'MC' || !on ? Math.hypot(s.vn - s.windN, s.ve - s.windE) * (s.landed ? 0 : 1) : Math.hypot(s.vn - s.windN, s.ve - s.windE);
    const mis = s.items.length;
    const x = s.mode === 'AUTO.MISSION' && s.items[s.wp];
    let wpDist = null;
    if (x && x.lat != null) { const [a, b] = ne(x.lat, x.lon); wpDist = Math.hypot(a - s.n, b - s.e); }
    const yaw = (s.yaw + 360) % 360;
    return {
      roll: s.roll + s.turbR, pitch: s.pitch + s.pdev + s.turbP, yaw, hdg: yaw, lat, lon, lat_src: 'gps_raw',
      alt: s.h, alt_msl: SIM_HOME.amsl + s.h, alt_src: 'baro', climb: s.vu,
      vx: s.vn, vy: s.ve, vz: -s.vu, groundspeed: Math.hypot(s.vn, s.ve), airspeed: s.landed ? 0.3 : tas,
      armed: s.armed, landed: s.landed ? 1 : 2, mode: s.kill ? 'TERMINATION' : s.mode, vtol: s.vtol,
      system_status: s.kill ? 8 : s.failsafe ? 5 : s.armed ? 4 : 3, rtl_auto: s.mode === 'AUTO.RTL' ? s.failsafe : undefined,
      batt_pct: Math.round(pct), volt: P.CELLS * (3.6 + 0.6 * pct / 100) - s.cur * 0.008, cur: s.cur, mah: Math.round(s.mah),
      fix: 3, sats: 28, eph: 0.4, eph_ekf: 0.3, rssi: ch ? 100 : 0,
      rc_chan: ch ? ch.slice() : null, rc_count: ch ? 16 : 0, rc_t: ch ? s.chWall : null,
      motors: { RF: mot(0), LF: mot(1), RB: mot(2), LB: mot(3) },
      cruise: on ? Math.round(s.push * 1000) / 10 : 0, servos: sv,
      throttle: Math.round((s.vtol === 'FW' ? s.push : s.thr) * 100),
      wp_seq: s.wp, wp_total: mis, wp_dist: wpDist, mis_state: s.mode === 'AUTO.MISSION' ? 2 : 1,
      prearm_ok: !s.kill, ekf: { attitude: true, vel_horiz: true, pos_horiz: true, pos_abs: true, alt: true },
      ekf_ratio: { vel: 0.1, pos: 0.1, alt: 0.1, mag: 0.1 }, vibe: [0.01, 0.01, 0.02], load: 40, aspd_temp: 18, aspd_temp_t: Date.now() / 1000,
    };
  }

  return { s, step, state, reset, home: SIM_HOME };
}
