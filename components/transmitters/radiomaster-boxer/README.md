# RadioMaster Boxer Radio Controller (M2) — 2.4GHz RC 송신기(조종기)

RadioMaster Boxer **M2**, 내장 RF **ExpressLRS 2.4GHz 판**. [RP4TD-M 수신기](../../receivers/radiomaster-rp4td-m/README.md)와
짝을 이뤄 [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)을 조종한다. 1대 보유·운용.

- 운영체제: EdgeTX
- 내장 ELRS TX: Unified **4.1.0 커스텀** (아래), Link Mode = **MAVLink**, ISM 2.4GHz
- 백팩: 1.5.9, Telemetry = wifi — rim3 `shadex-link` 가 백팩 AP 에 붙어 깨우고 받는다 ([DESIGN](../../../shadex/DESIGN.md))
- 링크: 333Hz Full / 1:2 — [수신기 문서](../../receivers/radiomaster-rp4td-m/README.md#현재-운용-상태)

## 스위치 매핑

채널 배정, RC 값 규칙(**위=1000 / 아래=2000**), 모드 래치, RTL → [스위치 매핑](switch-mapping.md)

## 텔레메트리 화면

lua 스크립트([`shade.lua`](shade.lua))와 128×64 흑백 화면의 함정 → [텔레메트리 화면](telemetry-screen.md)

## ⚠️ 내장 ELRS 는 커스텀 펌웨어다 (2026-08-22~)

내장 ELRS TX 에 **1줄 패치한 4.1.0 커스텀 빌드**가 올라가 있다. [PM08-CAN](../../power/holybro-pm08-can/README.md)
DroneCAN 배터리 텔레메트리가 조종기 화면에 안 뜨던 문제를 고친 것.

- 공식 펌웨어로 덮어쓰면 **배터리 표시가 다시 사라진다**
- 재플래시할 때마다 **바인딩 재설정 필요** (Bound UID `45,5,9,157,112,199`)
- 상세: [ELRS 배터리 텔레메트리 수정](elrs-battery-telemetry-fix.md)

## 사양 (M2)

| 항목 | 값 |
|---|---|
| 크기 / 무게 | 235×178×77mm / 532.5g |
| 주파수 | 2.400–2.480GHz |
| 프로세서 | STM32F407VGT6, 1MB Flash, 192KB RAM |
| 내부 ELRS 갱신률 | 최대 1,000Hz, 출력 최대 1W, 냉각팬 |
| 디스플레이 | 128×64 흑백 LCD |
| 채널 | 최대 16 (MAVLink 로 16채널 전부 FC 도달, `RC_CHAN_CNT=16`) |
| 전압 | 6.6–8.4V DC (2S) |
| 배터리 | 3.7V Li-ion 18650 ×2 또는 2S Li-Po — **LiFe·3.6V/4.10V 18650 금지** (충전회로 손상) |
| 충전 | USB-C QC3.0, 최대 2.0A |
| 모듈 베이 | JR 호환 외장 |

⚠️ 안테나를 달기 전에 전원을 켜지 마라 — 내부 RF 모듈이 손상된다.

## 조작부

| 구성 | 종류 |
|---|---|
| SA / SD / SE | 2단 토글 (SE 래칭) |
| SB / SC | 3단 토글 |
| SF | 모멘터리 |
| S1 / S2 | 다이얼 |
| T1–T4 | 트림 |

배정은 [스위치 매핑](switch-mapping.md).

## FC 연동

| 연결 대상 | 관계 |
|---|---|
| [RP4TD-M 수신기](../../receivers/radiomaster-rp4td-m/README.md) | 바인딩 완료. 수신기는 [Pixhawk 6C Mini](../../fc/holybro-pixhawk-6c-mini/README.md) **TELEM1 에 MAVLink** (`MAV_0_CONFIG=101`, 460800) |

## 사진/자료

| 항목 | 파일 |
|---|---|
| TX WebUI — ELRS 4.1.0 정보 | [images/webui-tx-info-elrs-410.jpg](images/webui-tx-info-elrs-410.jpg), [images/webui-tx-info-elrs-410-2.jpg](images/webui-tx-info-elrs-410-2.jpg) |
| 전/후면 조작부 다이어그램 (A1.9 매뉴얼) | [images/01-front-back-diagram-specs.png](images/01-front-back-diagram-specs.png) |
| 매뉴얼 본문 — 안전·배터리·바인딩 (A1.9) | [images/02-intro-safety-battery-charging.png](images/02-intro-safety-battery-charging.png) |
