# MFE 3054 — 디지털 서보 (풀메탈 기어, 항간섭)

Makeflyeasy(MFE)의 풀메탈 기어 디지털 서보. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)의 조종면(에일러론, 수직/수평 꼬리) 구동에 사용되며, 보유·운용 5개 (PNP 동봉).

- 제조사: Makeflyeasy (MFE), 모델 MFE 3054
- 장착 위치: [어댑터/에일러론 서보 캐빈](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료), [수직 꼬리](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료), [수평 꼬리](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료)
- 전원 공급: [MFE UBEC (3S-14S 10A)](../../power/mfe-ubec-3s14s-10a/README.md) (5.3V)

## 기본 파라미터 (Basic parameters)

| 항목 | 값 |
|---|---|
| 전압 | 4.8–6.0V |
| 동작 온도 | −20℃ ~ +60℃ |
| 케이블 길이 | 25cm |
| 무게 | 23g |

> ⚠️ **갱신 주파수 미기재** — 안전 범위는 40~200Hz, 400Hz 는 대부분의 서보를 손상시킨다. 실기는 **100Hz** (`PWM_MAIN_TIM0=100`, `PWM_AUX_TIM0~2=100`) — [6C Mini — PWM 타이머 그룹](../../fc/holybro-pixhawk-6c-mini/README.md#-pwm-타이머-그룹--서보모터를-섞지-마라).

## 성능 파라미터 (Performance parameter)

| 항목 | 4.8V | 6.0V |
|---|---|---|
| 최대 토크 | 3.1 Kgf·cm | 3.6 Kgf·cm |
| 무부하 속도 | 0.15초/60° | 0.13초/60° |

## 치수 (Engineering drawing 기준)

| 항목 | 값 |
|---|---|
| 폭 (바디) | 35.00mm |
| 상단 돌출부 폭 | 10.00mm |
| 상단 돌출부 높이 | 7.00mm |
| 바디 두께 | 12.60mm |
| 서보 혼(horn) 축경 | ⌀4.20mm ×2 (스플라인 25T) |
| 전장(측면, 마운트 탭 포함) | 28.00mm |
| 바디 길이(측면) | 27.00mm |
| 케이스 폭(측면, 마운트 탭 미포함) | 18.00mm |

상세 도면 원본: [images/04-parameters-and-disclaimer-start.png](images/04-parameters-and-disclaimer-start.png)

## 사진/자료

| 항목 | 파일 | 비고 |
|---|---|---|
| 외형 | [images/01-product-page.png](images/01-product-page.png) | |
| 제품 파라미터(치수/성능) | [images/04-parameters-and-disclaimer-start.png](images/04-parameters-and-disclaimer-start.png) | |

## 보유 수량 및 용도 (SHADE 기체)

5개. 출력 배치 정본은 [OPERATIONS.md](../../../OPERATIONS.md) — FC [실측표](../../fc/holybro-pixhawk-6c-mini/README.md#-실기-배치-2026-09-01-fc-실측--확정).

| 조종면 | FC 출력 |
|---|---|
| 우 에일러론 | MAIN1 (Servo2) |
| 좌 에일러론 | MAIN2 (Servo1) |
| 엘리베이터 ×2 | AUX1 (Servo4) · AUX3 (Servo3) |
| 러더 | AUX2 (Servo5) |

> 좌우 수평꼬리는 독립 서보 — 한쪽 고장 시에도 귀환 가능 ([수평 꼬리 구조](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료)).
