# Holybro Pixhawk 6C Mini — 비행제어기(FC)

[Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)의 [FC 캐빈](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료)에 달린 FC. 보유 1개 (PNP 미포함, 별도 구매).

- 공식 문서: https://docs.holybro.com/autopilot/pixhawk-6c-mini/overview
- 펌웨어: **PX4 v1.17.0 커스텀** — [아래](#커스텀-펌웨어-px4-v1170--37e76b278a)

## 프로세서 / 센서

| 항목 | 값 |
|---|---|
| FMU 프로세서 | STM32H743, Arm Cortex-M7, 480MHz, 2MB 플래시, 1MB SRAM |
| IO 프로세서 | STM32F103, Arm Cortex-M3, 72MHz, 64KB SRAM |
| 가속도계/자이로 | ICM-42688-P, BMI088 |
| 지자기 센서(Mag) | IST8310 |
| 기압계(Barometer) | MS5611 |

## 치수/무게

| 모델 | 치수 | 무게 |
|---|---|---|
| Model A (Legacy) | 53.3×39×16.2mm | 39.2g |
| Model A (Current) | 54.3×39×17.5mm | 42.4g |
| Model B | 58.3×39×18.15mm | 46.8g |

## 전원 규격

| 항목 | 값 |
|---|---|
| 최대 입력 전압 | 6V |
| USB 전원 입력 | 4.75–5.25V |
| 서보 레일 입력 | 0–36V |
| Telem1+GPS1 출력 제한 전류 | 1.5A |
| 기타 전 포트 합산 제한 전류 | 1.5A |

## 커넥터 규격

| 포트군 | 커넥터 규격 |
|---|---|
| 대부분의 포트 | JST-GH, 1.25mm 피치 |
| FMU 디버그 포트 | JST-SH, 1mm 피치 |
| DSM RC 포트 | JST-ZH, 1.5mm 피치 |

## 주요 포트 핀아웃

| 포트 | 핀 수 | 비고 |
|---|---|---|
| Power1 | 6핀 | 1–2: VDD5V_BRICK1(in) / 3: CURRENT1 / 4: VOLTAGE1 / 5–6: GND |
| ~~Power2~~ | — | **없음** — Mini 에는 미탑재 (전원 이중화 불가) |
| Telem1 / Telem2 | 각 6핀 | UART TX/RX + CTS/RTS + GND. Telem1=UART7, Telem2=UART5 |
| GPS1 | 10핀 | UART + I2C + SAFETY_SWITCH + LED + BUZZER |
| GPS2 | 6핀 | UART8 + I2C2 |
| I2C | 4핀 | VCC / I2C2_SCL / I2C2_SDA / GND |
| CAN1 / CAN2 | 각 4핀 | 1: VCC / 2: CAN*_H / 3: CAN*_L / 4: GND |
| **MAIN OUT** | **8채널** | S/+/- 3핀. S=IO_CH1~8 |
| **AUX OUT** | **6채널** | S/+/- 3핀. AUX5·6 은 헤더 아래 독립 3핀 |
| DSM RC / PPM·SBUS / RSSI / RC IN | | 미사용 |

전체 핀아웃: https://docs.holybro.com/autopilot/pixhawk-6c-mini/pixhawk-6c-mini-ports

### PWM 출력 (MAIN/AUX) 상세

| Pin | Signal | Voltage |
|---|---|---|
| S | IO_CH1~8 (MAIN) / FMU_CH1~6 (AUX) | +3.3V (5V with MOD) |
| + | VDD_SERVO | 0~36V (외부 입력) |
| - | GND | GND |

- `+` 핀은 FC 가 공급하지 않는다 — 외부(UBEC)에서 받는 공통 레일이다.
- 3.3V 신호로 MFE ESC·S3054 서보 정상 구동 (비행 수십 편).
- ⚠️ **채널 번호는 오른쪽 → 왼쪽** (1번이 헤더 맨 오른쪽). 도면 [01-pinout-model-a-current.jpg](images/01-pinout-model-a-current.jpg).

### 서보 전원 (MFE UBEC) 연결

[MFE UBEC](../../power/mfe-ubec-3s14s-10a/README.md)(5.3V/10A)가 서보 레일을 맡는다. FC 자체 전원(Power1, PM08)과 별개 계통.

- UBEC **한 개**가 **MAIN5**(MAIN 레일)와 **AUX4**(AUX 레일)에 각각 꽂혀 두 레일에 급전한다 — 그래서 `PWM_MAIN_FUNC5=0`·`PWM_AUX_FUNC4=0` (아래 실측표). 2026-11-06 조종자 확인.
- 서보 3선(S/+/-)은 신호·전원을 같이 받는다. ESC 는 `+` 미사용 — 전력은 [PDB](../../power/holybro-pdb-300a-side-entry/README.md)에서 직접.

![UBEC 연결 위치](images/05-ubec-servo-rail-position.png)

## Striver Mini VTOL 장착 시 연결 부품

| 연결 대상 | 포트 |
|---|---|
| [Holybro M10N GPS](../../gps/holybro-m10n/README.md) | GPS1 |
| [에어스피드 센서](../../sensors/holybro-airspeed-dronecan/README.md) | **I2C** |
| [PM08-CAN](../../power/holybro-pm08-can/README.md) | CAN1 (센싱) + Power1 (전원) — [결선](../../power/holybro-pm08-can/README.md#-실제-결선-2026-08-11--작동-확인-완료) |
| ESC ×5 · 서보 ×5 | MAIN / AUX — [실측표](#-실기-배치-2026-09-01-fc-실측--확정) |
| RC 수신기 ([RP4TD-M](../../receivers/radiomaster-rp4td-m/README.md)) | **Telem1 (UART7) MAVLink** — `MAV_0_CONFIG=101`, `SER_TEL1_BAUD=460800` |
| USB-C | `rim3` PC 직결 (브리지) |

### UART 포트 배정

| 포트 | UART | 사용처 | 파라미터 |
|---|---|---|---|
| **Telem1** | UART7 | RP4TD-M 수신기 (MAVLink) | `MAV_0_CONFIG=101` |
| Telem2 | UART5 | 🔴 **사망** (2026-10-12·10-14 시험) — 사용 불가 | `MAV_1_CONFIG=0` |
| GPS2 | UART8 | **Pi5 MAVLink** (3선, 2026-11-06) | `MAV_1_CONFIG=202`, `SER_GPS2_BAUD=921600`, `MAV_1_FLOW_CTRL=0` |

## 커스텀 펌웨어 (PX4 v1.17.0 · `37e76b278a`)

PX4 v1.17.0 + dataman 수정 2개, 모듈 6종 제거. 플래시 **89.7%**. 빌드·플래시 절차는 [docs/firmware/BUILD.md](../../../docs/firmware/BUILD.md)가 정본.

## 채널 배정안 (PX4 기준)

### ✅ 실기 배치 (2026-09-01 FC 실측 — 확정)

현행 값 (`params/px4_params_20261116-1240-post-transsw8.params` 와 일치). 요약은 [OPERATIONS.md](../../../OPERATIONS.md#출력-배치-2026-09-01-실측).

| 헤더 | 채널 | `FUNC` | 기능 | PWM | 해제 시 |
|---|---|---|---|---|---|
| **MAIN** | **1** | 202 | **우 에일러론** (Servo2) | **100Hz** | 1500 중립 |
| **MAIN** | **2** | 201 | **좌 에일러론** (Servo1) | **100Hz** | 1500 중립 |
| MAIN | 3 | 102 | VTOL **우후** (Motor2) | 400Hz | 1000 |
| MAIN | 4 | 103 | VTOL **우전** (Motor3) | 400Hz | 1000 |
| **MAIN** | **5** | 0 | **UBEC 5.3V 입력** (신호 미사용) | 400Hz | 1000 |
| MAIN | 6 | 104 | VTOL **좌후** (Motor4) | 400Hz | 1000 |
| MAIN | 7 | 105 | VTOL **좌전** (Motor5) | 400Hz | 1000 |
| **MAIN** | **8** | 101 | **크루즈 모터** (Motor1) | 400Hz | 1000 |
| AUX | 1 | 204 | **엘리베이터** (Servo4, CS3) | 100Hz | 1500 |
| AUX | 2 | 205 | **러더** (Servo5, CS4) | 100Hz | 1500 |
| AUX | 3 | 203 | **엘리베이터** (Servo3, CS2) | 100Hz | 1500 |
| AUX | 4 | 0 | **UBEC 5.3V 입력** (신호 미사용, MAIN5 와 같은 UBEC) | 100Hz | — |
| AUX | 5~6 | 0 | 미사용 | 100Hz | — |

전 채널 `MIN/MAX` = 1000/2000, `FAIL` = −1(비활성). `PWM_AUX_TIM0~2=100`.

### 🔴 PWM 타이머 그룹 — 서보/모터를 섞지 마라

PWM 주파수는 타이머 그룹별로만 설정된다 (QGC Actuators 화면 실측):

| 그룹 | 채널 | 현재 |
|---|---|---|
| `PWM_MAIN_TIM0` | **MAIN1–2** | **100Hz** (서보 전용) |
| `PWM_MAIN_TIM1` | MAIN3–4 | 400Hz (모터) |
| `PWM_MAIN_TIM2` | MAIN5–8 | 400Hz (모터) |
| `PWM_AUX_TIM0~2` | AUX | 100Hz (서보) |

⚠️ **서보에 400Hz 는 위험하다** (안전 범위 40~200Hz). [MFE S3054](../../servos/mfe-s3054/README.md) 는 갱신 주파수 미기재.

> ⚠️ **`PWM_MAIN_TIM*` 변경은 재부팅해야 IO 보드에 반영된다** (`px4io status` 의 `pwm_rate_hz` 로 확인).

### 배선을 옮길 때 함께 옮겨야 하는 것

| 파라미터 | 성격 |
|---|---|
| `PWM_MAIN_FUNC<N>` | 그 핀이 무엇인지 |
| `PWM_MAIN_DIS<N>` | 시동 해제 시 출력 — **서보 1500(중립) / 모터 1000(정지)** |
| `PWM_MAIN_REV` | 반전 **비트마스크** (bit0=MAIN1). 반전 서보를 옮기면 비트도 옮긴다 |
| `PWM_MAIN_MIN/MAX<N>` | 가동 범위. 전 채널 1000/2000 |

`DIS` 를 안 옮기면 시동 해제 상태에서 **서보가 한쪽 끝까지 꺾인다**. `REV` 를 안 옮기면 조종면이 **반대로** 움직인다.
믹서(`CA_SV_CS*`, `CA_ROTOR*`)는 Servo/Motor **번호**로 동작하므로 물리 포트 변경과 무관하다.

## QGC Actuators 화면 설정

**Vehicle Setup → Actuators** 에서 채널을 배정한다 (Geometry → Actuator Outputs).
프로토콜·주파수는 **그룹 단위**다.

| 컬럼 | 의미 |
|---|---|
| Function | 이 핀의 기능. 미사용은 `Disabled` |
| Disarmed | 시동 꺼진 상태 펄스폭(µs) |
| Minimum / Maximum | 출력 하한 / 상한 |
| Center (for Servos) | 중립점. `-1` = Min/Max 중앙 |
| Rev Range (for Servos) | 출력 방향 반전 |

- 서보 그룹에 400Hz·DShot·OneShot 금지. ESC 는 아날로그 PWM — [스로틀 캘리브레이션](../../esc/mfe-esc-650-50a/README.md#튜닝-프로세스-throttle-travel-tuning).
- UBEC 급전 채널(MAIN5)은 `Disabled`.
- QGC 에 `AUX 7-8` 이 보여도 실물은 AUX 6채널뿐 — 배정 금지.
- 상단 빨간 경고 "One or more actuator still needs to be assigned" 는 미배정 기능이 남았다는 뜻.

## 사진/자료

| 항목 | 파일 |
|---|---|
| 핀아웃 도면 — Model A (Current) | [images/01-pinout-model-a-current.jpg](images/01-pinout-model-a-current.jpg) |
| 핀아웃 도면 — Model B | [images/02-pinout-model-b.jpg](images/02-pinout-model-b.jpg) |
| 핀아웃 도면 — Model A (Legacy) | [images/03-pinout-model-a-legacy.jpg](images/03-pinout-model-a-legacy.jpg) |
| 커넥터 Pin1 위치 | [images/04-pin-number.png](images/04-pin-number.png) |
| UBEC 연결 위치 | [images/05-ubec-servo-rail-position.png](images/05-ubec-servo-rail-position.png) |
