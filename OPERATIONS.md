# SHADE01 — 운용 상세

기체 식별 · 링크 구성 · 현재 상태 · 다음 비행 전.
소개는 [`README.md`](README.md), FC 변경 이력은 [`FC_CHANGELOG.md`](FC_CHANGELOG.md), 운용 제한 요약은
[`CLAUDE.md`](CLAUDE.md#지금-걸려-있는-제한) 다.

## 기체 식별

| 항목 | 값 |
|---|---|
| 기체 | [Striver Mini VTOL](airframes/striver-mini-vtol/README.md) (4+1), `MAV_TYPE=22` |
| FC | [Pixhawk 6C Mini](components/fc/holybro-pixhawk-6c-mini/README.md) — `PX4_FMU_V6C`, HW `V6C002002` |
| 펌웨어 | **PX4 v1.17.0 커스텀** (`37e76b278a`, 2026-09-12 빌드, 플래시 89.7%) — [빌드](docs/firmware/BUILD.md)·[플래시](docs/firmware/FLASHING.md) |
| SD 카드 | 옛 7.5 GiB 카드 — 2026-11-04 교체 (32 GiB 카드는 10/12~11/4). 로그 번호는 카드 사이에 겹칠 수 있다 — [FLIGHT-SYNC](FLIGHT-SYNC.md) |
| 조종기 | [RadioMaster Boxer](components/transmitters/radiomaster-boxer/README.md) (EdgeTX 2.12.1) |
| 수신기 | [RP4TD-M](components/receivers/radiomaster-rp4td-m/README.md) — TELEM1 MAVLink (`MAV_0_CONFIG=101`) |
| 전원 | [PM08 DroneCAN](components/power/holybro-pm08-can/README.md) — `UAVCAN_ENABLE=2`, `BAT1_SOURCE=1` |
| 배터리 | [Fullymax 6S 16000mAh](components/batteries/fullymax-6s-16000mah/README.md) — XT90S |
| 지상국 | **SHADEX 앱** ([`shadex/`](shadex/README.md)) — 제어·하트비트. QGC v5.1.4 는 rim3 에서 직접 볼 때만 |
| 저장소 | `github.com/6K5EUQ/SHADE01` (private) — PC 주소는 [`gcs/ACCESS.md`](gcs/ACCESS.md) |
| 파라미터 | [`params/`](params/) 최신 스냅샷 · 미션 [`missions/`](missions/README.md) · TELEM1 스트림 [`config/extras.txt`](config/extras.txt) |

## 링크 구성

**링크는 셋이다 — USB · LTE · ELRS.** 지상국은 rim3, 기체 탑재 컴퓨터는 Pi5(`shade01`, `100.113.82.108`)다.

```
FC ─USB─ rim3 mav_bridge (127.0.0.1:14550) ─► 트래커 127.0.0.1:14551 (USB)  ─► 앱·트래커
 ├─GPS2 UART (MAV_1_CONFIG=202, 921600)─ Pi5 shade-bridge ═LTE·Tailscale═ rim3 (LTE) ─► 트래커 ─► 앱
 │                                         └─ shade-livepush ─► 웹 (rim3 앱 「공유」 버튼으로 켜고 끈다)
 └─ELRS─ 백팩 10.0.0.1 ─► shadex-link ─────────► 트래커 127.0.0.1:14552 (ELRS)
                               └──────────────► SHADEX 앱 (읽기·쓰기, 하트비트)
```

| 경로 | 쓰는 때 | 비고 |
|---|---|---|
| **USB 직결** (`rim3`) | 지상 정비·파라미터·펌웨어·로그 회수 | 브리지는 rim3 트래커로만 보낸다 — [중계 대상](shade-bridge/README.md#relay-targets) |
| **LTE** (Pi5 ↔ rim3) | 비행 — 촘촘한 링크 | Pi5 브리지는 rim3 만 받는다. [`pi/`](pi/README.md) |
| **ELRS 백팩** (조종기 WiFi AP) | 비행 — LTE 가 끊기면 | `shadex-link` 가 깨우고 받아 트래커·앱으로 넘긴다. RC 와 텔레메트리 겸용 |

- 트래커 링크 우선순위는 **USB → LTE → ELRS** 다. 여럿이 살아 있으면 앞선 것 하나만 쓴다.
- **지상국 하트비트는 rim3 의 SHADEX 앱만 보낸다** (`NAV_DLL_ACT=2`). 앱이 꺼져 있으면 시동이 안 걸리고,
  비행 중 끄면 약 10초 뒤 RTL. 포트표·백팩 깨우기는 [`shadex/DESIGN.md`](shadex/DESIGN.md).
- **웹은 읽기 전용, 제어는 SHADEX 앱만.** ku·gram·sw 앱은 **Pi5 백엔드**를 거친다. FC 미션 읽기·업로드·FC 값 쓰기는 **rim3 앱만**
  (ku·gram·sw 는 Pi5 백엔드에서 403).
- **RC 는 링크와 별개다.** MAVLink over ELRS → TELEM1. 브리지·앱이 죽어도 조종은 산다
  (RC 가 죽으면 `NAV_RCL_ACT=2` 로 RTL).
- ⚠️ 백팩 AP 에는 인터넷이 없다. NetworkManager 프로파일에 `autoconnect-priority 100` + `never-default yes`.

### ELRS

| 장치 | 펌웨어 | 설정 |
|---|---|---|
| TX (Boxer 내장) | Unified **4.1.0 커스텀** ([배터리 패치](components/transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md) — 재플래시하면 재바인딩) | Link Mode = **MAVLink** |
| RX RP4TD-M | **3.5.6** (ee188b) ISM2G4 | Serial = **MAVLink**, Bound UID `45,5,9,157,112,199` |
| 백팩 | **1.5.9** | Telemetry = **wifi** |

`Packet Rate 333Hz Full` / `Telem Ratio 1:2` / **13211bps** — 하향 상한 **1651 B/s**.
`MAV_0_RATE=1400`(상한의 85%), 실측 송신 **936 B/s**, `BAD_DATA` 0, 설정 Hz 의 94% 도착 (2026-09-11).
재는 법: [tools/fc/MEASURING.md](tools/fc/MEASURING.md) — 🔴 USB 로 본 Hz 는 TELEM1 의 Hz 가 아니다.

## 출력 · 스위치

### 출력 배치 (2026-09-01 실측)

| 커넥터 | 기능 | PWM |
|---|---|---|
| MAIN1 / MAIN2 | **우 / 좌 에일러론** | **100Hz** |
| MAIN3 / MAIN4 | VTOL 우후 / 우전 | 400Hz |
| MAIN5 | UBEC 5.3V (신호 미사용) | — |
| MAIN6 / MAIN7 | VTOL 좌후 / 좌전 | 400Hz |
| MAIN8 | **크루즈 모터** | 400Hz |
| AUX1 / AUX3 | 엘리베이터 ×2 | — |
| AUX2 | 러더 | — |
| AUX4 | UBEC 5.3V (신호 미사용, MAIN5 와 같은 UBEC) | — |

- 모터 지오메트리: 좌전 CW / 우전 CCW / 좌후 CCW / 우후 CW + 크루즈(Forward). ESC 캘리브레이션 완료.
- 최종 기준은 FC 의 Actuators 설정 — [6C Mini 출력 배치](components/fc/holybro-pixhawk-6c-mini/README.md#output-assignment-measured-2026-09-01).
- ⚠️ 모터·서보는 **배터리 인가 시에만** 돈다.

### 조종기 스위치

| 스위치 | 채널 | 용도 |
|---|---|---|
| SA | CH5 | ARM |
| **SB (3단)** | **CH6** | **비행모드** — 위 STAB(1173) / 중간 ALT(1347) / 아래 POS(1520) |
| **SC (CH7) + SF 래치** | **CH6 덮어쓰기** | SC위+SF → 988 = 슬롯1 **Mission** · SC아래+SF → 2011 = 슬롯6 **RTL** |
| SD | CH8 | **천이** (`RC_MAP_TRANS_SW=8`, 2026-11-16) |
| SE | CH9 | KILL (`RC_MAP_KILL_SW=9`) |

슬롯 간 여유는 가장 좁은 곳 63us (2026-09-09 실측). **CH6 RC 캘리브레이션 금지.**
[상세·실측 PWM](components/transmitters/radiomaster-boxer/switch-mapping.md)

## 현재 상태 (2026-11-16 — `params/px4_params_20261116-200454-post-mfe.params`)

| 항목 | 상태 |
|---|---|
| 천이 | 🛩 **열림** (2026-11-16) — SD 스위치(CH8, `RC_MAP_TRANS_SW=8`) · 미션 `84`/`85`. `VT_ARSP_TRANS=17` (2026-11-18, 최소속도 15 + 2), `VT_ELEV_MC_LOCK=1`. **SD 올림 = 쿼드(평소), 내림 = 천이** |
| 피토 고장 시 | `ASPD_FALLBACK=1` (2026-11-16) — GPS 대지속도 − 바람 추정으로 대기속도를 대신한다 |
| 고정익 속도 | 실속 10 / 최소 **15** (첫 고정익 편 여유 — 실측 뒤 13 으로 되돌릴지 판단) / 순항 20 / 최대 25 m/s (`FW_AIRSPD_*`, 제조사 ArduPlane 4.6.3 Striver2100_VTOL) |
| 고정익 한계 | 롤 27° · 피치 +20/−25° (수동도 같음) · 선회 반경 120 m · 상승 2 m/s · 순항 스로틀 0.45 (실측 전) — 제조사 값 (2026-11-16) |
| 쿼드 자세 | `MPC_TILTMAX_AIR=30` · `MC_AIRMODE=1` (롤·피치) — 2026-11-16 |
| 천이·역천이 | 크루즈 75%(`VT_F_TRANS_THR=0.75`, 2026-11-23 0.6 → 0.75)·약 5초에 걸쳐(`VT_PSHER_SLEW=0.15`) / 역천이 감속 **1.5 m/s²**(`VT_B_DEC_MSS`, 2026-11-20 0.8 → 1.5 — 활공 약 210 m → 110 m)·최대 20 초 — 2026-11-16, 8/25 추락 재분석 근거. 자동 역천이(RTL·미션)는 이 감속으로 거리를 계산해 미리 시작한다 (20 m/s → 대지 8 m/s 까지 약 110 m). 앞 천이는 15초(`VT_F_TR_OL_TM=15`, 2026-11-20 6 → 10, 11-23 → 15) 안에 대기속도 8 m/s(`VT_ARSP_BLEND`)에 못 닿거나 25초(`VT_TRANS_TIMEOUT=25`, 2026-11-23 15 → 25) 안에 안 끝나면 취소 → 퀵슈트 |
| 퀵슈트 | `VT_FW_MIN_ALT=15` · `VT_FW_QC_P=35` · `VT_FW_QC_R=45` (2026-11-18 — 비행 한계 피치 +20/−25°·롤 27° 위 10~18°, PX4 기본은 꺼짐) · `VT_QC_ALT_LOSS=15` → 쿼드 복귀 후 RTL (`COM_QC_ACT=0`) |
| 비행모드 | 슬롯1~6 = Mission / STAB / ALT / POS / POS / RTL (`COM_FLTMODE1..6` = 3/8/1/2/2/5) |
| FC 미션 | 이름 없는 **3항목** (2026-11-10 SHADEX 업로드, `.plan` 정본 아님). `MIS_TAKEOFF_ALT=20` |
| 미션 저장 | `SYS_DM_BACKEND=0` (SD). 실패 원인은 USB 분리 — [아래](#미션-실패--usb-분리) |
| 기수 | `WV_EN=0` (2026-10-18), `MPC_YAW_MODE=4` — 웨이포인트로 기수를 먼저 돌리고 이동. 바람 센 날 비행 안 함 |
| 수평 가속 | `MPC_ACC_HOR=2.0` · `MPC_JERK_AUTO=2.0` (2026-09-15, RTL 출발 경사 완화) |
| 쿼드 순항 | `MPC_XY_CRUISE=8` (2026-11-16, 상한 `MPC_XY_VEL_MAX=8`) — 미션 기본 속도·RTL·퀵슈트 뒤 귀환 |
| IMU·GPS 위치 | 무게중심 기준 (PX4 앞 +X·아래 +Z) — FC 는 무게중심 뒤 22 cm (`EKF2_IMU_POS_X=-0.22`), GPS 는 FC 뒤 19 cm·위 3 cm → `EKF2_GPS_POS_X=-0.41`·`_Z=-0.03` (2026-11-18 실측, 높이 차 FC–무게중심은 안 재서 0) |
| 나침반 보상 | `CAL_MAG_COMP_TYP=2` · `CAL_MAG0_ZCOMP=2.3` (2026-10-13) |
| 에어스피드 | 영점 `SENS_DPRES_OFF=22.41` (11/9 보정, 11월 기온에 맞음) — 센서 온도 1 °C 당 약 −2.5 Pa 움직여 **고정익 비행 당일 재보정**. 배율 `ASPD_SCALE_1=1.0` 미학습 |
| prearm | `COM_PREARM_MODE=2` (2026-11-16) — 전원이 켜져 있으면 조종면이 움직인다. 손 조심 |
| failsafe | RC 상실 → RTL (`NAV_RCL_ACT=2`, `COM_RCL_EXCEPT=0`, `COM_RC_LOSS_T=1`) · 데이터링크 → RTL (`NAV_DLL_ACT=2`) · 배터리 30% 경고 · **20% RTL** · 5% 그 자리 착륙 (`COM_LOW_BAT_ACT=3`, 2026-11-18). % 는 PM08 전압을 3.5~4.2 V 직선으로 — 충전기(HOTA) % 와 맞춤 |
| RTL | `RTL_TYPE=0` 홈 직선 (2026-11-16, 이전 1 — 미션 착륙점으로 갔다) · `RTL_RETURN_ALT=50` · `RTL_DESCEND_ALT=50` — 고정익은 홈 위 50 m 에서 역천이 후 쿼드로 수직 강하 (약 40 초) |
| 지오펜스 | 꺼짐 — 의도한 것 (`GF_ACTION=0`). 거리 관리는 조종자 몫 |
| 텔레메트리 | `MAV_0_RATE=1400`, `MAV_0_FORWARD=0`, 실측 936 B/s |
| GPS | 위성 21~32, fix 3~4, eph 0.15~0.23m (야외 실측) |
| 🔴 전류 | 최대 **101 A** (9/15, [보고서](flights/2026-09-15-flight-report.md)) · 90.2A (9/5, 443초 중 239.8초가 45A 초과). **XT90 연속정격 45A** 의 2배 — 커넥터 교체 필요. ESC·모터가 6S 전용이라 12S 전환 불가 |
| 🟡 기압계 | GPS 대비 **−10.4m** (9/11 실비행 10편 공중 구간 중앙값, 범위 −12.4~−7.6, 편차 1.6m). GPS 를 잃는 순간 고도에 실린다 |

`GF_*`·`RTL_*` 는 **arm 한 자리(홈)** 가 원점이다. arm 후 지도에서 홈(H) 이 기체 위인지 본다.

## 미션 실패 — USB 분리

**증상:** 미션을 걸면 `[dataman_client] timeout` · `Waypoint could not be read` 로 미션이 안 돈다.
**원인 (2026-10-13 확정):** FC 가 켜진 채 USB 를 뽑으면 USB MAVLink 인스턴스가 멈추면서 공유 토픽
`dataman_request` 를 unadvertise 한다 — 그 뒤 dataman 이 요청을 못 받는다. SD 카드·RAM 백엔드·NuttX FAT 와 무관하다.
**회피:** USB 를 뺐으면 **배터리로 재부팅한 뒤** 미션을 건다. 부팅 중 USB 를 안 꽂은 부팅은 성공했다.

## 미션 명령 — `84`/`85` 는 천이를 건다

`VTOL_TAKEOFF`(84) 는 「떠서 고정익으로 전환하라」다 — 스위치를 거치지 않는다. 2026-11-16 부터 허용.
쿼드로만 날 미션은 **`TAKEOFF`(22)·`LAND`(21)** 를 쓴다 — [missions/](missions/README.md#fixed-wing-transition-commands).

## 다음 비행 전

1. **기체 육안 점검** — 8/25 3m 낙하 이력. 프레임·모터 마운트·프롭.
2. 🔴 **USB 를 뺐으면 재부팅** — 미션 전 배터리로 다시 켠다 ([위](#미션-실패--usb-분리)).
3. 🔴 **커넥터 교체** — XT90 45A 를 넘는다. XT120/AS150 ([9/5 세션](flights/2026-09-05-outdoor-session.md#-1-전류가-지난-기록을-넘었다--902-a)).
4. 🔴 **배터리를 일찍 회수** — 9/5 에 누적 12294 mAh(77% DoD), 셀당 3.61V. 누적 10000 mAh 를 넘으면 새 편을 시작하지 마라.
5. **홈 위치 확인** — arm 후 홈(H) 이 기체 위인지.
6. **TELEM1 스트림 비행 중 확인** — `BATTERY_STATUS` 5Hz 가 전류 첨두를 잡는지, `rate_multiplier` 1.000 유지,
   `SYS_STATUS` 최대공백. [tools/fc/MEASURING.md](tools/fc/MEASURING.md)
7. **RX failsafe 실측** — 조종기를 끄고 FC 가 RC 상실을 몇 초 만에 인지하는지.
8. **기압계 −10.4m** — `EKF2_HGT_REF=1` 이라 GPS 가 있는 동안은 무해하다.
9. **자기 간섭 저감** — GPS 마스트 높이기, 전력선 이격·트위스트.
10. ~~지상테스트용 임시 파라미터 원복 확인~~ — 끝 (2026-11-16). `COM_DISARM_PRFLT=10`·`SYS_HAS_NUM_ASPD=1` 둘 다 PX4 VTOL 기본값이다 (`rc.vtol_defaults`: 에어스피드 센서 필수). `COM_PREARM_MODE=2` 는 상시값.
11. 🟡 **Kill 대신 정상 disarm** — Kill 은 비상용이다.
12. **에어스피드 배율 학습** — 고정익 구간이 있어야 하고 12개 방위 구간(30°씩)을 채워야 갱신되므로
    첫 고정익 비행에 원선회를 넣어라.
13. 🛩 **고정익 비행 당일 피토 보정** — 피토관 끝을 덮고 SHADEX 「피토 보정」. 영점이 센서 온도로 움직인다.
14. ✅ ~~지상 조종면 점검~~ — 2026-11-16 완료 (SD 내림·prearm, 스틱 방향과 기체 기울임 보정 방향 5면 모두 맞음). 앱의 엘리베이터·러더 표시는 같은 날 `SERVO_OUTPUT_RAW_1` 스트림을 켜서 LTE·ELRS 로도 온다.
