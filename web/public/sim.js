// 연습 — 조종기(USB 조이스틱)로 가상 기체를 날린다. FC 에는 아무것도 보내지 않는다.
//
// 입력: RadioMaster Boxer(EdgeTX) USB 조이스틱 — 축 0~7 = CH1~8, 버튼 0~ = CH9~ (EdgeTX Classic), shadex/backend/pad.py.
// 기체 반응은 PX4 v1.17 의 모드 동작을 흉내 낸다. 값은 FC 파라미터 스냅샷
// (params/px4_params_20261116-200454-post-mfe.params) 과 실비행 로그 48편(2026-08-24~10-13)에서 왔다:
//   홈 35.18109, 128.55382 (해발 39 m) — 이륙 지점 중앙값
//   자세 지연 0.20 s · 속도 지연 0.3 s · 호버 전류 46 A (12.8 mAh/s) · 시작 전압 ~25 V
// 고정익·천이의 세로축(피치·고도·속도)은 고정익 6편 — 11/20(692·693·694, TRIM_PITCH 0)·11/23(697·698·701, 0.4, 학교) — 에서
// 식별·보정한 양력·항력·추력·피치 모멘트로 돌린다. 같은 조건으로 되풀이하면
//   천이: 11/20 8.8~9.7 s(실측 7.7~8.5) · 직후 고도 손실 15 m(실측 17) / 11/23 11.7~13.2 s(실측 12.8~15.1) · 직후 손실 2 m(실측 0~3)
//   역천이(11/23): 11.3 s · 155 m · 피치 −2.8~+8.5°(실측 10.5~11.2 s · 142~158 m · −2.6~+11.7°)
// 제어는 PX4 1.17 의 FW 레이트 제어(속도 배율² · TRIM_PITCH)·TECS·천이 그대로.
// 수동 비행은 PX4 1.17 소스 그대로 옮겼다 (2026-11-24): 쿼드 ALTCTL·POSCTL(스틱 expo·데드존·지면 감속·이륙 램프·가속 스틱·고도/위치 고정),
// 고정익 POSCTL·ALTCTL(롤 스틱 → 횡가속 · 기수 고정 + NPFG · 피치 스틱 → 상승률), 퀵슈트 판정(vtol_type.cpp), 스틱 개입(COM_RC_OVERRIDE).
// 검증은 tools/simcheck — 실비행 로그의 스틱·스위치를 그대로 넣어 10초 구간마다 비교한다 (쿼드 148구간 고도 0.1 m·위치 0.5 m,
// 고정익 116구간 고도 1.0 m·위치 7.3 m, 중앙값). 피토 오차(SIM_ASPD_K · SIM_DPRES_ERR)는 기본 0 — 재생·미션 검토에서만 넣는다.

export const SIM_HOME = { lat: 35.18109, lon: 128.55382, amsl: 39.3 };

const P = {
  // RC (RC_MAP_*, RCn_MIN/TRIM/MAX)
  ROLL: 1, PITCH: 2, THR: 3, YAW: 4, ARM: 5, FLTMODE: 6, TRANS: 8, KILL: 9,
  RC: { 1: [989, 1503, 2012], 2: [989, 1498, 2010], 3: [989, 989, 2012], 4: [989, 1500, 2012] },
  FLTMODES: [3, 8, 1, 2, 2, 5],           // COM_FLTMODE1~6 → MISSION STAB ALTCTL POSCTL POSCTL RTL
  SW_TH: 0.75,                            // RC_ARMSWITCH_TH · RC_KILLSWITCH_TH · RC_TRANS_TH
  RC_LOSS_T: 1.0,                         // COM_RC_LOSS_T → NAV_RCL_ACT=2 (RTL)
  RC_OVR: 1, STICK_OV: 30,                // COM_RC_OVERRIDE · COM_RC_STICK_OV
  DISARM_LAND: 2, DISARM_PRFLT: 10,
  // 멀티콥터
  THR_HOVER: 0.65, MAN_TILT: 35, TILT_AIR: 20, MAN_Y: 90, VEL_MAN: 5, ACC_HOR: 2, XY_CRUISE: 6,
  Z_UP: 3, Z_DN: 1.5, LAND_SPEED: 0.6, LAND_ALT2: 5, TKO_ALT: 20, NAV_ACC_RAD: 3,
  // 자동 비행 (미션·RTL) — FlightTaskAuto
  Z_AUTO_UP: 3, Z_AUTO_DN: 1.5, LAND_ALT1: 10, TKO_SPEED: 1, TKO_RAMP_T: 3, SPOOLUP: 1, YAWR_AUTO: 60, YAWA_AUTO: 20, YAW_ERR: 12, JERK_AUTO: 2, MC_ALT_RAD: 0.8,
  ATT_TAU: 0.22, VEL_TAU: 0.3, Z_TAU: 0.4,   // 자세 지연 — 11/17~11/23 쿼드 36편, 자세 목표 → 실제 0.20~0.25 s
  // 수동 비행 (PX4 1.17 FlightTaskManualAltitudeSmoothVel · ManualAcceleration · StickYaw · PositionControl)
  DZ: 0.1, ACC_UP: 4, ACC_DN: 3, JERK: 4.5, Z_P: 1, XY_P: 0.95, XY_VP: 1.8, XY_VI: 0.4, XY_VD: 0.2, XY_VMAX: 8, Y_TAU: 0.08, HOLD_Z: 0.6,
  // 고정익
  STALL: 10, ASPD_MIN: 15, TRIM: 20, ASPD_MAX: 25, R_LIM: 27, P_MAX: 20, CLMB: 2, SINK: 5, THR_TRIM: 0.55,
  TRIM_PITCH: 0.4, PR_P: 0.08, PR_I: 0.1, PR_IMAX: 0.4, PR_FF: 0.5, P_TC: 0.4, P_RMAX: 60, P_MIN: -25, THR_MAX: 1, THR_MIN: 0,
  SINK_MIN: 2, ALT_TC: 5, TAS_TC: 5, SPDW: 0.8, T_PDAMP: 0.1, T_IPIT: 0.1, T_TDAMP: 0.05, T_TI: 0.02,
  // 쿼드 자세·수직속도 — 천이 중 쿼드 몫 (MC_PITCH_P · MC_PITCHRATE_* · MPC_Z_VEL_*_ACC · MPC_THR_MIN)
  MC_P: 4, MC_RP: 0.15, MC_RI: 0.2, MC_RD: 0.003, ZV_P: 4, ZV_I: 2, THR_MIN_MC: 0.12,
  LOITER_R: 120,
  // 고정익 수동 (PX4 1.17 FixedWingModeManager · FwLateralLongitudinalControl · NPFG)
  CLMB_R: 2, SINK_R: 2, HRATE_FF: 0.3, RLL2THR: 15, R_TC: 0.4, R_RMAX: 70, R_SLEW: 90, NPFG_P: 10, NPFG_D: 0.7,
  // VTOL
  ARSP_TRANS: 17, ARSP_BLEND: 8, F_TR_OL_TM: 10, QC_T_ALT_LOSS: 20, F_TRANS_THR: 0.6, PSHER_SLEW: 0.15, TRANS_MIN_TM: 2, TRANS_TIMEOUT: 15,
  B_DEC: 1.5, B_DEC_I: 0.1, B_TRANS_DUR: 20, B_TRANS_RAMP: 3, PSP_OFF: 0, FW_MIN_ALT: 15, QC_P: 35, QC_R: 45, QC_ALT_LOSS: 15,
  RTL_ALT: 50, RTL_DESCEND: 50, RTL_LOITER_R: 120,
  // 피토 오차 — ASPD_K 실제 공기속도 / FC 교정 대기속도(1 = 정확, 고정익 6편 1.00~1.11), DPRES_ERR 차압 영점 오차 Pa
  //   (+ 면 낮게 읽는다: 11/23 +6~+17 → 천이가 늦게 끝남, 11/20 −20 → 일찍 끝남. 영점은 온도로 1 °C 당 약 2.5 Pa 움직인다)
  ASPD_K: 1, DPRES_ERR: 0,
  // 배터리 6S 16000 mAh
  CAP: 16000, CELLS: 6, R_BAT: 0.0137,   // 내부저항 Ω — 11월 18편 회귀 (방전 기울기 0.19 V / 1000 mAh, 잔차 0.09 V)
};
const G = 9.81, D2R = Math.PI / 180, R2D = 180 / Math.PI;
let MC_DRAG = 0;
// 쿼드 전진 항력 (단위 질량, 1/s) — 11/17~11/23 쿼드 20편(대지속도 p95 2 m/s 이상): 추력 수평 성분 − 가속 = k × (속도 − 바람), k 0.06~0.12 · 중앙 0.08
const derive = () => { MC_DRAG = 0.08; };
derive();
// FC 파라미터 이름 → P. 앱 백엔드 /api/sim/params 가 저장소의 최신 스냅샷(params/px4_params_*.params)을 준다
const PMAP = {
  RC_MAP_ROLL: 'ROLL', RC_MAP_PITCH: 'PITCH', RC_MAP_THROTTLE: 'THR', RC_MAP_YAW: 'YAW', RC_MAP_ARM_SW: 'ARM',
  RC_MAP_FLTMODE: 'FLTMODE', RC_MAP_TRANS_SW: 'TRANS', RC_MAP_KILL_SW: 'KILL', RC_ARMSWITCH_TH: 'SW_TH',
  COM_RC_LOSS_T: 'RC_LOSS_T', COM_RC_OVERRIDE: 'RC_OVR', COM_RC_STICK_OV: 'STICK_OV', COM_DISARM_LAND: 'DISARM_LAND', COM_DISARM_PRFLT: 'DISARM_PRFLT',
  MPC_THR_HOVER: 'THR_HOVER', MPC_MAN_TILT_MAX: 'MAN_TILT', MPC_TILTMAX_AIR: 'TILT_AIR', MPC_MAN_Y_MAX: 'MAN_Y',
  MPC_VEL_MANUAL: 'VEL_MAN', MPC_ACC_HOR: 'ACC_HOR', MPC_XY_CRUISE: 'XY_CRUISE', MPC_Z_VEL_MAX_UP: 'Z_UP',
  MPC_Z_VEL_MAX_DN: 'Z_DN', MPC_LAND_SPEED: 'LAND_SPEED', MPC_LAND_ALT2: 'LAND_ALT2', MIS_TAKEOFF_ALT: 'TKO_ALT',
  NAV_ACC_RAD: 'NAV_ACC_RAD', MPC_Z_V_AUTO_UP: 'Z_AUTO_UP', MPC_Z_V_AUTO_DN: 'Z_AUTO_DN', MPC_LAND_ALT1: 'LAND_ALT1', MPC_TKO_SPEED: 'TKO_SPEED',
  MAN_DEADZONE: 'DZ', MPC_ACC_UP_MAX: 'ACC_UP', MPC_ACC_DOWN_MAX: 'ACC_DN', MPC_JERK_MAX: 'JERK', MPC_Z_P: 'Z_P', MPC_XY_P: 'XY_P',
  MPC_XY_VEL_P_ACC: 'XY_VP', MPC_XY_VEL_I_ACC: 'XY_VI', MPC_XY_VEL_D_ACC: 'XY_VD', MPC_XY_VEL_MAX: 'XY_VMAX', MPC_MAN_Y_TAU: 'Y_TAU', MPC_HOLD_MAX_Z: 'HOLD_Z',
  MPC_TKO_RAMP_T: 'TKO_RAMP_T', COM_SPOOLUP_TIME: 'SPOOLUP', MPC_YAWRAUTO_MAX: 'YAWR_AUTO', MPC_YAWRAUTO_ACC: 'YAWA_AUTO', MIS_YAW_ERR: 'YAW_ERR', MPC_JERK_AUTO: 'JERK_AUTO', NAV_MC_ALT_RAD: 'MC_ALT_RAD', FW_AIRSPD_STALL: 'STALL', FW_AIRSPD_MIN: 'ASPD_MIN', FW_AIRSPD_TRIM: 'TRIM',
  FW_AIRSPD_MAX: 'ASPD_MAX', FW_R_LIM: 'R_LIM', FW_P_LIM_MAX: 'P_MAX', FW_T_CLMB_MAX: 'CLMB', FW_T_SINK_MAX: 'SINK',
  FW_THR_TRIM: 'THR_TRIM', NAV_LOITER_RAD: 'LOITER_R', FW_PSP_OFF: 'PSP_OFF',
  VT_ARSP_TRANS: 'ARSP_TRANS', VT_ARSP_BLEND: 'ARSP_BLEND', VT_F_TR_OL_TM: 'F_TR_OL_TM', VT_QC_T_ALT_LOSS: 'QC_T_ALT_LOSS', VT_F_TRANS_THR: 'F_TRANS_THR', VT_PSHER_SLEW: 'PSHER_SLEW', VT_TRANS_MIN_TM: 'TRANS_MIN_TM',
  VT_TRANS_TIMEOUT: 'TRANS_TIMEOUT', VT_B_DEC_MSS: 'B_DEC', VT_B_DEC_I: 'B_DEC_I', VT_B_TRANS_DUR: 'B_TRANS_DUR',
  VT_B_TRANS_RAMP: 'B_TRANS_RAMP', VT_FW_MIN_ALT: 'FW_MIN_ALT', VT_FW_QC_P: 'QC_P', VT_FW_QC_R: 'QC_R', VT_QC_ALT_LOSS: 'QC_ALT_LOSS',
  TRIM_PITCH: 'TRIM_PITCH', FW_PR_P: 'PR_P', FW_PR_I: 'PR_I', FW_PR_IMAX: 'PR_IMAX', FW_PR_FF: 'PR_FF', FW_P_TC: 'P_TC',
  FW_P_RMAX_POS: 'P_RMAX', FW_P_LIM_MIN: 'P_MIN', FW_THR_MAX: 'THR_MAX', FW_THR_MIN: 'THR_MIN', FW_T_SINK_MIN: 'SINK_MIN',
  FW_T_ALT_TC: 'ALT_TC', FW_T_TAS_TC: 'TAS_TC', FW_T_SPDWEIGHT: 'SPDW', FW_T_PTCH_DAMP: 'T_PDAMP', FW_T_I_GAIN_PIT: 'T_IPIT',
  FW_T_THR_DAMPING: 'T_TDAMP', FW_T_THR_INTEG: 'T_TI', MC_PITCH_P: 'MC_P', MC_PITCHRATE_P: 'MC_RP', MC_PITCHRATE_I: 'MC_RI',
  MC_PITCHRATE_D: 'MC_RD', MPC_Z_VEL_P_ACC: 'ZV_P', MPC_Z_VEL_I_ACC: 'ZV_I', MPC_THR_MIN: 'THR_MIN_MC',
  FW_T_CLMB_R_SP: 'CLMB_R', FW_T_SINK_R_SP: 'SINK_R', FW_T_HRATE_FF: 'HRATE_FF', FW_T_RLL2THR: 'RLL2THR', FW_R_TC: 'R_TC', FW_R_RMAX: 'R_RMAX', FW_PN_R_SLEW_MAX: 'R_SLEW',
  NPFG_PERIOD: 'NPFG_P', NPFG_DAMPING: 'NPFG_D', SIM_ASPD_K: 'ASPD_K', SIM_DPRES_ERR: 'DPRES_ERR', RTL_RETURN_ALT: 'RTL_ALT', RTL_DESCEND_ALT: 'RTL_DESCEND', RTL_LOITER_RAD: 'RTL_LOITER_R', BAT1_CAPACITY: 'CAP', BAT1_N_CELLS: 'CELLS',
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
// 기체 고유값 — 파라미터에 없는 것. 11/20 고정익 로그에서 회귀로 뽑고, 11/20·11/23 천이 6편과 11/23 역천이 3편 궤적에 맞춰 보정했다 (단위 질량당).
//   양력 CL = CLA·(받음각 + IW), 상한 CLMAX(날개 59 dm² · 6.5 kg) · 항력 CD0 + K_IND·CL² · 쿼드 로터 항력 C_ROT·쿼드출력·전진속도(역천이 C_ROT_BT)
//   크루즈 가속 (TP_A + TP_B·속도)·출력² · 피치 각가속 = KMC·쿼드토크 + 동압·(KE·엘리베이터 + CM0 + CMA·받음각) − CQ·피치율·속도 + KP·크루즈
//   수평 비행 균형 엘리베이터 −CM0/KE = 0.45 — 11/20 실측 피치 토크 중앙값 0.44~0.49, 11/23(트림 0.4) 순항 0.39~0.52
const AERO = { S_M: 0.59 / 6.5, CLA: 3.155, IW: 5.96 * D2R, CLMAX: 1.4, CD0: 0.073, K_IND: 0.057, C_ROT: 0.046, C_ROT_BT: 0.046,
  TP_A: 7.81, TP_B: -0.037, KMC: 24.4, KE: 0.05365, CM0: -0.02427, CMA: -0.0111, CQ: 0.17, KP: 0.37, RHO: 1.225 };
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

// 연습 탭 미션 재생 — 스틱 가운데, 스로틀 아래, 모드 스위치 = MISSION 칸, 천이·킬 꺼짐. MISSION 칸이 없으면 null
export function missionCh(armUp) {
  const i = P.FLTMODES.indexOf(3);
  if (i < 0) return null;
  const c = Array(16).fill(1500);
  c[P.THR - 1] = P.RC[P.THR][0];
  c[P.ARM - 1] = armUp ? 2011 : 988;
  c[P.FLTMODE - 1] = Math.round(1500 + (i / 5 * 2 - 1) * 500);   // rc_update.cpp 6칸의 가운데
  c[P.TRANS - 1] = 988;
  if (P.KILL) c[P.KILL - 1] = 988;
  return c;
}

// 로그 재생 검증용 (tools/simcheck) — 가상 기체를 기록된 한 순간의 상태에 놓고 제어기 기억을 그 상태에서 새로 시작한다
export function syncTo(sim, x) {
  const s = sim.s;
  Object.assign(s, { n: x.n, e: x.e, h: x.h, vn: x.vn, ve: x.ve, vu: x.vu, yaw: x.yaw, roll: x.roll, pitch: x.pitch,
    armed: true, kill: false, landed: false, everAir: true, rcLost: false, failsafe: false, vtol: x.vtol, mode: x.mode,
    holdN: x.n, holdE: x.e, holdH: x.h, altHold: x.h, hdgHold: x.vtol === 'FW' ? x.yaw : null, qcRef: null, altRef: x.h, trDoneT: null, spdSp: P.TRIM,
    tecs: null, mot: null, q: 0, qd: 0, fwI: 0, mcI: 0, vzI: 0, tmc: 0, tfw: P.TRIM_PITCH, ias: x.ias || 0,
    pushA: x.vtol === 'FW' ? P.THR_TRIM : 0, push: x.vtol === 'FW' ? P.THR_TRIM : 0, thz: x.vtol === 'FW' ? 0 : P.THR_HOVER, thr: P.THR_HOVER,
    ch: x.ch, chT: s.clock || 0, prevSlot: slot(x.ch), prevArm: sw(x.ch, P.ARM), prevTrans: sw(x.ch, P.TRANS), mc: null, fwc: null, rollRate: 0 });
  if (x.vtol === 'FW') {   // 고정익 — 엘리베이터·레이트 적분기를 수평 균형값에서 (피치 모멘트 0: KE·el + CM0 + CMA·받음각 = 0)
    const ias = Math.max(x.ias || P.TRIM, P.STALL), alpha = x.pitch * D2R - Math.atan2(x.vu, ias * P.ASPD_K);
    const el = clamp(-(AERO.CM0 + AERO.CMA * alpha) / AERO.KE, -1, 1), sc = P.TRIM / ias;
    s.tfw = el; s.fwI = clamp(el / (sc * sc) - P.TRIM_PITCH, -P.PR_IMAX, P.PR_IMAX);
  }
}

// ── 가상 기체 ────────────────────────────────────────────────────────
export function createSim() {
  const s = {
    n: 0, e: 0, h: 0, vn: 0, ve: 0, vu: 0, roll: 0, pitch: 0, yaw: 0, yawRate: 0,
    armed: false, kill: false, landed: true, mode: 'POSCTL', vtol: 'MC', trT: 0, push: 0, thr: 0,
    mah: 0, cur: 0, armT: 0, landT: 0, rcLost: false, rcLostT: 0, failsafe: false, prevSlot: null, prevArm: null,
    prevTrans: false, holdN: 0, holdE: 0, holdH: 0, hdgHold: null, altHold: 0, spdSp: P.TRIM,
    rtl: null, mis: null, wp: 0, wpT: 0, loiter: null, qcRef: null, msgs: [], track: [], trackT: 0, ch: null, chT: 0,
    windN: 0, windE: 0, gN: 0, gE: 0, wDir: WIND.dir, turbR: 0, turbP: 0, q: 0, qd: 0, mcI: 0, vzI: 0, fwI: 0, tmc: 0, thz: 0, tfw: 0, pushA: 0, ias: 0, accAlong: 0, dec: 0, tecs: null, mot: null, btT: null, trH0: 0, items: [],
  };
  const say = (text, sev = 6) => { s.msgs.push({ t: Date.now() / 1000, sev, text }); if (s.msgs.length > 40) s.msgs.shift(); };
  const air = () => !s.landed;
  const fw = () => s.vtol === 'FW';
  const setMode = (m, why) => {
    if (m === s.mode) return;
    s.mode = m; s.failsafe = !!why;
    if (why) say(why, 4);
    s.holdN = s.n; s.holdE = s.e; s.holdH = s.h; s.hdgHold = null; s.altHold = s.h;
    s.tN = s.tE = undefined; s.taN = s.taE = 0; s.mc = null; s.fwc = null;   // 자동 비행 궤적은 지금 속도에서 새로 시작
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
    s.vtol = 'MC'; s.push = 0; s.qcRef = null; s.altRef = null; s.trDoneT = null; s.tecs = null; s.btT = null; s.altHold = s.h; say(`Quadchute: ${why}`, 2);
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
  // ── 수동 비행 (ALTCTL·POSCTL) — PX4 1.17 그대로. 11/17~11/23 쿼드 비행의 FC 목표값(trajectory_setpoint)과 맞춰 봤다 ──
  // 스틱: 데드존 MAN_DEADZONE 뒤 expo 0.6 (Sticks.hpp). 스로틀은 가운데가 0
  const expoDz = (x) => { const a = Math.abs(x); if (a <= P.DZ) return 0; const y = Math.sign(x) * (a - P.DZ) / (1 - P.DZ); return 0.4 * y + 0.6 * y * y * y; };
  const interp = (x, x0, x1, y0, y1) => x <= x0 ? y0 : x >= x1 ? y1 : y0 + (y1 - y0) * (x - x0) / (x1 - x0);
  const mcCtl = () => s.mc || (s.mc = { vz: s.vu, az: 0, zSp: s.h, zLock: false, vn: s.vn, ve: s.ve, an: 0, ae: 0, bb: 1, lock: null,
    iN: 0, iE: 0, fbN: s.vn, fbE: s.ve, yawSp: null, yr: 0, yrA: 0, azA: 0, tko: s.landed ? 'ready' : 'flight', ramp: 0 });
  // 수직 — 스틱 → 목표 상승률(지면 가까이 MPC_LAND_ALT1~2 에서 MPC_TKO_SPEED·MPC_LAND_SPEED 로 줄인다) → VelocitySmoothing(가속·저크 한도)
  //   → 고도 고정(스틱 가운데 + 수직속도 < MPC_HOLD_MAX_Z) → 위치·속도 제어(MPC_Z_P · MPC_Z_VEL_P_ACC). 이륙은 Takeoff.cpp 램프
  function manZ(th, dt) {
    const C = mcCtl(), x = expoDz(th * 2 - 1);
    const hgl = Math.max(s.h, 0);
    const up = interp(hgl, P.LAND_ALT2, P.LAND_ALT1, P.TKO_SPEED, P.Z_UP), dn = interp(hgl, P.LAND_ALT2, P.LAND_ALT1, P.LAND_SPEED, P.Z_DN);
    const vsp = clamp(x * (x < 0 ? P.Z_DN : P.Z_UP), -dn, up);
    const dv = vsp - C.vz, aw = Math.sign(dv) * Math.min(dv > 0 ? P.ACC_UP : P.ACC_DN, Math.sqrt(2 * P.JERK * Math.abs(dv)));
    C.az = toward(C.az, aw, P.JERK * dt);
    const v1 = C.vz + C.az * dt;
    if ((vsp - v1) * dv <= 0) { C.vz = vsp; C.az = 0; } else C.vz = v1;
    // 고도 고정
    if (x === 0 && Math.abs(s.vu) < P.HOLD_Z) { if (!C.zLock) { C.zLock = true; C.zSp = s.h; } }
    else { if (C.zLock) C.zSp = s.h; C.zLock = false; }
    if (!C.zLock) C.zSp += C.vz * dt;
    // 이륙 — 시동 후 COM_SPOOLUP_TIME, 스로틀 65 % 위면 MPC_TKO_RAMP_T 동안 상승 한도를 −g/MPC_Z_VEL_P_ACC 에서 올린다
    if (C.tko === 'ready' && s.armT >= P.SPOOLUP && th * 2 - 1 > 0.3) { C.tko = 'ramp'; C.ramp = 0; }
    let upLim = up;
    const v0 = -G / Math.max(P.ZV_P, 0.01);
    if (C.tko === 'ready') upLim = v0;
    else if (C.tko === 'ramp') { C.ramp = Math.min(1, C.ramp + dt / Math.max(P.TKO_RAMP_T, dt)); upLim = v0 + C.ramp * (up - v0); if (C.ramp >= 1) C.tko = 'flight'; }
    if (C.tko !== 'flight') { C.zSp = s.h; C.vz = Math.min(C.vz, Math.max(upLim, 0)); }
    const vcmd = clamp(C.vz + P.Z_P * (C.zSp - s.h), -P.Z_DN, Math.min(upLim, P.Z_UP));
    // 기체 — 속도 오차 × MPC_Z_VEL_P_ACC + 목표 가속, 추력 지연 0.1 s
    C.azA = lag(C.azA, clamp(C.az + P.ZV_P * (vcmd - s.vu), -G, G), 0.1, dt);
    s.vu += C.azA * dt;
    if (s.landed && s.vu < 0) s.vu = 0;
  }
  // 기수 — 스틱(expo) × MPC_MAN_Y_MAX, MPC_MAN_Y_TAU 저역통과. 가운데면 그 기수를 붙잡는다 (StickYaw)
  function manYaw(ys, dt) {
    const C = mcCtl();
    C.yr = lag(C.yr, expoDz(ys) * P.MAN_Y, Math.max(P.Y_TAU, 1e-3), dt);
    if (Math.abs(C.yr) > 1e-3) C.yawSp = null; else if (C.yawSp == null) C.yawSp = s.yaw;
    const want = C.yawSp == null ? C.yr : clamp(wrap180(C.yawSp - s.yaw) * 2, -P.MAN_Y, P.MAN_Y);   // MC_YAW_P 2
    C.yrA = lag(C.yrA, want, 0.35, dt);   // 11/17·11/23 쿼드: 스틱 → 기수 회전율 지연 0.35 s
    s.yaw = (s.yaw + C.yrA * dt + 360) % 360;
  }
  // 수평 POSCTL — MPC_POS_MODE 4 (StickAccelerationXY): 스틱 = 가속, 속도에 비례한 가상 항력으로 MPC_VEL_MANUAL 에서 멈추고
  //   스틱을 놓으면 항력을 키워 세운 뒤 그 자리를 붙잡는다. 위치·속도 제어(MPC_XY_P · MPC_XY_VEL_*_ACC)가 기울기를 낸다
  function manXY(rs, ps, dt) {
    const C = mcCtl();
    let sx = expoDz(ps), sy = expoDz(rs);
    const L = Math.hypot(sx, sy); if (L > 1) { sx /= L; sy /= L; }
    const yr = (C.yawSp ?? s.yaw) * D2R, cy = Math.cos(yr), sy_ = Math.sin(yr);
    const accSc = 2 * P.ACC_HOR, stick0 = sx === 0 && sy === 0;
    let an = (sx * cy - sy * sy_) * accSc, ae = (sx * sy_ + sy * cy) * accSc;
    C.bb = lag(C.bb, stick0 ? Math.max(2, Math.sqrt(P.VEL_MAN)) : 1, 0.8, dt);
    const dc = accSc / P.VEL_MAN * C.bb, vl = Math.hypot(C.vn, C.ve), sq = vl < 1 ? Math.sqrt(vl) : vl, bs = clamp(C.bb - 1, 0, 1);
    const un = vl > 1e-6 ? C.vn / vl : 0, ue = vl > 1e-6 ? C.ve / vl : 0;
    let dN = dc * (bs * un * sq + (1 - bs) * C.vn), dE = dc * (bs * ue * sq + (1 - bs) * C.ve);
    if ((stick0 || Math.sign(C.an) !== Math.sign(an) || Math.sign(C.ae) !== Math.sign(ae)) && vl * vl < (dN * dN + dE * dE) * dt * dt) { dN = 0; dE = 0; C.vn = 0; C.ve = 0; }
    an -= dN; ae -= dE;
    const jn = an - C.an, je = ae - C.ae, jl = Math.hypot(jn, je) || 1;
    an = C.an + clamp(jn, -Math.abs(jn / jl) * P.JERK * dt, Math.abs(jn / jl) * P.JERK * dt);
    ae = C.ae + clamp(je, -Math.abs(je / jl) * P.JERK * dt, Math.abs(je / jl) * P.JERK * dt);
    const amax = G * Math.tan(P.TILT_AIR * D2R), al = Math.hypot(an, ae);
    if (al > amax) { an *= amax / al; ae *= amax / al; }
    C.vn += an * dt; C.ve += ae * dt; C.an = an; C.ae = ae;
    const moving = C.vn * C.vn + C.ve * C.ve > 1e-9;
    if (!moving && !C.lock) C.lock = [s.n, s.e];
    if (moving && C.lock) { C.lock = null; C.vn = C.fbN; C.ve = C.fbE; }
    let vN = C.vn, vE = C.ve;
    if (C.lock) { vN += P.XY_P * (C.lock[0] - s.n); vE += P.XY_P * (C.lock[1] - s.e); }
    const vv = Math.hypot(vN, vE); if (vv > P.XY_VMAX) { vN *= P.XY_VMAX / vv; vE *= P.XY_VMAX / vv; }
    C.fbN = vN; C.fbE = vE;
    mcAcc(an, ae, vN, vE, dt);
  }
  // 속도 제어(PositionControl) + 기체 — 목표 가속 + P·I·D → 기울기(MPC_TILTMAX_AIR) → 자세 지연 → 추력 수평 성분 − 공기 항력
  function mcAcc(aN, aE, vN, vE, dt) {
    const C = mcCtl(), eN = vN - s.vn, eE = vE - s.ve, amax = G * Math.tan(P.TILT_AIR * D2R);
    C.iN = clamp(C.iN + P.XY_VI * eN * dt, -amax, amax); C.iE = clamp(C.iE + P.XY_VI * eE * dt, -amax, amax);
    let cn = aN + P.XY_VP * eN + C.iN - P.XY_VD * (C.axN || 0), ce = aE + P.XY_VP * eE + C.iE - P.XY_VD * (C.axE || 0);
    const cl = Math.hypot(cn, ce); if (cl > amax) { cn *= amax / cl; ce *= amax / cl; }
    mcPlant(cn, ce, dt);
  }
  function mcPlant(cn, ce, dt) {
    const C = mcCtl(), c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R);
    s.pitch = lag(s.pitch, -Math.atan((cn * c + ce * si) / G) * R2D, P.ATT_TAU, dt);
    s.roll = lag(s.roll, Math.atan((-cn * si + ce * c) / G) * R2D, P.ATT_TAU, dt);
    const tf = G * Math.tan(-s.pitch * D2R), tr = G * Math.tan(s.roll * D2R);
    const axN = tf * c - tr * si - MC_DRAG * (s.vn - s.windN), axE = tf * si + tr * c - MC_DRAG * (s.ve - s.windE);
    C.axN = axN; C.axE = axE;
    s.vn += axN * dt; s.ve += axE * dt;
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
  function autoGoto(tn, te, th, spd, dt, dec = 1.3, kp = 0.6) {
    const dn = tn - s.n, de = te - s.e, dist = Math.hypot(dn, de);
    if (dist > P.NAV_ACC_RAD) { if (autoYaw(Math.atan2(de, dn) * R2D, dt)) s.aligned = true; } else s.yawR = 0;
    const go = s.aligned || dist <= P.NAV_ACC_RAD;
    // 감속 — 실비행(11/17 656·658): 8 m/s 에서 약 25 m 앞부터 줄이고(≈1.3 m/s²) 마지막 몇 m 는 거리에 비례해 다가간다
    const v = go ? Math.min(spd, Math.sqrt(2 * dec * Math.max(0, dist - 0.5)), kp * dist) : 0;
    trajVel(dist > 0.1 ? dn / dist * v : 0, dist > 0.1 ? de / dist * v : 0, dt);
    autoZ(th, dt);
    return dist;
  }
  // 고정익 — 경사각·상승률·속도 목표. 피치·크루즈는 TECS(PX4 1.17 TECS.cpp)가 정하고 세로축은 lonStep 이 돌린다
  function fwFly(bank, climb, spd, dt) {
    const tas = Math.max(Math.hypot(s.vn - s.windN, s.ve - s.windE), 5);
    // 롤 — FW 자세 제어: 오차 / FW_R_TC 를 FW_R_RMAX 로 자른 롤 속도, 레이트 제어 지연 0.08 s
    s.rollRate = lag(s.rollRate || 0, clamp((clamp(bank, -P.R_LIM, P.R_LIM) - s.roll) / P.R_TC, -P.R_RMAX, P.R_RMAX), 0.08, dt);
    s.roll += s.rollRate * dt;
    s.yawRate = G * Math.tan(s.roll * D2R) / tas * R2D;
    s.yaw = (s.yaw + s.yawRate * dt + 360) % 360;
    const t = tecs(clamp(climb, -P.SINK, P.CLMB), clamp(spd, P.ASPD_MIN, P.ASPD_MAX), dt);
    lonStep(dt, { w: 0, fw: true, sp: t.pitch, push: t.thr });
  }
  // TECS — 높이 변화율·속도 목표 → 피치 목표·크루즈 출력 (FW_T_* 그대로). 천이 직후 1초는 크루즈를 천이 값에서 넘겨받는다
  function tecs(hdotSp, tasSp, dt) {
    const T = s.tecs || (s.tecs = { pi: 0, ti: 0, ste: 0, t: 1, push0: s.push });   // 적분기는 0 에서 (11/20 로그: 천이 직후 pitch_integ 0.001)
    const tas = Math.max(s.ias, 1), tmin = P.ASPD_MIN;
    const spe = hdotSp * G, ske = tas * clamp((tasSp - tas) / P.TAS_TC, -2, 2);
    const speE = s.vu * G, skeE = tas * s.accAlong;
    let wspe = clamp(2 - P.SPDW, 0, 2), wske = clamp(P.SPDW, 0, 2);
    const und = tas < 0.9 * tmin ? clamp((0.9 * tmin - tas) / (0.15 * tmin), 0, 1) : 0;   // 저속 — 속도 우선·최대 출력
    if (und > 0) { wske = 2 * und + wske * (1 - und); wspe *= 1 - und; }
    const sebSp = spe * wspe - ske * wske, sebE = speE * wspe - skeE * wske;
    const pitch = clamp(((sebSp - sebE) * P.T_PDAMP + sebSp) / (tas * G) + T.pi, P.P_MIN * D2R, P.P_MAX * D2R);
    let pin = (sebSp - sebE) * P.T_IPIT / (Math.max(tas, tmin) * G);
    if (pitch >= P.P_MAX * D2R) pin = Math.min(pin, 0);
    if (pitch <= P.P_MIN * D2R) pin = Math.max(pin, 0);
    T.pi += pin * dt;
    const steMax = G * P.CLMB, steMin = -G * P.SINK_MIN;
    // 선회 — 유도항력 몫만큼 에너지율 목표를 올린다 (FW_T_RLL2THR × (하중배수 − 1), TECS.cpp)
    const steSp = clamp(spe + ske + P.RLL2THR * (1 / Math.max(Math.cos(s.roll * D2R), 0.1) - 1), steMin, steMax);
    T.ste += (speE + skeE - T.ste) * Math.min(1, dt / 0.2);
    const tp = steSp >= 0 ? P.THR_TRIM + steSp * (P.THR_MAX - P.THR_TRIM) / steMax : P.THR_TRIM - steSp * (P.THR_TRIM - P.THR_MIN) / steMin;
    const k2t = 1 / (steMax - steMin);
    let thr = clamp(und * P.THR_MAX + (1 - und) * ((steSp - T.ste) * P.T_TDAMP * k2t + tp + T.ti), P.THR_MIN, P.THR_MAX);
    let ti = (steSp - T.ste) * P.T_TI * dt * k2t * (1 - und);
    if (thr >= P.THR_MAX) ti = Math.min(ti, 0);
    if (thr <= P.THR_MIN) ti = Math.max(ti, 0);
    T.ti += ti;
    T.t = Math.min(1, T.t + dt);
    return { pitch: pitch * R2D, thr: T.t * thr + (1 - T.t) * T.push0 };
  }
  // 세로축 — 앞으로 속도(공기 기준)·상승률·피치·피치율. 쿼드(비중 w)·엘리베이터·크루즈가 함께 낸다. 5 ms 로 쪼개 돈다.
  //   o.sp 피치 목표(°, 쿼드·고정익 공통), o.push 크루즈 명령, o.coll 쿼드 출력(없으면 수직속도 o.vz 를 잡는다), o.fw 엘리베이터, o.bt 역천이
  function lonStep(dt, o) {
    const A = AERO, c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R), lc = Math.cos(s.roll * D2R);
    let fwd = (s.vn - s.windN) * c + (s.ve - s.windE) * si;
    const side0 = -(s.vn - s.windN) * si + (s.ve - s.windE) * c;
    const n = Math.max(1, Math.ceil(dt / 0.005)), h = dt / n;
    let mot = null;
    for (let i = 0; i < n; i++) {
      const th = s.pitch * D2R, V = Math.hypot(fwd, s.vu);
      const alpha = V > 0.3 ? th - Math.atan2(s.vu, fwd) : 0;
      const qb = 0.5 * A.RHO * V * V, ub = fwd * Math.cos(th) + s.vu * Math.sin(th);
      const ut = ub > 0 ? ub * Math.cos(Math.min(Math.abs(alpha), 1.2)) : 0;
      s.ias = Math.sqrt(Math.max(0, ut * ut - 2 * P.DPRES_ERR / A.RHO)) / P.ASPD_K;   // FC 가 읽는 값
      // 쿼드 — 자세(MC_PITCH_P → MC_PITCHRATE_*)·수직속도(MPC_Z_VEL_*_ACC). 실제로는 비중 w 만큼만 나간다 (airmode 믹서)
      let tau = 0, coll = 0;
      if (o.w > 0) {
        const e = P.MC_P * (o.sp * D2R - th) - s.q;
        s.mcI = clamp(s.mcI + P.MC_RI * e * h, -0.3, 0.3);
        const tv = clamp(P.MC_RP * e + s.mcI - P.MC_RD * s.qd, -1, 1);
        let cv = o.coll;
        if (cv == null) {
          const ve = (o.vz || 0) - s.vu, raw = P.THR_HOVER * (1 + (P.ZV_P * ve + s.vzI) / G) / Math.max(Math.cos(th) * lc, 0.5);
          cv = clamp(raw, P.THR_MIN_MC, 1);
          if (!((raw > 1 && ve > 0) || (raw < P.THR_MIN_MC && ve < 0))) s.vzI += P.ZV_I * ve * h;
        }
        const r = mix(cv * o.w, 0, 0.5 * tv * o.w);
        tau = tv * o.w * r.k; coll = r.c; mot = r.m;
      }
      // 엘리베이터 — FW 레이트 제어: (P·오차 + 적분 + FF·목표율) × (트림속도/대기속도)² + TRIM_PITCH × 같은 배율. 대기속도는 실속속도 아래로 안 본다
      let el = 0;
      if (o.fw) {
        const rsp = clamp((o.sp * D2R - th) / P.P_TC, -P.P_RMAX * D2R, P.P_RMAX * D2R);
        const sc = P.TRIM / Math.max(s.ias, 0.5, P.STALL), e = rsp - s.q;
        const raw = (P.PR_P * e + s.fwI + P.PR_FF / sc * rsp) * sc * sc + P.TRIM_PITCH * sc * sc;
        el = clamp(raw, -1, 1);
        let inc = P.PR_I * e * h;
        if ((raw > 1 && inc > 0) || (raw < -1 && inc < 0)) inc = 0;
        s.fwI = clamp(s.fwI + inc, -P.PR_IMAX, P.PR_IMAX);
      } else s.fwI = 0;
      // 구동기 지연 — 쿼드 0.07 s · 서보 0.08 s · 크루즈 0.15 s (로그 지연 회귀 100 ms)
      s.tmc += (tau - s.tmc) * Math.min(1, h / 0.07);
      s.thz += (coll - s.thz) * Math.min(1, h / 0.07);
      s.tfw += (el - s.tfw) * Math.min(1, h / 0.08);
      s.pushA += (o.push - s.pushA) * Math.min(1, h / 0.15);
      // 힘 (단위 질량) — 날개는 받음각이 실속각을 넘으면 양력이 꺾인다
      const aw = alpha + A.IW, aws = A.CLMAX / A.CLA;
      const CL = aw > aws ? A.CLMAX * Math.max(0.6, 1 - (aw - aws) * 3) : aw < -aws ? -0.6 * A.CLMAX : A.CLA * aw;
      const CD = A.CD0 + A.K_IND * CL * CL + (Math.abs(aw) > aws ? 1.2 * Math.sin(aw) ** 2 : 0);
      const L = qb * A.S_M * CL * lc, D = qb * A.S_M * CD;
      const Tp = Math.max(0, (A.TP_A + A.TP_B * Math.max(ub, 0)) * s.pushA * s.pushA);
      const Tm = G * s.thz / P.THR_HOVER, Dr = (o.bt ? A.C_ROT_BT : A.C_ROT) * s.thz * ub;
      const ct = Math.cos(th), st = Math.sin(th), Vs = Math.max(V, 0.3);
      const ax = Tp * ct - Tm * st * lc - Dr * ct + (L * -s.vu - D * fwd) / Vs;
      const az = Tp * st + Tm * ct * lc - Dr * st + (L * fwd - D * s.vu) / Vs - G;
      const qd = A.KMC * s.tmc + qb * (A.KE * s.tfw + A.CM0 + A.CMA * alpha) - A.CQ * s.q * V + A.KP * s.pushA;
      s.accAlong = (ax * fwd + az * s.vu) / Vs; s.dec = -ax; s.qd = qd;
      fwd += ax * h; s.vu += az * h; s.q += qd * h; s.pitch += s.q * h * R2D;
    }
    s.push = s.pushA; s.mot = mot;
    if (o.w > 0) s.thr = s.thz;
    const side = lag(side0, 0, 0.1, dt);   // 옆미끄럼 — 고정익 6편: 선회 중 진행방향 − 기수 1° 안팎, 0.1 s 로 사라진다
    s.vn = s.windN + fwd * c - side * si; s.ve = s.windE + fwd * si + side * c;
  }
  const fwGoto = (tn, te, th, spd, dt) => {
    s.altRef = th;
    const dn = tn - s.n, de = te - s.e, dist = Math.hypot(dn, de);
    const want = Math.atan2(de, dn) * R2D;
    fwFly(wrap180(want - s.yaw) * 1.2, (th - s.h) / 5, spd, dt);
    return dist;
  };
  const fwLoiter = (cn, ce, th, r, spd, dt) => {   // 시계 방향 선회
    s.altRef = th;
    const dn = s.n - cn, de = s.e - ce, d = Math.hypot(dn, de) || 1;
    const tang = Math.atan2(de, dn) * R2D + 90, err = d - r;
    const want = tang + clamp(err * 0.8, -60, 60);
    const tas = Math.max(Math.hypot(s.vn - s.windN, s.ve - s.windE), 5);
    const ff = Math.atan(tas * tas / (G * r)) * R2D;
    fwFly(ff + wrap180(want - s.yaw) * 1.0, (th - s.h) / 5, spd, dt);
  };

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
  //   세로축은 lonStep — 엘리베이터(FW 레이트 제어)는 천이 내내 돈다. 쿼드 비중이 빠지는 끝무렵 기수가 숙는 것이 11/20 실측과 같다.
  function transStep(rs, ps, th, dt) {
    s.trT += dt;
    s.yaw = (s.yaw + stickYaw * 30 * dt + 360) % 360;
    s.roll = lag(s.roll, rs * 15, P.ATT_TAU, dt);
    const coll = s.mode === 'STABILIZED' ? stabThr(th) : null;
    if (s.vtol === 'TRANSITION_TO_FW') {
      s.pushCmd = toward(s.pushCmd || 0, P.F_TRANS_THR, P.PSHER_SLEW * dt);
      const m = P.ARSP_TRANS - P.ARSP_BLEND;
      const mcW = m > 0 && s.ias >= P.ARSP_BLEND && s.trT > P.TRANS_MIN_TM ? clamp(1 - (s.ias - P.ARSP_BLEND) / m, 0, 1) : 1;
      lonStep(dt, { w: mcW, fw: true, sp: P.PSP_OFF * (1 - mcW), push: s.pushCmd, coll, vz: 0 });
    } else {
      const c = Math.cos(s.yaw * D2R), si = Math.sin(s.yaw * D2R), fwd = s.vn * c + s.ve * si;
      let decSp = P.B_DEC;
      if (s.btT && fwd > 0.5) {   // 자동 비행 — 내릴 점까지 남은 거리로 감속을 정한다
        const along = (s.btT.n - s.n) * c + (s.btT.e - s.e) * si;
        decSp = along > 0 ? Math.min(fwd * fwd / (2 * along), 2 * P.B_DEC) : 2 * P.B_DEC;
      }
      s.bInt = clamp((s.bInt || 0) + P.B_DEC_I * (decSp - s.dec) * dt, 0, 0.3);
      const mcW = P.B_TRANS_RAMP > 0 ? clamp(s.trT / P.B_TRANS_RAMP, 0, 1) : 1;
      lonStep(dt, { w: mcW, fw: true, sp: s.bInt * R2D, push: 0, coll, vz: 0, bt: true });
    }
    const tas = s.ias;
    // 끝 · 퀵슈트(천이 중에도 — vtol_type.cpp check_quadchute_condition)
    if (s.vtol === 'TRANSITION_TO_FW') {
      if (tas >= P.ARSP_TRANS && s.trT >= P.TRANS_MIN_TM) { s.vtol = 'FW'; s.altHold = s.h; s.hdgHold = s.yaw; s.qcRef = null; s.altRef = s.h; s.trDoneT = s.clock; s.spdSp = P.TRIM; s.tecs = null; s.mot = null; s.fwc = null; say('Transition complete'); }
      else if (s.trT > P.F_TR_OL_TM && tas < P.ARSP_BLEND) quadchute('transition timeout');
      else if (s.trT > P.TRANS_TIMEOUT) quadchute('transition timeout');
      else if (s.mode !== 'STABILIZED' && s.trH0 - s.h > P.QC_T_ALT_LOSS) quadchute('transition altitude loss');
    } else {
      const gs = Math.hypot(s.vn, s.ve);
      if (gs < P.XY_CRUISE || s.trT > P.B_TRANS_DUR) { s.vtol = 'MC'; s.holdN = s.n; s.holdE = s.e; s.holdH = s.h; s.altHold = s.h; s.bInt = 0; s.btT = null; s.mc = null; say('Back transition complete'); }
    }
    if (/TRANSITION/.test(s.vtol)) {
      if (s.h < P.FW_MIN_ALT) quadchute('minimum altitude breached');
      else if (Math.abs(s.pitch) > P.QC_P) quadchute('maximum pitch exceeded');
      else if (Math.abs(s.roll) > P.QC_R) quadchute('maximum roll exceeded');
    }
  }
  const abortToMc = () => {
    s.vtol = 'MC'; s.push = 0; s.pushCmd = 0; s.mot = null; s.mc = null;
    s.holdN = s.n; s.holdE = s.e; s.holdH = s.h; s.altHold = s.h;
  };
  const startTrans = (to, target = null) => {
    s.trT = 0; s.altHold = s.h; s.bInt = 0; s.dec = 0; s.trH0 = s.h; s.mc = null; s.btT = to === 'MC' ? target : null;
    if (to === 'FW') { s.pushCmd = 0; s.pushA = s.push = 0; s.q = 0; s.qd = 0; s.mcI = 0; s.vzI = 0; s.fwI = 0; s.tmc = 0; s.thz = s.thr; s.tfw = 0; }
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
    // 스틱 개입 (ManualControl.cpp · Commander.cpp) — 쿼드 자동 비행 중 스틱이 초당 COM_RC_STICK_OV % 넘게 움직이면 POSCTL 로
    if (c) {
      const v = [rs, ps, ys, th * 2 - 1], prev = s.stkPrev || v, f = 1 - Math.exp(-dt / 0.1);
      s.stkD = (s.stkD || [0, 0, 0, 0]).map((d, i) => d + ((v[i] - prev[i]) / dt - d) * f);
      s.stkPrev = v;
      if ((P.RC_OVR & 1) && s.armed && s.vtol === 'MC' && s.mode.startsWith('AUTO') && s.stkD.some((d) => Math.abs(d) > 0.01 * P.STICK_OV)) {
        setMode('POSCTL'); say('Pilot took over using sticks');
      }
    }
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
      // 고도 손실 (vtol_type.cpp isUncommandedDescent) — 현재 고도가 TECS 고도 기준 아래일 때만, 그동안 오른 최고 고도(기준 이하)에서
      //   VT_QC_ALT_LOSS 넘게 빠지면. 수동 고정익은 기준이 현재 고도를 따라가 걸리지 않고, 미션·RTL 은 목표 고도가 기준이다
      else if (s.altRef != null && s.h < s.altRef && (s.qcRef = s.qcRef == null ? s.h : Math.min(Math.max(s.qcRef, s.h), s.altRef)) - s.h > P.QC_ALT_LOSS) quadchute('loss of altitude');
      // 앞천이 고도 손실은 천이가 끝난 뒤 5초까지 본다 (isFrontTransitionAltitudeLoss)
      else if (s.mode !== 'STABILIZED' && s.trDoneT != null && s.clock - s.trDoneT < 5 && s.trH0 - s.h > P.QC_T_ALT_LOSS) quadchute('transition altitude loss');
      if (s.altRef == null || s.h >= s.altRef) s.qcRef = null;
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
    const volt = P.CELLS * (3.6 + 0.6 * clamp(1 - s.mah / P.CAP, 0, 1)) - (s.cur || 0) * P.R_BAT;   // 11/17: 81% 24.5 V · 46% 23.1 V · 17% 22.2 V (부하 중)
    const fwdRelief = 1 - 0.05 * Math.min(1, Math.hypot(s.vn - s.windN, s.ve - s.windE) / 8);
    // 크루즈 — 11/20·11/23 고정익 6편 순항 14.0~14.9 A (≈ 23.5 V)
    const watts = 1110 * Math.pow(mcLoad, 1.5) * fwdRelief + 760 * Math.pow(s.push, 1.5);
    s.cur = !s.armed ? 0.5 : 1.5 + watts / Math.max(volt, 18);
    s.mah += s.cur * dt / 3.6;
    // 항적
    s.trackT += dt;
    if (air() && s.trackT > 0.5) { s.trackT = 0; s.track.push([...ll(), s.h]); if (s.track.length > 12000) s.track.splice(0, 1000); }
  }

  function mcStep(rs, ps, th, ys, dt) {
    const m = s.mode;
    if (s.landed && m !== 'STABILIZED' && m !== 'ALTCTL' && m !== 'POSCTL' && !m.startsWith('AUTO')) { s.thr = 0.12; s.vu = 0; s.altHold = 0; return; }
    if (m === 'STABILIZED') {
      mcTilt(rs, ps, dt);
      s.yaw = (s.yaw + ys * P.MAN_Y * dt + 360) % 360;
      s.thr = stabThr(th);
      const tilt = Math.cos(s.roll * D2R) * Math.cos(s.pitch * D2R);
      s.vu += (G * (s.thr / P.THR_HOVER * tilt - 1) - 0.6 * s.vu) * dt;
      return;
    }
    if (m === 'ALTCTL' || m === 'POSCTL') {
      const C = mcCtl();
      if (s.landed) { C.vn = C.ve = C.an = C.ae = C.iN = C.iE = 0; C.lock = null; if (C.tko === 'flight') C.tko = 'ready'; }
      manZ(th, dt); manYaw(ys, dt);
      if (m === 'ALTCTL') {   // StickTiltXY — 스틱(expo 없음) × tan(MPC_MAN_TILT_MAX)·g 가 곧 목표 가속, 속도는 안 잡는다
        let sx = ps, sy = rs; const L = Math.hypot(sx, sy); if (L > 1) { sx /= L; sy /= L; }
        const yr = (C.yawSp ?? s.yaw) * D2R, am = G * Math.tan(P.MAN_TILT * D2R);
        if (!s.landed) mcPlant((sx * Math.cos(yr) - sy * Math.sin(yr)) * am, (sx * Math.sin(yr) + sy * Math.cos(yr)) * am, dt);
      } else if (!s.landed) manXY(rs, ps, dt);
      s.thr = s.landed && C.tko === 'ready' ? 0.12 : clamp(P.THR_HOVER * (1 + C.azA / G), P.THR_MIN_MC, 1);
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
      s.yaw = (s.yaw + G * Math.tan(s.roll * D2R) / Math.max(tas, 5) * R2D * dt + 360) % 360;
      s.altRef = null; s.altHold = s.h; s.tecs = null;   // 고도 제어 없음
      lonStep(dt, { w: 0, fw: true, sp: -ps * P.P_MAX + P.PSP_OFF, push: th });   // FW_MAN_P_MAX 만큼 피치 목표, 스로틀 스틱 = 크루즈
      return;
    }
    if (m === 'ALTCTL' || m === 'POSCTL') {
      // 높이 — 피치 스틱(데드존 0.06) → 상승률 ±FW_T_CLMB_R_SP/FW_T_SINK_R_SP 를 TECS 에 그대로, 그동안 TECS 고도 기준은 현재 고도를 따라간다.
      //   스틱을 놓으면 그 고도가 기준으로 남아 (기준 − 고도) / FW_T_ALT_TC 로 되잡는다 (698 로그: 스틱 중 기준 − 고도 0.0 m, 놓은 뒤 −0.8 m · 상승률 목표 −0.16)
      const dz = (x, d) => Math.abs(x) <= d ? 0 : Math.sign(x) * (Math.abs(x) - d) / (1 - d);
      const pz = dz(ps, 0.06), hr = pz > 0 ? -pz * P.SINK_R : -pz * P.CLMB_R;
      if (hr !== 0 || s.altHold == null) s.altHold = s.h;
      s.altRef = s.altHold;
      const climb = hr !== 0 ? hr : (s.altHold - s.h) / P.ALT_TC;
      // 속도 — 스로틀 가운데 = 순항, 끝 = 최소·최대 (FW_POS_STK_CONF 2)
      const spd = th >= 0.5 ? P.TRIM + (th - 0.5) / 0.5 * (P.ASPD_MAX - P.TRIM) : P.ASPD_MIN + th / 0.5 * (P.TRIM - P.ASPD_MIN);
      // 좌우 — 롤 스틱 × FW_R_LIM 를 횡가속으로. POSCTL 에서 롤·요 스틱을 놓고 기수 회전이 8.6°/s 아래로 줄면 그 기수로 직선을 긋고
      //   NPFG(NPFG_PERIOD · NPFG_DAMPING)로 따라간다. 롤 목표는 FW_PN_R_SLEW_MAX 로 바뀐다
      const C = s.fwc || (s.fwc = { lock: false, hold: null, rollSp: s.roll });
      const tasV = Math.max(Math.hypot(s.vn - s.windN, s.ve - s.windE), 1);
      if (m === 'POSCTL' && Math.abs(rs) < 0.01 && Math.abs(ys) < 0.01) {
        if (!C.lock && Math.abs(s.yawRate || 0) < 8.6) { C.lock = true; C.hold = { y: s.yaw * D2R, n: s.n, e: s.e }; }
      } else C.lock = false;
      let lat = G * Math.tan(rs * P.R_LIM * D2R);
      if (m === 'POSCTL' && Math.abs(rs) < 0.01 && Math.abs(ys) < 0.01) lat = 0;
      if (C.lock) {
        const H = C.hold, tn = Math.cos(H.y), te = Math.sin(H.y);
        const xt = -(s.n - H.n) * te + (s.e - H.e) * tn, gs = Math.max(Math.hypot(s.vn, s.ve), 1);
        const crs = H.y + Math.atan2(-xt, gs * P.NPFG_P / (2 * Math.PI));
        const wx = -s.windN * Math.sin(crs) + s.windE * Math.cos(crs);
        const err = wrap180((crs - Math.asin(clamp(wx / tasV, -1, 1)) - Math.atan2(s.ve - s.windE, s.vn - s.windN)) * R2D) * D2R;
        const pg = 4 * Math.PI * P.NPFG_D / P.NPFG_P;
        lat = Math.cos(err) < 0 ? pg * tasV * Math.sign(Math.sin(err)) : pg * tasV * Math.sin(err);
      }
      const lmax = G * Math.tan(P.R_LIM * D2R);
      C.rollSp = toward(C.rollSp, Math.atan(clamp(lat, -lmax, lmax) / G) * R2D, P.R_SLEW * dt);
      fwFly(C.rollSp, climb, spd, dt);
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
    if (dist > P.RTL_LOITER_R * 1.5) { fwGoto(0, 0, h, P.TRIM, dt); return; }
    fwLoiter(0, 0, P.RTL_DESCEND, P.RTL_LOITER_R, P.TRIM, dt);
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
    if (cmd === 84) {
      // VTOL 이륙 (VTOL_TAKEOFF) — 쿼드로 항목 고도까지 수직 상승한 뒤 그 기수로 천이, 고정익이 되면 다음 항목
      if (s.vtol === 'FW') { s.spool = 0; next(); return; }
      if (s.landed && (s.spool = (s.spool || 0) + dt) < P.SPOOLUP + 0.8 * P.TKO_RAMP_T) { s.vu = 0; return; }
      trajVel(0, 0, dt); autoZ(alt, dt, true);
      if (s.h >= alt - P.MC_ALT_RAD) startTrans('FW');
      return;
    }
    // 고정익 착륙 접근 (85 VTOL_LAND, 고정익 중 21) — 항목 고도로 착륙점에 다가가 감속 거리(대지속도² / 2·VT_B_DEC_MSS,
    //   mission_block.cpp) 안에 들면 역천이, 그 뒤는 쿼드 착륙과 같다
    if ((cmd === 85 || cmd === 21) && fw()) {
      const d = fwGoto(tn, te, cmd === 85 && x.alt != null ? Math.max(alt, s.h - 5) : s.h, s.spdSp >= P.ASPD_MIN ? s.spdSp : P.TRIM, dt);
      const gs = Math.hypot(s.vn, s.ve);
      if (d < gs * gs / (2 * Math.max(P.B_DEC, 0.1))) startTrans('MC', { n: tn, e: te });
      return;
    }
    if (fw()) {
      const spd = s.spdSp >= P.ASPD_MIN ? s.spdSp : P.TRIM;
      if (cmd === 19) {
        fwLoiter(tn, te, alt, Math.abs(p[2] || 80), spd, dt);
        if (Math.hypot(tn - s.n, te - s.e) < Math.abs(p[2] || 80) * 1.3) { s.wpT += dt; if (s.wpT > (p[0] || 0)) next(); }
        return;
      }
      const d = fwGoto(tn, te, alt, spd, dt);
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
    if (cmd === 21 || cmd === 85) {
      // 착륙점 접근 — 실기는 25 m 앞부터 약 1 m/s² 로 줄이고 마지막 10 m 는 거리 × 0.35 로 다가간다 (11/17 미션 4편)
      if (!s.landing) { const d = autoGoto(tn, te, s.landAlt ?? (s.landAlt = s.h), spd, dt, 1.0, 0.35); if (d < 2 && Math.hypot(s.vn, s.ve) < 1.0) s.landing = true; return; }
      trajVel((tn - s.n) * 0.5, (te - s.e) * 0.5, dt);
      s.vu = toward(s.vu, -landSpeed(), 1.0 * dt);
      return;
    }
    const d = autoGoto(tn, te, alt, spd, dt);
    // 도착 — NAV_ACC_RAD · NAV_MC_ALT_RAD 안. 실기는 순항 중 고도가 목표보다 조금 처져 있다가 감속하며 들어와서, 도착이 거의 멈춘 뒤
    //   (11/17 미션 6편: 도착 순간 0.7~1.4 m/s)에 난다 — 그만큼을 속도 조건으로 둔다
    if (d < P.NAV_ACC_RAD && Math.abs(alt - s.h) < P.MC_ALT_RAD + 0.4 && Math.hypot(s.vn, s.ve) < 1.5) {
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
      return { AR: r * 0.8, AL: r * 0.8, E1: s.tfw * 0.8, E2: s.tfw * 0.8, R: y * 0.8 };   // 엘리베이터는 FW 레이트 제어 출력(트림 포함)
    })();
    const tas = s.vtol === 'MC' || !on ? Math.hypot(s.vn - s.windN, s.ve - s.windE) * (s.landed ? 0 : 1) : Math.hypot(s.vn - s.windN, s.ve - s.windE);
    const mis = s.items.length;
    const x = s.mode === 'AUTO.MISSION' && s.items[s.wp];
    let wpDist = null;
    if (x && x.lat != null) { const [a, b] = ne(x.lat, x.lon); wpDist = Math.hypot(a - s.n, b - s.e); }
    const yaw = (s.yaw + 360) % 360;
    return {
      roll: s.roll + s.turbR, pitch: s.pitch + s.turbP, yaw, hdg: yaw, lat, lon, lat_src: 'gps_raw',
      alt: s.h, alt_msl: SIM_HOME.amsl + s.h, alt_src: 'baro', climb: s.vu,
      vx: s.vn, vy: s.ve, vz: -s.vu, groundspeed: Math.hypot(s.vn, s.ve), airspeed: s.landed ? 0.3 : tas,
      armed: s.armed, landed: s.landed ? 1 : 2, mode: s.kill ? 'TERMINATION' : s.mode, vtol: s.vtol,
      system_status: s.kill ? 8 : s.failsafe ? 5 : s.armed ? 4 : 3, rtl_auto: s.mode === 'AUTO.RTL' ? s.failsafe : undefined,
      batt_pct: Math.round(pct), volt: P.CELLS * (3.6 + 0.6 * pct / 100) - s.cur * P.R_BAT, cur: s.cur, mah: Math.round(s.mah),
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
