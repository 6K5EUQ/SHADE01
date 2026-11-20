# 미션 지형

미션 탭의 「지면 위」 높이·경로 단면·업로드 전 경고가 쓰는 지형 격자다.

- **출처**: Copernicus DEM GLO-30 (30 m 격자, 2021 공개판), 타일 `N35_00_E128_00`.
  계정 없이 받는다 — `https://copernicus-dem-30m.s3.amazonaws.com/<이름>/<이름>.tif`
- **범위**: 위도 35.079~35.479 · 경도 128.453~128.713 (중심 35.279, 128.583, ±0.2° × ±0.13°) — 학교 이륙장(35.181, 128.554)과
  북면 생태공원(35.378, 128.612)을 함께 덮는다 (2026-11-20). 밖이면 값이 비고, 3D 뷰는 홈 높이의 평평한 땅으로 그린다.
- **형식**: `dem.bin` int16 LE, 0.1 m 단위, 북→남 행. `dem.json` 의 `lat0`·`lon0` 이 첫 화소 중심, 간격 1″.
- **다시 만들기**: [`tools/terrain/make_dem.py`](../../../tools/terrain/make_dem.py) — 다른 지역은 중심 좌표를 넘긴다.

## 알아 둘 것

- 해발은 EGM2008 기준이다. 이륙장에서 30 m 격자 값 약 36 m, 10/13 실비행 GNSS 40.2 m (`log_69`).
- 레이더(X밴드)로 잰 지표면이라 숲에서는 땅보다 높고 나무 꼭대기보다 낮게 나온다. 전선·철탑은 없다.
  기준은 `MIS_CLEAR` (10 m).
- 30 m 격자 하나 안에서도 경사면은 수십 m 차이가 난다 (이륙장 바로 옆 30~51 m).

© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS
by the European Union and ESA; all rights reserved.
