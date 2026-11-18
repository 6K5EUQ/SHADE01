# web/live — 실시간 트래커

FC 텔레메트리를 받아 상태 하나로 들고 있는 로컬 서버(`mav_live.py`, `shade-live` 서비스). rim3 와 기체 Pi5 가 각자 돌린다.
로컬 화면(`http://localhost:4400`)·콕핏(`/cockpit`)·SHADEX 앱·웹 중계(`livepush.py`)가 전부 여기서 읽는다.
같은 코드가 랩서버에서 웹의 `.ulg` 재생 백엔드(`shade-playback`, :4401)로도 돈다.

```bash
systemctl --user status shade-live                 # rim3 — 부팅 때 뜬다
journalctl --user -u shade-live -n 30 --no-pager
./web/live/live                                    # 손으로 (포그라운드). 먼저 서비스를 멈춰라 — 아래
```

🔴 **읽기 전용이다. FC 로 아무것도 보내지 않는다.** 근거는 아래 「상행이 없다」. 제어는 SHADEX 앱만 한다.
Claude Code 용 절차는 [`skills/shade01-live`](../../skills/shade01-live/SKILL.md).

## 어디서 데이터를 받나

설정은 `~/.config/shade-live.env` (`LIVE_LISTEN=127.0.0.1:14551,127.0.0.1:14552,127.0.0.1:14553`, `LIVE_BACKPACK_AUTOBIND=0`).

| 포트 | 경로 | 누가 보내나 |
|---|---|---|
| `127.0.0.1:14551` | **USB** | 브리지 `mav_bridge.py` ([shade-bridge](../../shade-bridge/README.md)) |
| `127.0.0.1:14552` | **ELRS** | `shadex-link` 가 백팩에서 받아 넘긴다 ([shadex/DESIGN.md](../../shadex/DESIGN.md)) |
| `127.0.0.1:14553` | **LTE** | `shadex-link` 가 기체 Pi5 브리지(Tailscale `100.113.82.108:14550`)에서 받아 넘긴다 ([pi/](../../pi/README.md)) |

경로는 **받은 로컬 포트로** 가른다 (`_link_kind()`, `LIVE_ELRS_PORTS` 기본 14552, `LIVE_LTE_PORTS` 기본 14553). 백팩 소켓은 트래커가 직접 열지
않는다 — 백팩 깨우기·포트는 shadex-link 몫이다. 포트표 정본은 [shadex/DESIGN.md](../../shadex/DESIGN.md).

**셋을 동시에 듣고, 화면에는 살아 있는 경로 하나를 쓴다** (`LINK_PRIORITY = ('USB', 'LTE', 'ELRS')`):

| 상황 | 화면이 쓰는 것 |
|---|---|
| 여럿 들어온다 | 앞선 것 — **USB → LTE → ELRS** |
| 우선 경로가 `LINK_FALLBACK_AFTER`(2초) 조용 | 다음 경로로 넘어간다 (비행 중 USB 가 빠지면 LTE, 끊기면 ELRS) |
| 우선 경로가 돌아온다 | 다시 그 경로 |
| 전부 조용 | 마지막에 말한 쪽을 유지 (값에 `(마지막)`) |

- 폴백(2초)은 `LINK_TIMEOUT`(3초)보다 짧다 — 「링크 끊김」이 뜨기 전에 갈아탄다.
- 🔴 **여러 경로의 프레임을 같은 `st.d` 에 섞지 않는다.** 갱신 주기가 달라 고도·자세가 튄다.
  아래 경로도 기록기는 경로별로 따로 적는다(`_LTE`/`_ELRS`). 🔴 USB 는 안 적는다 (2026-11-08, 지상 작업).
- 소켓 하나를 못 열어도 죽지 않는다. 하나도 못 열었을 때만 죽는다.

## 화면

로컬 화면(`/`)은 네 칸이다 — HUD | 지도 / 데이터 | 그래프. 콕핏(`/cockpit`)은 웹과 같은 파일이다
([web/README.md](../README.md)).

| 영역 | 내용 |
|---|---|
| HUD | 인공수평의 + ARMED / 모드 / 경고. 좌 테이프 **대지속도 GS**, 우 테이프 고도 AGL·상승률, 상 테이프 기수방위·코스·홈 방향 |
| HUD 좌하단 | 배터리 온도 (`BATTERY_STATUS.temperature`). 45℃ 주황 / 60℃ 빨강. ESC·모터 온도와 셀별 전압은 하드웨어가 없다 |
| 계기판 | 고도·배터리·위성 / 속도·전류·위치오차 / 모터 (기체 배치 그대로 2×2) |
| 지도 | 위성 타일 + 항적 |
| 차트 | 흘러가는 시계열. 기본은 고도·속도, 전력·자세·진동·GPS·EKF 는 켜서 본다. 마우스를 올린 동안은 창이 안 흐른다 |

### 이 화면이 지키는 규칙

- 🔴 **대기속도는 계기에 없다.** 좌측 테이프는 대지속도이고 `대지속도 GS` 라고 못박았다. 피토 값은 정지·저속에서
  센서 온도에 따라 흔들린다 — 영점 정본은 [FC_CHANGELOG 2026-10-13](../../FC_CHANGELOG.md#2026-10-13--에어스피드-영점-판정-fc-값은-안-바꿨다).
- 🔴 **색 예산.** 정상은 전부 무채색이다. `--bad` 는 지금 조치가 필요한 것에만 쓴다 — 전류>60A, 전압<21.0V,
  링크 끊김·데이터 정지, CRITICAL. 고정익·천이(`vtol≠MC`)는 정상 운용이라 `--bad`·점멸 없이 중립색으로 상태명만 띄운다 (2026-11-16 고정익 개방 — 옛 규칙은 `vtol≠MC` 를 `--bad` 로 점멸).
- 🔴 **얼어붙은 계기는 자기가 얼었다고 말한다.** `live=false` 이거나 기체 데이터가 3초 이상 멎으면 HUD 전면에
  프리즈 오버레이가 덮인다.
- 🔴 **없는 값은 안 그린다.** 기수가 없으면 0° 를 그리지 않고 `방위 없음`. 창 밖 마커는 삼각형으로 바꾼다.
- **모터는 넷이 서로 비슷한가**가 판정이다 — 20%p 넘게 벌어지면 튄 모터에만 색이 붙는다. 격자 자리는
  `grid-area` 로 박아 기체 배치와 어긋나지 않게 한다.
- **KILL** — `HEARTBEAT.system_status == MAV_STATE_FLIGHT_TERMINATION(8)` 이면 HUD 중앙에 EMERGENCY STOP 이
  점멸하고 ARM·모드 표시를 숨긴다. 스위치 채널이 아니라 FC 가 말하는 상태로 판정한다.
- 점멸은 **상위 하나에만**: KILL → 일반 경고. (VTOL 판은 점멸하지 않는다)

### 안 그리는 값

`mission`(트래커가 화면용으로 안 채운다) · `cells`(PM08 은 셀 전압을 안 준다 — `volt/6`) ·
`alt_msl`(미션·RTL 이 전부 홈 기준이다) · `radio_*`(SiK 없음) · `vz`(`climb` 과 부호만 다름) · `rc_chan` ·
지오펜스 천장선(서버가 `GF_*` 를 안 보낸다 — 박아 둔 숫자는 FC 와 조용히 어긋난다).

### 모터는 `actuator_outputs` 에서 읽는다

- 모터·서보 출력 배치는 [OPERATIONS.md](../../OPERATIONS.md) 「출력 배치」가 정본이다.
- 🔴 실시간(`SERVO_OUTPUT_RAW`, `servoN_raw` 1부터)과 재생(`actuator_outputs.output[]` 0부터)은 **세는 시작이 다르다.**
  같은 핀이 `servo3_raw` = `output[2]` 다. 한쪽 숫자를 다른 쪽에 옮겨 붙이지 마라.
- 🔴 `actuator_motors` 는 쓰지 않는다 — 이 기체 로그에서 대부분 무효값이다.

### 진동·EKF

- 진동은 `vehicle_imu_status.accel_vibration_metric` 에 있다 (`vibration` 토픽 없음). 클리핑은 부팅 후 누적이라
  비행별 횟수는 (끝값 − 첫값).
- EKF 자기 비율은 v1.17 에서 `hdg_test_ratio` 다 (`mag_test_ratio` 없음). 둘 다 받아 먼저 잡히는 쪽을 쓴다.

## 화면을 고쳤으면 자체검사를 돌려라

`?demo=1` 합성 피드를 띄워 DOM 을 실측한다 — FC 없이 돈다. **FAIL 이 0 이어야 배포한다.**

```bash
.venv/bin/python tools/web/cdpshot.py \
  http://127.0.0.1:4400/_selftest.html /tmp/st.png 150 \
  "document.body.innerText.match(/\d+ PASS[^\n]*/)?.[0]" 1440x3000
```

완주에 ~150초 걸린다. 마지막 줄 「완료. FAIL 이 0 이어야 배포한다」가 보여야 다 돈 것이다.
수동 확인: `/?demo=1`, `/?demo=1&roll=90&pitch=10`, `/?demo=1&cur=61`, `/?demo=1&sys=8`(KILL).

`chart.js`·`app.css` 는 `web/public/` 의 것을 그대로 쓴다 — 이 폴더만 떼어 옮기지 마라.

## 로그 재생 (`.ulg`)

같은 계기로 지난 비행을 본다. 서버가 로그를 라이브와 **같은 모양(`d`)** 으로 구워 주므로 계기 코드는 같다.
콕핏은 로그 탭 목록에서 고른다 ([web/README.md](../README.md)).

🔴 **서버에는 「열린 파일」이 없다.** 모든 요청이 `?name=` 으로 로그를 지정하고, 시각은 브라우저가 정한다.
보는 사람마다 따로 재생해도 서로 안 밟는다. 구운 결과는 디스크 캐시(gzip JSON)에 남고 메모리에는 최근 3개만 둔다.

| 경로 (전부 GET) | 하는 일 |
|---|---|
| `/api/logs` | 목록. 정본은 랩서버 (`logsource.py`) |
| `/api/playback/open?name=` | 굽기 시작 (비동기). **목록에 있는 이름만** 연다 — 경로 탈출 차단 |
| `/api/playback/info?name=` | `idle` · `loading` · `ready` · `error` |
| `/api/playback/frames?name=` | 비행 전체 프레임 — 콕핏이 열 때 한 번 받아 보간한다 |
| `/api/playback/series?name=` | 차트용 전량 시계열 |
| `/api/playback/state?name=&t=<초>` | 그 시각의 상태 — `/api/state` 와 같은 모양 |

- 이 PC 에 없는 로그는 열 때 랩서버에서 그 파일 하나만 받아 온다 (`logsource.ensure_local`).
  랩서버가 죽어도 로컬 사본으로 목록이 뜬다 (`source: 'local'`).
- 🔴 **`pyulog` 를 직접 부르지 않는다.** [`playback.py`](playback.py) 는 `qgclog._load()` 를 거친다 — [PARSING.md](../../PARSING.md).
- 잘린 로그도 `_repair()` 를 거쳐 열리고 「복구됨」이라 적는다.
- 재생 중임을 화면이 말한다 — 테두리 강조, 링크 점 「로그 재생」, 원천 `LOG`. 재생 중에는 실시간 폴을 멈춘다.

### 랩서버 재생 서비스

웹 `/api/playback/*` 는 `server.js` 가 `127.0.0.1:4401` 로 그대로 넘긴다. 유닛은 [`shade-playback.service`](shade-playback.service).

```bash
systemctl --user status shade-playback     # 랩서버에서
```

- `~/shade01-venv` 에 `pymavlink` 이 있어야 한다.
- `SHADE_LOG_HOST=` (빈 값)로 띄운다 — 「내가 정본이다」라는 뜻이다. 안 비우면 자기에게 ssh 를 시도해 목록이 빈다.
- `web/live/` 를 고쳤으면 **이것도 재시작**해야 웹 재생에 반영된다.

## 기록 (`.tlog`)

야외에서 ARM 하면 링크로 받은 바이트를 `.tlog`(QGC 표준 형식)로 적는다. 파일은 rim3 의 `logs/live/` 에만 쓴다.

```
logs/live/2026-09-05_18-24-03_KST_USB.tlog      USB 직결로 받은 것 (2026-11-08 부터 안 적는다)
logs/live/2026-09-05_18-24-03_KST_LTE.tlog      LTE(Pi5)로 받은 것
logs/live/2026-09-05_18-24-03_KST_ELRS.tlog     ELRS 로 받은 것
```

2026-11-08 이전의 `_FC` 는 USB·LTE 를 한 파일에 적은 옛 이름이다. 목록·재생은 그대로 된다.

- **`.ulg` 의 대체가 아니다.** 텔레메트리로 나온 것만 있다 — 「그때 링크가 무엇을 봤나」를 남긴다.
- **블랙박스** — ARM 하면 연다. LTE·ELRS 는 ARM 중에 적은 것이면 GPS·크기와 상관없이 **전부** 남긴다
  (GPS 고장 추락도 남게 2026-11-07, 비행은 전부 남기고 지우는 것은 사용자 2026-11-08). USB 직결만 **야외** 판정(`fix_type >= 3`, 위성 6기 이상 `REC_MIN_FIX`/`REC_MIN_SATS`)을 한 번이라도 넘어야 남긴다.
  1초마다 디스크에 쓴다 — 링크가 다 끊겨 파일이 열린 채여도 받은 데까지는 있다.
- 파일명은 **KST**, ARM 마다 새 파일. DISARM 뒤 10초(`REC_TAIL_S`) 더 적고 닫는다. 꼬리 중 다시 ARM 하면 이어 쓴다.
- **경로마다 파일이 갈린다.** 같은 비행은 같은 세션 시각을 달고, 목록이 90초(`REC_GROUP_S`) 안의 것을 한 줄로 묶는다.
- **크기 문턱은 링크마다 다르다** (`REC_MIN_KEEP_BYTES`): USB **1 MB**, ELRS·LTE **50 KB**(ARM 을 못 본 파일에만).
  판정은 파일마다 따로 한다. 30일 지나면 지운다.
- `systemctl stop/restart`(SIGTERM)도 Ctrl-C 와 같이 열린 파일을 fsync 하고 닫고 판정한다.
- 버릴 때는 이유를 찍는다: `journalctl --user -u shade-live | grep 기록` → `기록 시작` / `기록 종료` / `기록 버림 (…)`.
- 하단 바: `REC ELRS+LTE` 적는 중 · `실내대기` ARM 했지만 야외 판정 미달 · `기록 오류` 디스크 문제.
- 디스크가 차도 트래킹은 계속된다. `--no-record` 로 끄고, `--rec-dir`·`LIVE_TLOG_DIR` 로 옮긴다.
- `logs/live/` 는 `.gitignore` 된다.

로컬 `.tlog` 재생 API — 서버가 State 를 과거 프레임으로 채워 흘린다:

| 경로 | 하는 일 |
|---|---|
| `/api/recordings` | 목록 — 비행 단위로 묶여 나온다 |
| `/api/play/load?name=<파일>` | 연다. 파일명만 받는다 |
| `/api/play/play` · `/pause` · `/seek?t=` · `/speed?v=` · `/unload` | 조작 |

## 웹 중계 — `livepush.py`

```
[FC] ─UART/USB─► [Pi5 트래커 :4400] ─HTTPS POST (LTE)─► [랩서버] ─► 웹 콕핏
```

- **0.1초마다**, gzip 으로, **증분**(`since`·`msince` — 항적·메시지는 새것만)으로 올린다. 서버가 `Content-Encoding` 을 보고 푼다.
- `shade-livepush.service` — **기체 Pi5 가 돌린다** (2026-11-06, rim3 의 옛 중계는 껐다). **rim3 SHADEX 앱의 「공유」 버튼이 Pi5 의 이것을 켜고 끈다** (기본 꺼짐). 웹 실시간이 `—` 이면 먼저 이것이 꺼졌는지 본다.
- 기체 Pi5 에서만 의미가 있다. 기체가 없는 PC 에 켜면 「끊김」만 올라간다.
- `LIVE_PUSH_KEY` 는 Pi5 의 `~/.config/shade-live.env` 에 둔다 — 리포는 public 이라 커밋 금지.
- Cloudflare 가 `Python-urllib` User-Agent 를 막는다(`error code: 1010`, 키와 무관한 403) — 자기 UA 를 보낸다.
- 한 방향뿐이다. 서버에서 받은 것을 FC 로 보내는 경로는 없다.

## 상행이 없다 — 어떻게 보장하나

| 막은 방법 | 확인 |
|---|---|
| 소켓에 `sendto`/`send` 호출이 코드에 없다 | `grep -n "sendto" web/live/mav_live.py` |
| 파서를 `MAVLink(None)` 으로 만든다 — 출력 파일이 없다 | 실수로 `*_send()` 를 불러도 예외가 난다 |
| `mavutil.mavlink_connection()` 을 안 쓴다 | 그 래퍼는 하트비트를 자동으로 되쏜다 |
| HTTP 는 `do_GET` 만 있다 | POST 는 501 |
| HTTP 는 `127.0.0.1`·`::1` 에만 바인딩 | `ss -tlnp \| grep 4400` |
| 브리지가 14551 에서 온 UDP 를 FC 로 안 보낸다 | `mav_bridge.py` 의 `READONLY_PORTS` |

## API (로컬 트래커)

| 경로 | 하는 일 |
|---|---|
| `/api/state` (= `/api/live/state`) | 현재 상태. `?since=`·`?msince=` 로 항적·메시지 증분, `?track=0` 이면 항적 생략 |
| `/api/link?pin=auto\|USB\|LTE\|ELRS` | 화면에 쓸 경로 고정. 배지를 누르면 자동 → USB → LTE → ELRS → 자동으로 돈다. **이 PC 의 프로그램만** (Host 검사) |
| `/api/reset` | 항적·메시지를 비운다. 이 PC 만 |
| `/api/logs`, `/api/playback/*` | 위 「로그 재생」 |
| `/api/recordings`, `/api/play/*` | 위 「기록」 |

`/api/state` 응답에 `rec`(기록 상태)·`play`(재생 상태)가 함께 나온다.

## 구조

```
mav_live.py        UDP 수신 → MAVLink 디코딩 → 상태 1개 → 로컬 HTTP (+ .tlog 기록, .ulg 재생)
playback.py        .ulg → 라이브와 같은 모양의 프레임 열
logsource.py       로그 목록 (정본 랩서버) · 한 파일 받아 오기
lognames.py        로그 이름을 QGC 규칙(log_<번호>_<종료시각 KST>.ulg)으로 표시
livepush.py        상태 → 웹 (단방향)
public/            로컬 화면 (index.html·live.js·live.css·_selftest.html)
live               손으로 띄우기
```

| 유닛 | 도는 곳 | 하는 일 |
|---|---|---|
| `shade-live.service` | rim3 (Pi5 도 로컬 트래커) | 트래커 (`~/.config/shade-live.env`) |
| `shade-livepush.service` | **Pi5** | 웹 중계 (LTE) — rim3 앱 「공유」가 켜고 끈다 |
| `shade-playback.service` | 랩서버 | 웹 `.ulg` 재생 (:4401) |
| `shadex-link.service` | rim3 | ELRS 하행을 14552, LTE 하행을 14553 으로 넘긴다 ([shadex/DESIGN.md](../../shadex/DESIGN.md)) |

폴링(5Hz)이지 WebSocket 이 아니다 — 서버는 「지금 상태」 하나만 들고, 끊겨도 다음 폴에서 저절로 복구된다.

## 알아 둘 것

- **GPS fix 전의 「고도」는 기압 AMSL 자리표시다** (`d.alt_src = baro`). fix 가 잡히면 홈 기준 상대고도로 바뀐다.
- PX4 는 `ESTIMATOR_STATUS` 를 보낸다 (`EKF_STATUS_REPORT` 아님). 값은 비율이고 1.0 을 넘으면 혁신 검사가 깨지는 중이다.
- `BATTERY_STATUS.voltages[]` 는 미사용 표식 **65535 만** 거른다 — PM08 은 총 전압을 첫 칸에 65534 단위로 쪼개 넣는다.
- 차트 표본은 조기반환보다 위에서 뽑는다 — 링크가 죽으면 null 을 넣어 선을 끊는다.
- 🔴 **NaN 하나가 화면 전체를 끈다.** `json.dumps` 의 `NaN` 은 유효한 JSON 이 아니다. `dumps_json()` 이 null 로 바꾼다.
  API 는 파서를 거쳐 확인한다:

  ```bash
  curl -s "http://localhost:4400/api/state?track=0" | python3 -m json.tool >/dev/null && echo OK
  ```

- chart.js 에 색을 넘길 땐 `cssVar()` 를 거친다 — SVG 속성은 `var(--…)` 를 풀지 않는다.
- PX4 모드는 `custom_mode` 상위 바이트에 있다. pymavlink 의 `mode_mapping` 은 ArduPilot 용이다.

## 장애 대응

| 증상 | 확인 | 대응 |
|---|---|---|
| 「서버 없음」 | `systemctl --user is-active shade-live` | `systemctl --user restart shade-live` |
| 서비스는 ON 인데 「서버 없음」 | `curl … \| python3 -m json.tool` | 응답에 NaN — 위 「알아 둘 것」 |
| 「링크 없음」 (USB) | `journalctl --user -u shade-bridge \| grep "udp=" \| tail -1` | 브리지가 `127.0.0.1:14550` 으로 떠 있고 FC 가 꽂혔는지 — [shade-bridge](../../shade-bridge/README.md) |
| 「링크 없음」 (LTE) | `journalctl --user -u shadex-link -n 20` | Pi5 브리지(`100.113.82.108`)가 살아 있는지, Tailscale 이 붙었는지 — [pi/](../../pi/README.md) |
| 「링크 없음」 (ELRS) | `journalctl --user -u shadex-link -n 20` | 백팩 AP 에 붙었는지, 백팩 점검표 — [shadex/DESIGN.md](../../shadex/DESIGN.md#백팩) |
| 값이 멈춤 | 헤더의 `pkt` 가 느나 | 안 늘면 링크가 끊긴 것. 늘면 FC 가 그 메시지를 안 보낸다 |
| 차트가 빈 채 | `/chart.js` 404 인가 | `web/public` 폴백을 확인 |
| 웹 실시간이 `—` | 앱 「공유」, `systemctl --user is-active shade-livepush` | 공유를 켠다 |

### 코드를 고치며 손으로 띄울 때

손으로 띄운 것과 systemd 유닛이 같은 포트를 다툰다 — 어느 쪽이 이기든 조용하다.
**먼저 유닛을 멈추고, 끝나면 유닛으로 되돌린다.** 손으로 띄운 프로세스를 남기지 마라.

```bash
systemctl --user stop shade-live          # 트래커를 고칠 때
ss -lunp | grep -E '145[0-9][0-9]'        # 누가 포트를 쥐고 있나
systemctl --user start shade-live
systemctl --user is-active shade-live shade-bridge shadex-link
```

| 보이는 것 | 뜻 |
|---|---|
| `127.0.0.1:14550` | `shade-bridge` |
| `127.0.0.1:14551` · `14552` · `14553` | 트래커 (USB · ELRS · LTE) |
| `127.0.0.1:14561` | `shadex-link` 상행 (QGC 용 14571 은 기본 꺼짐) |
| `10.0.0.x:14550` | `shadex-link` 의 백팩 소켓 |
| `0.0.0.0:14550` | 🔴 와일드카드 — 백팩 포트까지 먹는다. 브리지 `MAV_BIND` 확인 |
