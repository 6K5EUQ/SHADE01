# tools/preflight — 비행 전 점검

한 번 붙어서 한 패스로 끝낸다. 터미널과 SHADEX 앱이 **같은 코드로 같은 답**을 낸다.

```
./shade01 test                              터미널 (사람용)
./shade01 test --json                       JSON 한 벌 (기계용)
./shade01 test --stream                     NDJSON — 끝나는 대로 한 줄씩
SHADEX 앱                                   콕핏 점검 탭
```

## 🔴 점검은 병렬이다 — 끝나는 순서가 없다

파라미터 65개 요청과 미션 요청을 한 번에 던지고, 그 응답을 기다리는 **동안**
같은 소켓에서 텔레메트리를 줍는다. 그래서 묶음은 **자기 데이터가 먼저 온
것이 먼저 끝난다.** 실측(2026-09-20, rim3 FC):

```
0.15s  고정익·천이 · failsafe · 지오펜스 · 미션 · 항법·미션   (다섯이 동시에)
0.31s  전원 · 센서
0.61s  GPS·추정
1.07s  기체 상태
 —     링크 · FC 자신의 말 은 중간에 안 끝났다 (조종기가 꺼져 있다)
```

화면도 그 순서대로 채워진다. 목록 번호는 **자리 번호지 실행 순서가 아니다.**

진행률은 `GROUP_NEEDS` 에 적힌 것 중 **몇 개가 실제로 도착했나**다. 남은
시간을 백분율로 바꿔 보여 주지 않는다 — 그러면 화면은 그럴듯한데 아무것도
안 온 상태일 수 있다.

| 파일 | 하는 일 |
|---|---|
| `preflight.py` | 🔴 **판정의 정본.** 임계값(`EXPECT`)·검사·묶음·진행률이 전부 여기 있다 |
| `fakefc.py` | 기체 없이 판정 코드를 돌려 보는 가짜 FC |

**FC 밖에서 묻는 것** (2026-11-18, `check_site`) — 기체 Pi5 백엔드 `/api/lte?health=1` 과 PC 커널 로그:

| 묶음 | 항목 | 근거 |
|---|---|---|
| 에어스피드 | 피토 보정일 (FC_CHANGELOG 마지막 `SENS_DPRES_OFF` 행이 오늘이 아니면 확인) · 천이 여유 (`VT_ARSP_TRANS ≥ FW_AIRSPD_MIN + 2`) | 영점이 센서 온도로 움직인다 · 쿼드 중 피토 잡음 |
| 기체 Pi5 | LTE 동글 USB · 저전압(지금·이번 부팅) · UPS 외부 전원 · 브리지가 UART 로 도는지 | 11/17 저전압에 동글이 빠지고 안 돌아왔다 |
| 미션 | **USB 분리** — FC 가 켜진 뒤 이 PC·Pi5 에서 FC USB(앱 펌웨어, 부트로더 제외)가 빠졌으면 NO GO | 부팅 후 USB 분리 = dataman timeout |

## 스트림이 내는 줄

| `t` | 뜻 |
|---|---|
| `start` | 무엇을 볼 것인지 — 묶음 이름과 화면 문장 |
| `prog` | 묶음별 진행률 `0.0~1.0`. 0.15초마다, 값이 바뀔 때만 |
| `group` | 한 묶음이 끝났다. 판정이 들어 있다 |
| `done` | 전부 끝났다. `--json` 과 같은 한 벌 |

🔴 **`done` 이 정본이다.** 중간 `group` 은 그때까지 온 것만 보고 낸 판정이라,
늦게 도착한 값이 판정을 바꿨을 수 있다. 화면은 `done` 으로 자기 상태를 맞춘다.

## 🔴 판정은 `preflight.py` 한 곳에서만 한다

앱 화면(콕핏 점검 탭, `web/public/cockpit.js`)은 받은 `level`·`verdict` 를 **그리기만**
한다. 값을 JS 에서 다시 해석하면 두 벌이 따로 늙어, 터미널은 GO 인데 앱은 NO-GO
인 날이 온다. 임계값을 고칠 곳은 `preflight.py` 의 `EXPECT` 뿐이고, 바꿀 때는
`FC_CHANGELOG.md` 의 근거를 같이 남긴다.

## 앱이 부르는 길

```
SHADEX 앱 ──▶ rim3 백엔드(shadex/backend/server.py)   POST /api/preflight/stream?t=6
                 │  subprocess: preflight.py --stream --no-color -t 6
                 ▼
             preflight.py ──MAVLink──▶ FC
```

ku·gram·sw 앱은 Pi5 백엔드를 거쳐 같은 줄을 받는다. NDJSON 은 **해석 없이** 그대로
흘러온다. 동시 실행은 하나로 제한한다 (두 번째는 409).

## 읽기 전용이라는 사실이 서는 자리

`preflight.py` 가 `PARAM_SET`·`COMMAND_LONG`·미션 업로드를 **보내지 않는다.**
백엔드는 수집 시간(숫자, 0~120초)만 받아 명령줄에 싣는다. 그래서 이 경로로는
FC 값이 안 바뀌고, `FC_CHANGELOG.md` 에 적을 일이 없다.

## 기체 없이 시험하기

판정 코드 대부분은 뭔가 잘못됐을 때 도는 코드다. 멀쩡한 실기에서는 NO-GO
경로가 한 줄도 안 돌아 본 채로 남는다.

```bash
# 터미널 A
.venv/bin/python tools/preflight/fakefc.py good --port 14999
#   good fw nogps batt armed vibe — good 만 GO 여야 한다

# 터미널 B
./shade01 test -t 5 --conn udpout:127.0.0.1:14999
./shade01 test -t 5 --conn udpout:127.0.0.1:14999 --json | python3 -m json.tool
```

`good` 은 GO 를 낸다 (2026-11-16 확인). `BASE_PARAMS` 는 최신 스냅샷
(`params/px4_params_20261116-1240-post-transsw8.params`)을 따른다 — `EXPECT` 를 바꾸면 여기도 맞춘다.
`fw` 는 `RC_MAP_TRANS_SW=7`(SC 로 천이가 걸린다) · `VT_ELEV_MC_LOCK=0` · `COM_PREARM_MODE=0` 이라 NO GO 가 나와야 한다.
`MIS_DIST_1WP`·`CBRK_AIRSPD_CHK` 는 덤프에 없어 PX4 기본값을 넣었다.

관련: [`skills/shade01-test/SKILL.md`](../../skills/shade01-test/SKILL.md) 에이전트용 절차 ·
[`shadex/README.md`](../../shadex/README.md) 앱 · [`FC_CHANGELOG.md`](../../FC_CHANGELOG.md) 임계값 근거
