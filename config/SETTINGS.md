# SHADE01 출력 배치 · RC 매핑

> 2026-09-02 스냅샷에서 **구조**만 남긴 정리본이다. 값은 [`FC_CHANGELOG.md`](../FC_CHANGELOG.md) 와
> 최신 [`params/`](../params/) 스냅샷이 정본이다 (이 문서는 `px4_params_20261018-0130-post-wven0.params` 로 대조).

---

## 2. 출력 배치 (실측 확정 2026-09-01)

`PWM_MAIN_FUNC*` / `PWM_AUX_FUNC*` 원값:

| 커넥터 | FUNC | 기능 | PWM |
|---|---|---|---|
| MAIN1 | 202 | 우 에일러론 (Servo 2) | **100 Hz** |
| MAIN2 | 201 | 좌 에일러론 (Servo 1) | **100 Hz** |
| MAIN3 | 102 | VTOL 우후 (Motor 2) | 400 Hz |
| MAIN4 | 103 | VTOL 우전 (Motor 3) | 400 Hz |
| MAIN5 | 0 | 미사용 (UBEC 5.3V 급전만) | — |
| MAIN6 | 104 | VTOL 좌후 (Motor 4) | 400 Hz |
| MAIN7 | 105 | VTOL 좌전 (Motor 5) | 400 Hz |
| MAIN8 | 101 | **크루즈 모터** (Motor 1) | 400 Hz |
| AUX1 | 204 | 엘리베이터 (Servo 4) | 100 Hz |
| AUX2 | 205 | 러더 (Servo 5) | 100 Hz |
| AUX3 | 203 | 엘리베이터 (Servo 3) | 100 Hz |

**타이머 그룹 레이트** — 서보를 MAIN1–2 한 그룹에 몰아 100Hz 로 분리했다. AUX 는 서보뿐이라 전부 100Hz:

| 파라미터 | 값 |
|---|---|
| `PWM_MAIN_TIM0` | **100** (MAIN1–2, 서보) |
| `PWM_MAIN_TIM1` | 400 (MAIN3–4) |
| `PWM_MAIN_TIM2` | 400 (MAIN5–8) |
| `PWM_AUX_TIM0~2` | 100 |

**Disarm 값**: MAIN1–2·AUX1–3 = 1500 (서보 중립), MAIN3–8 = 1000 (모터 정지).
MIN/MAX 는 전 채널 1000 / 2000.

> ✅ **위 출력 배치표는 2026-09-11 에 로그로 재검증했다.**
> `logs/2026-09-05_09_34_04.ulg` 의 `actuator_outputs` 를 열면 움직이는 것은
> `output[2,3,5,6]`(= MAIN3/4/6/7) 넷뿐이고, `output[0],[1]` 은 1500 고정
> (에일러론), `output[4]` 는 0 (UBEC), `output[7]` 은 1000 고정(크루즈,
> 천이 막힘)이다 — 표와 정확히 일치한다.
>
> ⚠️ **8/24 이전 로그로 확인하지 마라.** `log_94_2026-8-24` 는 서보가
> `output[4]`·`[7]` 에 있고 크루즈가 `output[1]` 이다 — 서보를 MAIN1–2 로
> 옮기기 전 배치다.
>
> 🔴 **MAVLink 쪽은 번호가 1 부터다.** 웹 실시간(`SERVO_OUTPUT_RAW`)은 같은
> 핀을 `servo3/4/6/7_raw` 로 읽는다. 로그의 `output[2,3,5,6]` 과 숫자가 다른
> 것은 세는 시작이 달라서이고 둘 다 맞다 —
> [web/live/README](../web/live/README.md#motors-are-read-from-actuator_outputs) 에 대조표가 있다.

### 제어면 믹싱 (`CA_SV_CS*`)

| # | TYPE | 롤 | 피치 | 요 | 해석 |
|---|---|---|---|---|---|
| 0 | 1 | **−0.5** | 0 | 0 | 좌 에일러론 |
| 1 | 2 | **+0.5** | 0 | 0 | 우 에일러론 |
| 2 | 3 | 0 | **−1** | 0 | 엘리베이터 (반전 — 2026-09-01 수정) |
| 3 | 3 | 0 | **−1** | 0 | 엘리베이터 |
| 4 | 4 | 0 | 0 | **+1** | 러더 |

### 모터 지오메트리 (`CA_ROTOR*`)

| 로터 | 축 | 위치 (PX, PY) | KM |
|---|---|---|---|
| 0 | **AX=1** (전방 추력) | (0.9997, 0) | −0.05 |
| 1 | AZ=−1 (상방 추력) | (−1, +1) | −0.05 |
| 2 | AZ=−1 | (+1, +1) | +0.05 |
| 3 | AZ=−1 | (−1, −1) | +0.05 |
| 4 | AZ=−1 | (+1, −1) | −0.05 |

전 로터 `CT=6.5`. 5–11번은 미사용(위치 전부 0).
로터 0 만 `AX=1` 로 전방 추력 = 크루즈 모터다.

> ℹ️ **위 PX/PY 를 물리 암 위치로 옮겨 적지 않았다.** 파라미터 순번(`CA_ROTOR<N>`)과
> 출력 채널(`PWM_MAIN_FUNC` 의 Motor1~5)은 별개 번호 체계이고, 이 대응은 아직
> 실측으로 확인한 기록이 없다. README 가 적은 기하는 **좌전 CW / 우전 CCW /
> 좌후 CCW / 우후 CW + 크루즈**이며, 대조는 QGC Actuators 화면에서 하라.

> ⚠️ **최종 기준은 FC 의 Actuators 화면이다.** 위 표는 파라미터를 옮겨 적은 것이다.
> 모터·서보는 **배터리 인가 시에만** 돈다.

---

## 3. RC · 조종기 매핑

> 정본은 [`switch-mapping.md`](../components/transmitters/radiomaster-boxer/switch-mapping.md) 이다.
> 여기는 파라미터 스냅샷과 대조할 수 있게 옮겨 적는다.

### 🔴 먼저 — 위가 1000, 아래가 2000

**직관과 반대다.** 스위치를 **내릴수록 값이 커진다.**

| 물리 위치 | 3단 (SB·SC) | 2단 (SA·SD·SE) |
|---|---|---|
| 가장 위 | **1000** | **1000** |
| 가운데 | 1500 | — |
| 가장 아래 | **2000** | **2000** |

SA·SB·SC·SD 4개를 서로 다른 위치에 두고 동시 관측해 확정했다 (2026-08-24).
PX4 는 `RC_MAP_*_SW` 에서 **1500 초과를 ON** 으로 본다 → **내리면 발동, 위가 평소 위치.**

⚠️ **가운데(1500)는 쓰지 마라.** 임계 경계라 진동·노이즈로 ON/OFF 가 깜빡인다.

### 조종기 하드웨어 — 단수를 착각하기 쉽다

`radio.yml` 의 `switchConfig` / `potsConfig` 원값:

| 입력 | 종류 | 비고 |
|---|---|---|
| SA | **2POS** | 2단 — 중간 없음 |
| SB | 3POS | 3단 — CH6 비행모드 |
| SC | 3POS | 3단 |
| SD | **2POS** | 2단 |
| SE | 2POS | 2단 |
| SF | **TOGGLE** | 🔴 **모멘터리** — 손 떼면 복귀. KILL 같은 래치 기능에 부적합 |
| P1 / P2 | with_detent | 다이얼 (노치) |
| **P3 (S3)** | **multipos_switch** | 🔴 **실물에 없다** — `radio.yml` 에만 있는 항목. 2026-09-05 확인 |

### 채널 배정

스위치 ↔ 채널은 [`switch-mapping.md`](../components/transmitters/radiomaster-boxer/switch-mapping.md) 가 정본이다. FC 쪽:

| 파라미터 | 값 | 뜻 |
|---|---|---|
| `RC_MAP_ROLL` / `PITCH` / `THROTTLE` / `YAW` | 1 / 2 / 3 / 4 | 스틱 |
| `RC_MAP_ARM_SW` | 5 | SA — 아래가 **ARM** |
| `RC_MAP_FLTMODE` | 6 | 비행모드 — SB + SC/SF 래치, 아래 표 |
| `RC_MAP_KILL_SW` | 9 | SE — 아래가 **KILL** |
| `RC_MAP_TRANS_SW` | **8** | SD(CH8) 천이 (2026-11-16 열림; 10/13~11/16 은 `0` 으로 막혀 있었다) |
| `RC_MAP_RETURN_SW` | 0 | RTL 은 `COM_FLTMODE6` 슬롯으로 |
| `RC_CHAN_CNT` | 16 | |

### 스위치 임계값

| 파라미터 | 값 | 임계 PWM |
|---|---|---|
| `RC_ARMSWITCH_TH` | 0.75 | ≈ 1750 |
| `RC_TRANS_TH` | 0.75 | ≈ 1750 |
| `RC_RETURN_TH` | 0.75 | ≈ 1750 |

### 미할당 — 전부 0

`RC_MAP_AUX1~6` · `RC_MAP_PARAM1~3` · `RC_MAP_LOITER_SW` · `RC_MAP_OFFB_SW` ·
`RC_MAP_GEAR_SW` · `RC_MAP_FLAPS` · `RC_MAP_ENG_MOT` · `RC_MAP_FAILSAFE` — 전부 0.

---

### 비행모드 — CH6 (SB 3단 + SC/SF 래치)

6슬롯 중 **5개만 도달 가능**하다. PWM·FC 실제 모드는 2026-09-09 실측.

| 슬롯 | 조작 | 실측 PWM | 슬롯 여유 | 파라미터 | 모드 | FC 실제 |
|---|---|---|---|---|---|---|
| 1 | SC 위 + SF 딸칵 | **988** | 119us | `COM_FLTMODE1=3` | **Mission** | `AUTO:MISSION` |
| 2 | **SB 위** | **1173** | 66 / 109us | `COM_FLTMODE2=8` | **Stabilized** | `STABILIZED` |
| 3 | SB 중간 | **1347** | 65 / 110us | `COM_FLTMODE3=1` | **Altitude** | `ALTCTL` |
| 4 | SB 아래 | **1520** | 63 / 112us | `COM_FLTMODE4=2` | **Position** | `POSCTL` |
| 5 | — **도달 불가** | — | — | `COM_FLTMODE5=2` | Position (안전값) | — |
| 6 | SC 아래 + SF 딸칵 | **2011** | 204us | `COM_FLTMODE6=5` | **RTL** | `AUTO:RTL` |

🔴 **`COM_FLTMODE` 값 표는 펌웨어 빌드 산출물 `module_params.c` 가 정본이다** — `3` Mission,
**`4` Hold**, `5` Return, `8` Stabilized. `VehicleStatus.msg` 의 `NAVIGATION_STATE_*` 와 다른 enum 이라
번호를 서로 대입하지 마라 (2026-09-06 에 `4` 를 Mission 으로 잘못 읽었다 → 9/9 `3` 으로 복원).

박서 화면에 이 모드를 띄우는 스크립트는
[`shade.lua`](../components/transmitters/radiomaster-boxer/telemetry-screen.md) 다. 같은 경계를 쓴다.

### PX4 슬롯 경계는 1500us 가 아니다

`rc_update.cpp:568-583` 의 `slot_min=-1.05` / `slot_max=+1.05` / `slot_width_half=1/6` 과
`RC6_MIN/TRIM/MAX = 1000/1500/2000`(PX4 기본값, `RC6_REV=1`)에서:

```
     1107   1282   1457   1632   1807
 slot1 │ s2  │ s3  │ s4  │ s5  │ s6
```

가장 좁은 여유가 63us 로 전 슬롯 안전하다.

- ⚠️ **CH6 에 RC 캘리브레이션 금지** — `RC6_*` 가 실측 극값으로 바뀌며 슬롯 판정이 전부 이동한다
- ⚠️ 여유를 넓히려면 FC 가 아니라 **조종기 믹스**를 고친다

---

### 조종기 쪽 설정 — 만질 때 주의

**`MODELS/model00.yml` 을 직접 편집할 때:**

🔴 **USB Storage 모드에서 편집하고 재부팅해야 적용된다.** EdgeTX 는 모델을 RAM 에
들고 있다가 종료 시 SD 에 쓰므로, **켜진 채로 편집하면 덮어써진다.**

🔴 **USB 조이스틱(HID)은 CH1~8 만 내보낸다.**

✅ **MAVLink 로는 16채널이 전부 온다** (2026-09-09 실측). `RC_CHAN_CNT=16` 이고
`RC_CHANNELS.chancount` 가 16 을 보고한다 — 브리지(USB 직결·ELRS 둘 다)에 제약이 없다.
못 오는 것은 **HID 조이스틱 경로뿐**이다.
