# MFE UBEC — 3S-14S 10A (조종면 서보 전원)

Makeflyeasy(MFE) 외장형 UBEC. [Striver Mini VTOL](../../../airframes/striver-mini-vtol/README.md) PNP 동봉 1개 — 보유·운용 중. 조종면 서보([MFE 3054](../../servos/mfe-s3054/README.md) ×5) 전원.

## 사양

| 항목 | 값 |
|---|---|
| 입력 | 3S–14S LiPo |
| 출력 | 5.3V (구성표·스펙표) — 실물 라벨은 6V |
| 지속 전류 | 10A |
| 순간 전류 | 20A (10초) |
| 크기 / 무게 | 55×33×13mm / 57g |
| 입력선 | 적/흑 18AWG 60cm, 맨선 |
| 출력선 | 듀얼 적/흑 22AWG 15cm, 서보 암 커넥터 ×2 |

- 🔶 출력 전압 표기가 엇갈린다 (스펙표 5.3V / 라벨 6V). 서보 정격 상한이 6.0V 라 멀티미터 실측으로 확정할 것.

## 우리 결선

- 출력 → FC **MAIN5** `+`/`-` (서보 레일 급전, `PWM_MAIN_FUNC5=0`) — [FC 문서](../../fc/holybro-pixhawk-6c-mini/README.md#서보-전원-mfe-ubec-연결), 배치 정본은 [OPERATIONS.md](../../../OPERATIONS.md).
- FC 자체 전원(Power1, [PM08](../holybro-pm08-can/README.md))과 별개 계통.

## 사진/자료

| 항목 | 파일 |
|---|---|
| 본체 | [images/01-product-photos.png](images/01-product-photos.png) |
| 스펙표 | [images/02-description-specs.png](images/02-description-specs.png) |
| 배선 상태 실물 (라벨 "3S-14S 6V 10A") | [images/03-wired-product-photo.png](images/03-wired-product-photo.png) |
