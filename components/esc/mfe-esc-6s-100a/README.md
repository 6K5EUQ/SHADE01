# MFE ESC 6100 — 6S 100A (크루즈 모터용)

Makeflyeasy(MFE) 브러시리스 ESC. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)의 **크루즈(추진) 모터**([MFE X4120 KV430](../../motors/mfe-x4120-kv430/README.md)) 구동에 사용되며, 보유·운용 1개 (PNP 동봉).

- 제조사: Makeflyeasy (MFE), 모델 MFE ESC 6100
- 장착 위치: [헤드 캐빈(기수)](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료) — ESC 내장형, 최대 지원 사이즈 71×38mm

## 성능 사양

| 항목 | 값 |
|---|---|
| 배터리 | 6S LiPo |
| 연속 전류 | 100A |
| 순간 전류 (10초) | 120A |
| 전원선(Power cable) | 12AWG, 25cm |
| 모터선(Motor Cable) | 12AWG, 42cm |
| 신호선(Signal Cable) | 30선 흑백 트위스트 페어, 46cm |
| 바나나 플러그(Banana head) | 4.0mm 암 커넥터 |
| 냉전압착 단자(Cold Pressed Terminals) | OT2.5-4 |
| 크기 | 74×37×16mm |
| 무게 | 85g |

> 크루즈 모터 [MFE X4120 KV430](../../motors/mfe-x4120-kv430/README.md) 권장 ESC 6S 80–100A 범위 안.

## 외형 / 단자 구성

기판 외장은 방열 그릴 형태의 알루미늄/플라스틱 하우징(핀 방열 구조)이며, 다음 케이블이 인출된다.

| 커넥터 | 케이블 규격 | 용도 |
|---|---|---|
| 메인 전원 입력(+/−) | 12AWG, 25cm, 끝단 OT2.5-4 냉간압착 단자 | 배터리/파워버스 연결 |
| 모터 출력 3상 | 12AWG, 42cm, 끝단 4.0mm 바나나 플러그(암) | 모터 U/V/W상 |
| 시그널 케이블 | 30선 흑백 트위스트 페어, 46cm | 수신기/FC PWM 신호 입력 |

#### 시그널 커넥터 실물 확인 (2026-08-14)

**3핀 하우징(Harwin Inc. 각인 추정)이며, 양쪽 끝 2핀만 결선되고 가운데 핀은 비어 있다.**

| 핀 위치 | 선 | 용도 | FC 연결 |
|---|---|---|---|
| 끝 | **흰색** | Signal | 채널의 `S` 핀 |
| **가운데** | **없음(빈 슬롯)** | — | `+`(VDD_SERVO) 미사용 |
| 끝 | **검은색** | GND | 채널의 `−` 핀 |

- FC PWM 헤더에 **그대로 꽂힘 — 별도 가공 불필요**.
- `+`를 쓰지 않는 이유: ESC는 [PDB 300A](../../power/holybro-pdb-300a-side-entry/README.md)에서 직접 전원을 받으므로 FC 서보 레일(UBEC 5.3V)이 불필요. GND는 **신호 기준점**으로 필요.
- ⚠️ **가운데가 비어 있어 뒤집어도 물리적으로 꽂힌다.** 뒤집으면 신호↔GND가 반대가 되어 **ESC가 신호를 못 받는다**(가운데 `+`가 비어 있어 소손은 없고 모터만 안 돎). 꽂기 전 FC 실크스크린으로 `S` 핀 위치 확인 후 **흰색을 `S` 쪽**으로 맞출 것.
- ⚠️ [MFE UBEC](../../power/mfe-ubec-3s14s-10a/README.md) 출력 커넥터와 혼동 금지 — UBEC은 반대로 `+`/`−`만 결선되어 있고, 그쪽은 뒤집어 꽂으면 실제로 손상된다.

### 커넥터 궁합 (2026-08-08 확인)

**① 전원 입력 ↔ [PDB 300A](../../power/holybro-pdb-300a-side-entry/README.md#-pdb--esc-커넥터-불일치--납땜-개조로-해소-2026-08-31) — ✅ 납땜 개조로 해소 (2026-08-31)**

본 ESC의 전원 입력은 원래 **OT2.5-4 링터미널**이고 PDB의 ESC 출력단은 **XT90** 이라 그대로는 연결할 수 없었다. 링터미널을 잘라내고 커넥터를 **직접 납땜**하여 해소했다 (2026-08-31).

🔴 XT90(연속 45A) 초과 — 교체 필요. [OPERATIONS.md](../../../OPERATIONS.md).

**② 모터 출력 3상** — ESC 측 4.0mm 바나나 암. 크루즈 모터와 결선·비행 정상. VTOL ESC(3.5mm)와 호환되지 않는다.

## 튜닝 프로세스 (Throttle Travel Calibration Method)

1. **전원 인가(Power up)** → 비프음 1회
2. **스로틀 신호 감지(Throttle signal detected)** → 비프음 1회(긴 음)
3. **스로틀 로커를 중간 이상으로 올림(최대 스로틀 측정 중)** → 측정 중 반복 비프
4. **최대 스로틀 상태로 3초 유지** → 저장 완료 비프 시퀀스 (최대 스로틀 저장됨)
5. **스로틀 로커를 중간 이하로 내림(최소 스로틀 측정 중)** → 측정 중 반복 비프(2연음)
6. **최소 스로틀 상태로 3초 유지** → 저장 완료 비프 시퀀스 (최소 스로틀 저장됨)
7. **스로틀 캘리브레이션 완료** → 비프음 1회, 이후 모터 구동 가능

> 참고(원문 Example): 가장 높은 음(highest tone) = 짧은 비프, 가장 낮은 음(lowest tone) = 긴 비프로 구분됨.

**정상 작동 및 비프음 순서(Normal operation and beep):**

1. 전원 인가(Power up) → 비프음
2. 스로틀 신호 감지 → 비프음
3. 제로 스로틀 감지(Zero throttle detected) → 비프음
4. 이후 모터 구동 가능(OK)

## 사진/자료

| 항목 | 파일 | 비고 |
|---|---|---|
| 외형 | [images/01-product-page.png](images/01-product-page.png) | |
| 파라미터·튜닝 | [images/02-params-wiring-tuning-cautions-disclaimer.png](images/02-params-wiring-tuning-cautions-disclaimer.png) | 원문 스펙시트 |

## 보유 수량 (SHADE 기체)

- 1개 (크루즈 모터용)
- 조합 부품: 크루즈 모터 [MFE X4120 KV430](../../motors/mfe-x4120-kv430/README.md), 프로펠러 APC1612
