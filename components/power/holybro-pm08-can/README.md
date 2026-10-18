# Holybro PM08-CAN — Power Module (14S, 200A)

DroneCAN 파워모듈. 배터리 전압/전류를 CAN 으로 FC 에 보고하고 FC 에 전원을 준다. [배전 캐빈](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료)에 [PDB 300A](../holybro-pdb-300a-side-entry/README.md)와 함께 장착. 보유 1개 (PNP 미포함).

- 공식 문서: https://docs.holybro.com/power-module-and-pdb/power-module-comparison

## 사양

| 항목 | 값 |
|---|---|
| 프로세서 | STM32F405RG 168MHz |
| 입력 전압 | 7–60.9V (2S–14S) |
| 연속 전류 | 200A |
| 순간 전류 | 400A @ 25℃ 1초 |
| 최대 전류 센싱 범위 | 376A |
| 정확도 | 전압 ±0.1V / 전류 ±5% / 온도 ±1℃ |
| 전력선 | 8AWG (사전 결선) |
| FC 전원 출력 | 5.2V(스펙표) / 본체 실크 5.3V, 최대 3A, `POWER1`·`POWER2` 2계통 |
| FC 연결 커넥터 | Molex CLIK-Mate 2mm 6핀 ×2 |
| 보유 개체 커넥터 | BAT IN **XT90 암** / BAT OUT **링터미널** |
| 크기 / 무게 | 45×41×26mm / 185g |
| 통신 | DroneCAN, 노드 ID **124** |

## 전력 경로 (in-line passthrough)

PM08 은 배터리와 PDB 사이에 **직렬**로 들어간다 (병렬 센싱탭 아님).

```
배터리 [Fullymax 6S 16000mAh, XT90-S 수]
   │  XT90-S ⟷ XT90 암
   ▼
PM08-CAN  [BAT IN] ──내부 션트──► [BAT OUT: 링터미널]
   │                                       │ 8AWG
   ├─ POWER1 ─► FC Power1 (5.3V) + CAN1    ▼
   └─ POWER2 ─► 미사용            PDB 300A [BAT-IN 스크류터미널] ─► ESC ×5, UBEC
```

### ⚠️ 전류 용량 주의

1. 직렬 경로의 상한은 PM08 **200A** (PDB 는 300A).
2. 🔴 배터리 ↔ PM08 **XT90 이 실제 병목**이다 — 상시 초과, 교체 필요. 실측은 [OPERATIONS.md](../../../OPERATIONS.md).

## FC 연결 (Pixhawk 6C Mini)

PM08 은 전원+CAN 을 6핀 하나로 내보내고, 6C Mini 는 Power1(6핀)·CAN1(4핀)으로 나눠 받는다 — **동봉 Y자 분기 케이블**로 연결한다.
6C Mini 에는 Power2 가 없어 **FC 전원 이중화는 불가**, PM08 POWER2 는 유휴.

PM08 POWER1/POWER2 핀 배열 (제품 페이지 Pinout): `5V / 5V / CAN-H / CAN-L / GND / GND`.

### ✅ 실제 결선 (2026-08-11 — 작동 확인 완료)

| PM08 POWER1 핀 | 전선 색 | → Pixhawk 6C Mini | 신호 |
|---|---|---|---|
| 1, 2 | 빨강 ×2 | Power1 핀1·2 | VDD5V_BRICK1 |
| 5, 6 | 검정 ×2 | Power1 핀5·6 | GND |
| 3 | 노랑 | **CAN1 핀2** | CAN1_H |
| 4 | 파랑 | **CAN1 핀3** | CAN1_L |

- 미연결(의도): FC CAN1 핀1(VCC — 5V 충돌), Power1 핀3·4(아날로그 센싱용), CAN1 핀4(GND — 동봉 케이블 설계상 비어 있음, FC 내부에서 Power1 GND 와 공통).
- CAN 값이 튀거나 끊기면 CAN1 GND 한 가닥 추가를 먼저 의심.

![PM08 본체와 동봉 케이블](images/04-product-with-bundled-cables.png)

### 파라미터 (현행)

`UAVCAN_ENABLE=2`, `UAVCAN_SUB_BAT=2`, `BAT1_SOURCE=1`(External) — `params/px4_params_20261018-0130-post-wven0.params` 로 확인.

### ⚠️ 노드 ID 가 배터리 ID 로 나간다

PX4 는 DroneCAN 노드 ID 를 `BATTERY_STATUS.id` 로 그대로 쓴다 → `id=124`. 바꾸는 파라미터는 없다.
ELRS 4.1.0 이 이 값을 버려 조종기에 배터리가 안 떴다 — [ELRS 배터리 텔레메트리 수정](../../transmitters/radiomaster-boxer/elrs-battery-telemetry-fix.md).
