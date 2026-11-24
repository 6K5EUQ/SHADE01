# simcheck — 시뮬을 실비행과 맞춰 보고, 미션을 미리 날려 본다

연습 탭의 가상 기체 [`web/public/sim.js`](../../web/public/sim.js) 를 그대로 쓴다. FC 에는 아무것도 보내지 않는다.

## 미션 사전 검토

```bash
node tools/simcheck/mission.mjs missions/03-move-test.plan
node tools/simcheck/mission.mjs ~/.cache/shadex/fc_mission.json --wind 4,270 --runs 20 --battery 23.5V
```

| 옵션 | 뜻 |
|---|---|
| `--wind M,DIR` | 평균풍 m/s, 불어오는 방향° |
| `--gust G` | 돌풍 표준편차 m/s (기본 평균풍 × 0.4, 최소 0.3) |
| `--runs N` | 돌풍을 바꿔 N 번 (기본 10) — 판정은 최악값 |
| `--battery 23.5V` · `80%` | 시작 배터리 (기본 만충) |
| `--params FILE` | FC 파라미터 (기본 `params/` 최신 post 스냅샷) |
| `--aspd-k K` · `--dpres PA` | 피토 오차 — 실제/교정 대기속도, 차압 영점 오차 |

FC 문턱값과의 여유로 판정한다 (천이 고도 손실 < VT_QC_T_ALT_LOSS 의 75 %, 고정익 최저 고도 > VT_FW_MIN_ALT + 5 m,
피치·롤 < 퀵슈트 각의 80 %, 대기속도 > FW_AIRSPD_MIN − 1, 남은 배터리 > 30 %, 전압 > 21.0 V). 종료코드 0 통과 / 1 걸림.

⚠️ 고정익 **자동** 비행(84·85·고정익 경유·선회)은 아직 실비행으로 검증하지 못했다 — 첫 고정익 미션 로그로 맞춘다.

## 실비행과 맞춰 보기

```bash
.venv/bin/python tools/simcheck/extract.py logs/log_698_*.ulg      # 로그 → ~/.cache/shade01-simcheck/*.npz
.venv/bin/python tools/simcheck/feed.py logs/log_698_*.ulg         # → *.feed.json (입력·상태·바람·피토 추정)
.venv/bin/python tools/simcheck/score.py --wind fit ~/.cache/shade01-simcheck/*.feed.json   # 10초 구간 비교
.venv/bin/python tools/simcheck/free.py --wind fit ~/.cache/shade01-simcheck/log_698*.feed.json   # 비행 전체
.venv/bin/python tools/simcheck/catalog.py logs/*.ulg              # 비행 목록 (공중 시간·모드·고정익 시간)
```

- 입력은 그 비행의 `manual_control_setpoint`(스틱, 5 Hz)와 `input_rc`(스위치), 파라미터는 로그 안의 값이다.
- `--wind fit`: 고정익 원 선회와 선회율로 바람(60초 구간별)·피토 배율·차압 영점 오차를 직접 추정해 넣는다.
  FC 바람 추정은 같은 피토를 써서 그 오차가 섞여 있다. 쿼드만 난 날은 로그 바람(`--wind log`), 없으면 무풍.
- 미션 항목은 `navigator_mission_item`, 홈은 첫 전역 위치, 시작 배터리는 시동 직전 전압에서 잡는다.

2026-11-24 기준 (11/17~11/23, 쿼드 148 · 고정익 116 구간, 중앙값):

| | 고도 | 위치 | 속도 | 기수 |
|---|---|---|---|---|
| 쿼드 10초 | 0.1 m | 0.5 m | 0.1 m/s | 2.0° |
| 고정익 10초 | 1.0 m | 7.3 m | 0.5 m/s | 2.3° |

남는 차이: ALTCTL 은 바람 기록이 없으면 흐른다 · 11/20 처럼 바람이 4~5 m/s 로 바뀌는 날은 고정익 위치가 벌어진다 ·
천이 시간은 11/23 이 1~3초 짧다(저속 피토) · 미션 경유점 도착이 0.5~4.5초 빠르다.
