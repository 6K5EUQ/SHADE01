# Holybro Power Distribution Board (PDB) 300A — Side Entry

Holybro의 고전류 파워 분배 보드. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md)의 [배전(Distribution) 캐빈](../../../airframes/striver-mini-vtol/README.md#부위별-사진-자료)에 장착.

- 제조사: Holybro, SKU 18139
- 공식 문서: https://holybro.com/products/power-distribution-board-pdb-300a-side-entry
- 용도: 배터리 → 각 ESC([MFE ESC 650](../../esc/mfe-esc-650-50a/README.md) ×4, [MFE ESC 6100](../../esc/mfe-esc-6s-100a/README.md) ×1) 전원 분배
- 정격: 연속 **300A** / 순간 1000A

## 커넥터 구성 (Side Entry 버전, SKU 18139)

| 커넥터 | 수량 | 방향 |
|---|---|---|
| XT90 | 5개 | 측면(side-facing) |
| XT30 | 2개 | 측면(side-facing) |
| 고전류 스크류 터미널(High current screw terminals) | — | BAT-IN 입력용 |

## 치수 (Dimensions)

| 항목 | 값 |
|---|---|
| 보드 크기 | 80×80mm |
| 커넥터 배치 간격 | 70×70mm (M3 마운팅홀 기준) |
| 보드 높이(측면 커넥터 돌출부 포함) | 약 20mm |
| 마운팅홀 | M3 |

상세 치수 도면 원본: [images/01-product-page-specs-dimensions.png](images/01-product-page-specs-dimensions.png)

## 연결 구조 (Striver 기체 기준)

```
배터리(6S LiPo)
      │
      ▼
[PM08-CAN]  BAT IN ──내부 션트──► BAT OUT     ← 파워모듈이 직렬로 선행
      │                              │
      └─► CAN/5.2V ──► FC            ▼
                        BAT-IN(스크류터미널) ──► PDB 300A (Side Entry)
                                              │
                    ┌─────────────┬───────────┼───────────┬─────────────┐
                  (XT90)        (XT90)      (XT90)      (XT90)       (XT90)   ← PDB 출력단
                    ┆             ┆           ┆           ┆             ┆
                    ┆   ⚠️ 변환 필요 (ESC 측은 링터미널, XT90 아님)      ┆
                    ▼             ▼           ▼           ▼             ▼
              VTOL ESC #1   VTOL ESC #2  VTOL ESC #3  VTOL ESC #4  크루즈 ESC
             (OT2.5-4 링터미널)                                  (OT2.5-4 링터미널)
```

### ✅ PDB ↔ ESC 커넥터 불일치 — 납땜 개조로 해소 (2026-08-31)

**PDB 출력단은 XT90인데, 보유 ESC 5개는 전원 입력선 끝단이 전부 `OT2.5-4 냉간압착 링터미널`이다.** 암수 문제가 아니라 **커넥터 종류 자체가 다르므로** 그대로는 연결되지 않는다.

| 부품 | 전원 입력 끝단 | 출처 |
|---|---|---|
| VTOL ESC ×4 ([MFE ESC 650 50A](../../esc/mfe-esc-650-50a/README.md#외형--단자-구성)) | 16AWG, **OT2.5-4 링터미널** 압착 | 문서 기재 + [product-photos.webp](../../esc/mfe-esc-650-50a/images/product-photos.webp) 실물 사진에서 적색선 끝 링터미널 확인 |
| 크루즈 ESC ×1 ([MFE ESC 6S 100A](../../esc/mfe-esc-6s-100a/README.md#외형--단자-구성)) | 12AWG, **OT2.5-4 링터미널** 압착 | 문서 기재 |

PDB의 스크류터미널은 **BAT-IN 입력 전용 1개소**라 ESC 5개를 여기에 물릴 수 없다.

**조치 (완료)** — ESC 측 링터미널을 잘라내고 커넥터를 **직접 납땜**했다. 어댑터 케이블을
거치지 않으므로 접점이 늘어 생기는 발열 지점도 없다. 기체는 이 상태로 비행 중이다.

> 🔴 **XT90(연속 45A)을 상시 초과한다 — 교체 필요** (XT120/AS150 급). 실측: [OPERATIONS.md](../../../OPERATIONS.md).

- **PDB는 [PM08-CAN](../holybro-pm08-can/README.md)의 하류(BAT OUT 쪽)에 위치.** PM08은 배터리와 PDB 사이 직렬(in-line) 연결이며, PDB 입력단에서 병렬 센싱탭을 따는 구조가 아님 (Holybro 제품 페이지 "Battery IN/OUT Options" 표기로 확인, 2026-08-03)
- PDB 배터리 입력은 **BAT-IN 스크류 터미널**로 고정 (고전류 입력용) — PM08의 BAT OUT을 여기에 연결
- 각 ESC는 **XT90** 커넥터로 분기 연결 — 정격 초과, 위 🔴 참조
- XT30(2개)은 저전류 주변장치(서보 전원, 탑재장비 등)용으로 사용

> 커넥터 연속 정격 (Holybro [Connector & Wire Rating](https://docs.holybro.com/power-module-and-pdb/power-module/connector-and-wire-rating)): XT60 30A / XT90 45A / XT120 60A / AS150 75A / AS300 150A. 보드보다 **커넥터가 병목**이다.

## 사진/자료

| 항목 | 파일 |
|---|---|
| 외형·치수도면 | [images/01-product-page-specs-dimensions.png](images/01-product-page-specs-dimensions.png) |

## 보유 수량 (SHADE 기체)

- 1개 (PNP 미포함, 별도 구매)
- 연결 대상: [PM08-CAN](../holybro-pm08-can/README.md) BAT OUT → PDB BAT-IN(스크류터미널), 출력 → VTOL ESC ×4 + 크루즈 ESC ×1
- ⚠️ 배터리는 PDB에 직결하지 않고 **PM08을 거쳐서** 들어온다 ([연결 구조](#연결-구조-striver-기체-기준) 참조)
