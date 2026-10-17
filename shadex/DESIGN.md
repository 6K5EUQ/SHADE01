# SHADEX — SHADE01 데스크톱 지상국 앱 설계

## Context

지금 지상 화면은 웹(shade01.shade-signals.com)이다. 데이터는 FC → rim3 → 랩서버를 거치는 **한 방향 읽기 전용** 이라
미션 웨이포인트를 볼 수도, 올릴 수도 없다. 그래서 현장에서는 아직 QGC 가 필요하다.

목표는 **QGC 를 대체하는 리눅스 데스크톱 앱 SHADEX** 다.
- rim3 에 설치하고 BEWEX 처럼 아이콘으로 실행한다. 인터넷 없이 로컬에서 지연 없이 돈다.
- 화면은 지금 웹 콕핏과 같고 **미션 탭**을 더한다. 미션 탭에서는 웨이포인트 보기·지도 편집·업로드를 한다.
- 웹은 로그 분석·비행 후 보기와, 원할 때 켜는 실시간 공유로 남는다.

**사용자 결정 (2026-10-15)**

| 항목 | 결정 |
|---|---|
| 스택 | Electron (BEWEX 방식) + 로컬 Python 백엔드 |
| 연결 | ELRS 백팩 WiFi · FC USB(브리지) · Pi 컴패니언(GPS2 UART) |
| 1차 범위 | 보기 + 미션. 모드·시동·파라미터 쓰기는 다음 단계 |
| 업로드 | **시동 꺼짐에서만** (어느 링크든) |
| 편집 | 지도 편집까지 (점 추가·이동·삭제, 고도·호버시간, `missions/NN-*.plan` 저장) |
| 오프라인 지도 | 비행장 미리 저장 + 본 만큼 자동 캐시 |
| 웹 공유 | 앱의 버튼으로 켜고 끔 |
| 기록 | 업로드하면 `FC_CHANGELOG.md` 자동 기록 + 커밋. 푸시는 인터넷 될 때 |
| QGC | 평소 끔. 필요할 때만 켬 (아래 「QGC 와 하트비트」) |
| 대상 | SHADE01 만, rim3 에만 설치 |
| 이름 | SHADEX |

## QGC 와 하트비트 — 조사 결과 (PX4 소스)

- PX4 는 **`MAV_TYPE_GCS` 하트비트가 하나라도 오면** 지상국이 연결된 것으로 본다. QGC 일 필요가 없다
  (`mavlink_receiver.cpp:2154-2164`).
- 부팅 직후에는 「지상국 끊김」 상태다(`Commander.cpp:708`). `NAV_DLL_ACT=2` 라 **GCS 하트비트가 없으면 시동이 거부된다**
  (`rcAndDataLinkCheck.cpp:80-97`, "Preflight Fail: No connection to the GCS").
- 하트비트를 한 번 받은 뒤 `COM_DL_LOSS_T=10` 초 끊기면 **RTL** 이 걸린다(`Commander.cpp:2847-2852`).
- 지금은 `backpack_poke.py` 가 **백팩 WiFi 에 붙었을 때만** GCS 하트비트를 1 Hz 로 보내 이 조건을 채운다. USB 직결로는 안 보낸다.
- **결론**: QGC 를 평소 꺼도 된다. **GCS 하트비트는 SHADEX 앱이 보낸다** (사용자 결정 2026-10-15).
  1. 앱이 켜져 있으면 **활성 링크 전부(USB·ELRS·Pi)** 로 1 Hz 를 보낸다. 앱이 꺼지면 아무도 안 보낸다.
  2. 그래서 **앱이 꺼진 채로는 시동이 안 걸리고**, 비행 중 앱이 꺼지거나 멈추면 **10초 뒤 RTL** 이다.
     비가시권 비행에서 지상국이 죽은 것을 비상으로 다루는 의도된 동작이다.
  3. 창이 멈춰도 하트비트가 계속 나가면 안 된다. 창이 백엔드에 1초마다 신호를 보내고, 3초 끊기면 백엔드가 하트비트를 멈춘다.
  4. 백팩은 「먼저 말을 건 지상국」에게만 텔레메트리를 준다. QGC 를 켤 때는 백팩에 직접 붙지 말고
     링크 서비스가 여는 로컬 포트로 붙어야 한다. 미션 송수신은 한 번에 하나만 하도록 링크 서비스가 막는다.
     QGC 도 GCS 하트비트를 보내므로, QGC 만 켜 둔 상태에서도 시동·비행은 된다.

## 구조

```
 FC ─USB─ mav_bridge (그대로) ─UDP 14551──────────────► mav_live 트래커 (USB 포트) ─► livepush(버튼) ─► 웹
  │                         └─UDP 14550 (피어)──┐
  └─ELRS─ 백팩 10.0.0.1 ─────────────────────► shadex-link  ─UDP 14552──► mav_live 트래커 (ELRS 포트)
  └─GPS2─ Pi ──(UDP, 나중)───────────────────►  (항상 켜짐)  ─127.0.0.1:14560 ◄─► SHADEX 백엔드 (읽기·쓰기)
                                                            ─127.0.0.1:14570 ◄─► QGC (원할 때만)
 SHADEX 앱 = Electron 창 ── http://127.0.0.1:4500 ── SHADEX 백엔드 (Python)
                                 ├─ 텔레메트리: 트래커 /api/state 를 그대로 씀 (localhost:4400)
                                 ├─ 미션: 다운로드·검사·업로드·되읽기 (shadex-link 경유)
                                 ├─ 지도 타일: 디스크 캐시 프록시 /tiles/{z}/{x}/{y}
                                 └─ 점검·기록·공유 버튼
```

### 1. `shadex-link` — 링크 서비스 (항상 켜짐, systemd user)

`backpack_poke.py` 를 대체한다. 새 파일 `shadex/link/shadex_link.py`.
- 🔴 **이 서비스는 GCS 하트비트를 보내지 않는다.** GCS 하트비트는 앱만 보낸다 (위 「QGC 와 하트비트」).
- **ELRS**: 백팩 AP 에 붙으면 `10.0.0.x:14550` 을 잡는다. 백팩이 텔레메트리를 주도록 1 Hz 로 「깨우기」 패킷을 보낸다.
  이 패킷은 PX4 가 지상국으로 세지 않는 것이어야 한다. 후보는 `MAV_TYPE_GCS` 가 아닌 하트비트나 MAVLink 가 아닌 바이트다.
  P0 에서 실기로 고른다. 기준은 두 가지다: 백팩이 텔레메트리를 주는가, FC 가 지상국 연결로 안 보는가(`gcs_connection_lost` 유지).
  포트 탐색은 `backpack_poke.py` 의 `_ap_up`·`/mavlink` 조회를 옮겨 쓴다.
- **USB**: 브리지 `udpout:100.117.47.105:14550` 에 피어로 붙는다. 브리지가 피어를 등록하는 데도 같은 「깨우기」 패킷을 쓴다.
  브리지 → 트래커(14551)는 지금 그대로 둔다.
- **Pi**: 나중에 Pi 가 GPS2 UART 를 UDP 로 내보내면 같은 방식의 링크 하나로 추가한다 (1차 범위 밖, 자리만 만든다).
- **배분**: 링크에서 받은 바이트를 그대로 트래커(ELRS → 14552), SHADEX 백엔드(14560), QGC(14570)로 보낸다.
  트래커 쪽은 지금처럼 읽기 전용이다.
- **상행**: 14560·14570 에서 온 것만 활성 링크로 보낸다.
  - **미션 잠금**: `MISSION_COUNT`·`MISSION_REQUEST_LIST` 를 본 클라이언트가 전송을 끝내거나(ACK) 10초 지날 때까지,
    다른 클라이언트의 `MISSION_*` 는 버리고 로그를 남긴다.
  - 클라이언트(앱·QGC)의 하트비트는 **활성 링크 전부**로 그대로 내보낸다. 그래서 앱 하트비트가 USB·ELRS 양쪽으로 간다.
  - RTL 명령(`COMMAND_LONG` `MAV_CMD_NAV_RETURN_TO_LAUNCH`)도 **활성 링크 전부**로 간다. 하행이 끊기면 선택 링크가 없어져 다른 명령은 버려지지만, RTL 은 살아 있을 수 있는 상행으로 나가야 한다 (2026-10-17).
    하행 두절 = 자동 RTL 없음. 앱의 LINK LOST 화면에서 「RTL」→「RTL 실행」 두 번 눌러야 나가고, 응답을 못 보니 3초 동안 6번 되풀이한다. 상행 두절은 FC 가 `NAV_DLL_ACT=2` 로 10초 뒤 RTL.
- **mav_live 변경 (작게)**: `Listeners` 의 백팩 자동 바인딩을 끈다. 경로 구분(`_link_kind`)을 송신 IP 대신
  **받은 포트**로 한다 (14551 = USB, 14552 = ELRS). 웹·livepush 흐름은 그대로다.

### 2. SHADEX 백엔드 (Python, 앱이 띄움, `127.0.0.1:4500` 만 바인딩)

새 디렉토리 `shadex/backend/`. 표준 라이브러리 http.server 와 pymavlink(`.venv`)를 쓴다.
- **정적 파일**: `web/public` 을 그대로 서빙한다 (cockpit.html·js·vendor·model).
- **GCS 하트비트**: shadex-link(14560)로 1 Hz `HEARTBEAT(type=GCS, sysid 255)` 를 보낸다.
  창이 `POST /api/alive` 를 1초마다 보내고, 3초 끊기면 하트비트를 멈춘다. 백엔드가 죽어도 당연히 멈춘다.
  화면 상단에 「지상국 하트비트 송신 중」 상태를 점(녹색)으로 표시한다.
- **텔레메트리**: `/api/live/state`·`/api/playback/*` 를 트래커(localhost:4400)로 프록시한다. 파싱을 다시 만들지 않는다.
  트래커에 `MISSION_CURRENT` 의 `total`·`mission_state`·`mission_mode` 를 더해 `d.wp_total`·`d.mis_state` 로 낸다.
- **미션 API**
  - `GET /api/mission`: FC 에서 다운로드한다 (shadex-link 14560 경유, 출처 sysid 250 / comp 190).
  - `POST /api/mission/check`: `.plan` 검사만 한다.
  - `POST /api/mission/upload`: ARM 이면 거부한다. 검사 → 업로드 → 되읽기 대조 → 기록 순서로 한다.
  - `GET /api/missions`·`POST /api/missions/save`: `missions/NN-*.plan` 목록·저장. 번호는 자동으로 붙인다.
- **미션 로직은 재사용**한다. `tools/fc/mission_push.py` 의 `check`·`load_plan`·`upload`·`download`·`compare`·
  `to_plan`·pymavlink 패치를 `tools/fc/missionlib.py` 로 떼어 낸다. 연결은 하트비트를 먼저 쏘는 UDP 를 지원한다
  (`preflight.py connect()` 방식). `mission_push.py` 는 그 라이브러리를 부르게 바꾼다 (CLI 동작은 같다).
  ELRS 에서는 항목 간 타임아웃을 늘리고 재요청을 넣는다.
- **자동 기록**: 업로드에 성공하면 이렇게 한다.
  1. 업로드 직전에 `backup` 으로 FC 의 이전 미션을 받아 둔다.
  2. `FC_CHANGELOG.md` 표 맨 위에 KST·`rim3`·링크(ELRS/USB/Pi)·`.plan` 이름·이전 → 이후 항목 수를 한 줄 적는다.
  3. `git commit` 한다 (`fc: mission upload <파일>`).
  4. 인터넷이 될 때 `git push` 를 재시도한다. 앱 상단에 「푸시 대기 n」 을 표시한다.
- **점검**: `POST /api/preflight/stream` 은 `tools/preflight/preflight.py --stream` 을 직접 실행한다. 로컬에선 비밀번호가 없다.
- **공유 버튼**: `POST /api/share {on}` 은 `systemctl --user start|stop shade-livepush` 를 실행한다. 상태는 `GET /api/share` → `{on}`.
- **지도 타일**: `/tiles/{z}/{x}/{y}` 는 `~/.cache/shadex/tiles` 를 먼저 보고, 없으면 arcgis 에서 받아 저장한다.
  `shadex/tools/prefetch_tiles.py --lat --lon --radius 2km --zoom 14-19` 로 비행장을 미리 저장한다
  (기본값: 이륙점 35.1811, 128.5538).

### 3. Electron 셸 (`shadex/app/`)

BEWEX 패턴을 그대로 따른다 (`~/BEWEX/scripts/bewe-run.sh`, `install-desktop.sh`).
- `main.js`: 백엔드(`.venv/bin/python shadex/backend/server.py`)를 자식으로 띄운다. 준비되면
  `http://127.0.0.1:4500/cockpit?app=1` 창을 연다. 창을 닫으면 백엔드도 끈다. 그러면 하트비트가 멈춘다.
  비행 중(ARM)에 창을 닫으려 하면 「닫으면 10초 뒤 RTL」 확인창을 띄운다.
- `scripts/shadex-run.sh`: nvm 으로 node 를 찾고, 필요하면 `npm ci` 를 한 뒤 electron 을 실행한다.
  소스에서 바로 돌아서 `git pull` 이 곧 업데이트다.
- `scripts/install-desktop.sh`: `~/.local/share/applications/shadex.desktop` 과 아이콘·바탕화면 사본을 만든다.

### 4. 화면 (cockpit.html / cockpit.js — 웹과 같은 파일)

- **앱 모드** (`?app=1`)에서만 상단 탭에 「미션」(`data-t="mis"`)과 「공유」 토글이 보인다. 웹 화면은 바뀌지 않는다.
- **미션 탭**
  - 지도(Leaflet, 앱 모드에선 `/tiles` 를 씀) 위에 웨이포인트·경로를 그린다. 현재 항목(`wp_seq`)을 강조한다.
  - 상태는 「미션 2/3 · 진행 중」 처럼 한 줄로 보인다.
  - 편집: 지도를 클릭해 점 추가, 드래그로 이동, 우클릭으로 삭제. 항목 표에서 명령(22/16/19/21만)·고도·호버초를 고친다.
  - 버튼 3개: 「FC 에서 읽기」, 「파일」(열기/저장), 「업로드」.
  - 업로드는 시동 중이면 회색이다. 누르면 확인창이 뜬다 (항목 수·링크·검사 결과). 끝나면 되읽기 대조 결과를 보여준다.
  - 금지 명령(84·85·3000)은 메뉴에 없다. 불러온 파일에 있으면 업로드를 막는다.
- **로컬에서 깨진 것 고침**: `loadRec` 이 `{logs:[]}` 형태도 받게 한다(`cockpit.js:1835`). 점검 탭은 백엔드 엔드포인트로 동작한다.
- 지도·공간 뷰의 타일 URL(`cockpit.js:982`, `:1359`)은 앱 모드면 `/tiles/...` 로 바꾼다.
- 미리보기 이미지를 먼저 보여주고 확인받은 뒤 만든다 (`preview-before-build`).

## 단계 (각 단계마다 확인 후 다음)

| 단계 | 내용 | 끝났다는 기준 |
|---|---|---|
| P0 | `shadex-link` + mav_live 포트 구분, `backpack_poke` 퇴역, 「깨우기」 패킷 선정 | 백팩·USB 모두 트래커·웹이 지금과 같다. 앱이 없을 때 FC 는 지상국 끊김(`gcs_connection_lost=1`)이다 |
| P1 | Electron 셸 + 백엔드(GCS 하트비트 포함) + 로컬 기록·점검·타일 캐시·공유 버튼 | 인터넷 끊고 아이콘으로 실행하면 3D·지도·점검이 뜬다. 앱을 켜면 지상국 연결, 끄면 10초 뒤 끊김 |
| P2 | 미션 보기 (다운로드·지도 표시·진행 상태) | FC 의 02 미션 3항목이 지도에 보이고 진행 표시가 맞다 |
| P3 | 미션 편집·업로드·자동 기록 | 시동 꺼짐에서 USB·ELRS 로 업로드, 되읽기 일치, FC_CHANGELOG 행·커밋이 생긴다 |

## 고치거나 만드는 파일

- 새로 만듦: `shadex/link/shadex_link.py`, `shadex/backend/server.py`, `shadex/app/{main.js,preload.js,package.json}`,
  `shadex/scripts/{shadex-run.sh,install-desktop.sh}`, `shadex/tools/prefetch_tiles.py`, `tools/fc/missionlib.py`,
  systemd 유닛 `shadex-link.service` (`shade-backpack.service` 대체)
- 고침: `web/live/mav_live.py` (백팩 자동 바인딩 끄기, 포트 기반 경로 구분, MISSION_CURRENT 필드 추가),
  `tools/fc/mission_push.py` (missionlib 사용), `web/public/cockpit.html`·`cockpit.js` (앱 모드·미션 탭·타일 URL·loadRec)
- 문서: `OPERATIONS.md` 링크 구성, `missions/README.md` 올리는 법, `CLAUDE.md` 문서 지도, `shadex/README.md`

## 검증

- **P0**
  - 브리지만 켜고 USB 경로를 확인한다. 웹에 `link: USB` 로 실시간이 뜨는지 본다.
  - 백팩 AP 에 붙어 ELRS 경로를 확인한다. 트래커가 `ELRS` 로 넘어가는지 본다.
  - 앱이 꺼져 있으면 FC `listener vehicle_status` 의 `gcs_connection_lost=1` 이고, 점검에 "No connection to the GCS" 가 떠야 한다.
    이 상태에서도 백팩 텔레메트리는 들어와야 한다 (「깨우기」 패킷이 지상국으로 안 세어지는지 확인).
- **하트비트·RTL (실내, 배터리 없음, 시동 안 함)**
  - 앱을 켜면 USB·ELRS 양쪽 경로에서 `gcs_connection_lost=0` 이 돼야 한다.
  - 앱을 끄거나 창을 멈추면(`kill -STOP`) 약 10초 뒤 `gcs_connection_lost=1` 이 돼야 한다.
  - 비행 중 RTL 전환은 `NAV_DLL_ACT=2` 의 실제 동작이다. 첫 야외 시험에서 낮은 고도의 호버 중 앱을 꺼서 확인한다.
- **미션 잠금**: QGC 를 14570 에 붙인 채 앱에서 다운로드하고, QGC 다운로드를 동시에 걸어 하나만 진행되는지 본다.
- **오프라인**: eduroam·LTE 를 끄고 앱을 실행한다. 캐시된 비행장 타일과 3D 가 뜨는지 본다.
- **미션 (실내·USB 전원·배터리 없음)**
  - `missions/02-hover-test.plan` 을 업로드한다.
  - 되읽기가 일치하는지, `FC_CHANGELOG` 행과 커밋이 생기는지 본다.
  - 시동 상태에서 업로드 버튼이 막히는지 본다. fakefc(`tools/preflight/fakefc.py`)로 ARMED 를 흉내 내 확인한다.
  - ELRS 업로드는 야외에서 조종기를 켠 채 한다.
- 기존 도구 회귀: `mission_push.py backup/verify/push`, `./shade01 test`, livepush → 웹 실시간이 그대로 동작해야 한다.
