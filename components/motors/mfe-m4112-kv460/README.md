# MFE M4112 KV460 — VTOL 모터

Makeflyeasy(MFE)의 고효율 브러시리스 모터. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)의 **VTOL(수직 이착륙) 모터**로 사용되며, 로터암 4곳에 1개씩 — 보유·운용 4개.

- 제조사: Makeflyeasy (MFE)
- 모델: M4112, 모델명 KV460 / 스펙표 KV **400**
- 장착 위치: [멀티로터 모터 베이스](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료) (알루미늄 합금 CNC 가공, 최대 외경 φ65mm 모터 지원)

## 기본 파라미터 (Basic Parameters)

| 항목 | 값 |
|---|---|
| 모터 모델 | M4112KV460 |
| 슬롯/폴 구성 | 12N14P |
| 모터 크기 | 49.8×27mm |
| 에나멜선 등급 | 180℃ 내열 |
| 마그넷 등급 | 180℃ 내열 |
| 보호 등급 | IP35 |
| 출력선 규격 | 100mm |
| 오프코어 방열 설계 | 있음(YES) |
| 로터 동적 밸런스 테스트 | ≤5mg |
| 코일 내전압 테스트 | 500V AC |
| 프로펠러 장착 홀 위치 | M3⌀12×4 / M3⌀15×4 |
| 모터 장착 홀 위치 | M3⌀30×4 |

## 출력선 커넥터

[MFE ESC 650](../../esc/mfe-esc-650-50a/README.md#커넥터-궁합-2026-08-08-확인) 3상 출력(3.5mm 바나나 암)과 결선·비행 정상.

## 기술 파라미터 (Technical Parameters)

| 항목 | 값 |
|---|---|
| KV | 400 (모델명 표기는 KV460) |
| 정격 전압 | 6S |
| 무부하 전류 | 1.1A / 20V |
| 상간 내부 저항 | 113mΩ |
| 모터 무게 | 177g |
| 최대 전류 | 39A |
| 최대 출력 | 955W |
| 최대 추력 | 4100g |
| 최대 토크 | 1.2 N·m |
| 권장 ESC | 50A |
| 권장 프로펠러 | 1555 탄소섬유 프로펠러 |

> 조합: VTOL ESC 6S 50A ([MFE ESC 650](../../esc/mfe-esc-650-50a/README.md)), 프로펠러 1550 ([구성 리스트](../../../airframes/striver-mini-vtol/README.md#부품-구성-리스트-configuration-list)).

## 테스트 데이터 (Tested Parameters, 24V 기준 / 탄소섬유 1555 프로펠러)

| 전류(A) | 추력(g) | 출력(W) | 효율(g/W) |
|---|---|---|---|
| 0.8 | 294 | 19.2 | 15.31 |
| 1.4 | 442 | 33.6 | 13.15 |
| 2.5 | 675 | 60 | 11.25 |
| 3.0 | 731 | 72 | 10.15 |
| 3.6 | 801 | 86.4 | 9.27 |
| 5.0 | 1019 | 120 | 8.49 |
| 7.3 | 1351 | 175.2 | 7.71 |
| 8.6 | 1472 | 206.4 | 7.13 |
| 10.1 | 1614 | 242.4 | 6.66 |
| 12.2 | 1878 | 292.8 | 6.41 |
| 15.5 | 2201 | 372 | 5.92 |
| 18.0 | 2454 | 432 | 5.68 |
| 20.7 | 2703 | 496.8 | 5.44 |
| 23.2 | 2868 | 556.8 | 5.15 |
| 25.9 | 3192 | 621.6 | 5.14 |
| 29.6 | 3384 | 710.4 | 4.76 |
| 32.2 | 3542 | 772.8 | 4.58 |
| 35.9 | 3810 | 861.6 | 4.42 |
| 39.8 | 4108 | 955.2 | 4.30 |

효율 곡선 그래프: [images/09-tensile-force-curve.png](images/09-tensile-force-curve.png)

## 사진/자료

| 항목 | 파일 | 비고 |
|---|---|---|
| 외형 | [images/01-product-page.png](images/01-product-page.png) | |
| 기본/기술 파라미터 + 테스트 데이터 표 | [images/02-basic-technical-params-and-test-data.png](images/02-basic-technical-params-and-test-data.png) | 도면(모터/패들 장착홀 위치) 포함 |
| 추력-효율 곡선 그래프 (Tensile Force Effect Curve) | [images/09-tensile-force-curve.png](images/09-tensile-force-curve.png) | 원본 풀페이지 캡처에서 그래프 영역만 크롭 |

## 보유 수량 (SHADE 기체)

- 4개 (VTOL 로터암 4곳)
