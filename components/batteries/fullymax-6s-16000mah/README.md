# Fullymax 22.2V 6S 16000mAh 25C 리튬폴리머 배터리 (XT90S)

Fullymax(풀리맥스)의 산업용 6S LiPo 배터리. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)의 [배터리 캐빈](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료)에 장착되는 메인 동력 배터리. 보유·운용 중.

- 제조사: Fullymax (풀리맥스)
- 용도: 메인 추진 전원 — [PM08-CAN](../../power/holybro-pm08-can/README.md) → [PDB 300A](../../power/holybro-pdb-300a-side-entry/README.md) → 각 ESC로 공급

## 사양

| 항목 | 값 |
|---|---|
| 전압 | 22.2V (6S) |
| 용량 | 16,000mAh |
| 무게 | 약 2,150g |
| 방전율(연속) | 25C (400A) |
| 최대 방전율(순간, 3초) | 50C (800A) |
| 내부저항 | ≤1.0mΩ |
| 구성 | 6S1P (LiPo) |
| 커넥터 | XT90-S (스파크 방지 커넥터) |
| 길이 | 약 196.5mm |
| 너비 | 약 89mm |
| 두께 | 약 59.2mm |

## Striver Mini VTOL 궁합 확인

| 항목 | 배터리 캐빈 스펙 | 본 배터리 | 적합 여부 |
|---|---|---|---|
| 캐빈 크기 | 260×130×72mm | 196.5×89×59.2mm | ✅ 여유 있게 수납 가능 |
| 최대 지원 용량 | 6S@30000mAh | 6S@16000mAh | ✅ 지원 범위 내 |
| [항속 성능 Range 1](../../../airframes/striver-mini-vtol/README.md#항속-성능) 시나리오 | 6S@16000mAh | 일치 | ✅ |

## 방전 전류

연속 25C × 16Ah = **400A**, 순간 50C = 800A — 배터리는 병목이 아니다. 직렬 경로 상한은 [PM08-CAN](../../power/holybro-pm08-can/README.md#-전류-용량-주의) 200A.

## 커넥터 궁합

배터리 출력 커넥터는 **XT90-S**(스파크 방지형) → [PM08-CAN](../../power/holybro-pm08-can/README.md#전력-경로-in-line-passthrough) BAT IN(XT90 암)에 그대로 체결. 🔴 XT90 연속 45A 를 상시 초과 — 교체 필요, 실측은 [OPERATIONS.md](../../../OPERATIONS.md).

### 암수(성별) 대조 — 확인됨 (제품 사진 판독, 2026-08-08)

| 쪽 | 커넥터 | 성별 | 판독 근거 |
|---|---|---|---|
| 본 배터리 | XT90-S | **수(male, 플러그)** | [images/02-features-and-specs.png](images/02-features-and-specs.png) 스펙표 배터리 사진 — 마감면에 원통형 불릿 핀 2개 돌출, 하우징에 녹색 마킹(스파크 방지형 식별) |
| [PM08-CAN](../../power/holybro-pm08-can/README.md#전력-경로-in-line-passthrough) BAT IN | XT90 | **암(female, 소켓)** | PM08 제품 사진 — 마감면이 평평하게 닫혀 있고 핀 돌출 없음, 전선 쪽에 수축 슬리브 칼라 |

**→ 배터리(수) ↔ PM08(암), 그대로 체결 가능.** XT90 계열 관행(배터리=수, 부하 측=암)과 일치하며, 배터리 측 노출 단자가 수가 아닌 구성이므로 단락 위험 측면에서도 정상 방향.

XT90-S의 프리차지 저항은 **수 커넥터 쪽에 내장**되어 있어, 상대가 일반 XT90 암이어도 스파크 방지 기능은 정상 작동함.

## 사진/자료

| 항목 | 파일 | 비고 |
|---|---|---|
| 외형 | [images/01-product-page.png](images/01-product-page.png) | |
| 상세 스펙표 | [images/02-features-and-specs.png](images/02-features-and-specs.png) | 치수 도면 포함 |

## 보유 수량 (SHADE 기체)

- 보유·운용 중
- 연결 대상: [Holybro PM08-CAN](../../power/holybro-pm08-can/README.md) BAT IN
