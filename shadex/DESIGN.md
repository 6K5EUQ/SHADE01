# SHADEX — 설계

SHADE01 데스크톱 지상국 앱. 실행·CLI 는 [README.md](README.md). **하트비트·포트표·백팩의 정본은 이 문서다.**

- 웹(shade01.shade-signals.com)은 **읽기 전용**이다. 제어(미션 업로드·RTL)는 SHADEX 앱만 한다.
- 화면은 웹과 같은 콕핏(`web/public/cockpit.*`)이고 `?app=1` 일 때만 미션 편집·공유·하트비트·로그 업로드가 켜진다.
  미션 탭은 웹에도 있지만 보기만 한다.
- **연습 탭**(앱만, 2026-11-17) — 안은 비행 탭 그대로, 기체만 가상이다 ([`web/public/sim.js`](../web/public/sim.js)). 조종 입력은 **조종기(Boxer)를 그 PC 에
  USB 조이스틱으로 꽂은 것만** 쓴다 — **읽기만 한다**: 연습 중 앱이 내는 요청은 GET `/api/pad`·`/api/sim/params`·`/api/live/state`(실기 시동 감시 1초) 뿐이고, 둘 다 이 PC 안에서 끝난다(FC·링크로 안 나간다).
  `sim.js` 는 연습 탭을 열 때만 불러온다(깨져도 비행 화면은 멀쩡). 실기가 시동 중이면(링크가 끊겼으면 마지막으로 본 값) 연습에 못 들어가고, 연습 중 실기가 시동되면 연습을 끝내고 실기 화면으로 돌아간다. 하트비트는 연습과 무관하게 계속 나간다(preload→main→`/api/alive`).
  `pad.py` 는 연습 탭이 묻는 동안만 장치를 열고 2초 안 물으면 닫는다. 채널은 축 0~7 = CH1~8, 버튼 = CH9~. 앱 백엔드가 `/dev/input/js*` 를 직접 읽어 `/api/pad` 로 준다([`pad.py`](backend/pad.py)) — 브라우저 Gamepad API 는 한 번 움직이기 전까지 스위치 위치를 모른다 — FC·링크와 무관하고, 빠지면 조종기 끊김(가상 RTL)이다. 그 입력으로 PX4 모드·천이·퀵슈트·RTL·미션을 흉내 낸다. 값은 저장소의 최신 FC 파라미터 스냅샷(`params/px4_params_*.params`, `-pre-` 제외)을 `/api/sim/params` 로 받아 쓴다 — 천이는 PX4 v1.17 `standard.cpp`·`FlightTaskTransition.cpp` 동작(쿼드 비중 `VT_ARSP_BLEND`→`VT_ARSP_TRANS`, 역천이 크루즈 즉시 0 · 감속 부족분만 기수 들기 `VT_B_DEC_MSS`/`VT_B_DEC_I` · 쿼드 `VT_B_TRANS_RAMP`, 천이 중 퀵슈트 `VT_FW_MIN_ALT`·`VT_FW_QC_P/R`·`VT_QC_T_ALT_LOSS`·`VT_F_TR_OL_TM`, 자동 역천이는 내릴 점까지 거리로 감속, STABILIZED 천이는 고도 안 잡음). 쿼드는 MC_AIRMODE 믹서(출력 0~1 포화), 크루즈 추력의 기수 들림(8/25 log_98 근거)을 쿼드 앞뒤 차·엘리베이터가 누르고 못 누르면 기수가 들린다. 바람 2 m/s + 돌풍. 쿼드 항력은 9/15 실비행(12.4 m/s · 13°). **FC 에는 아무것도 보내지 않는다.**
  홈·반응 수치는 실비행 로그 48편에서 왔다. FC 값은 아래 최신 스냅샷을 그때그때 읽으니 스냅샷만 남기면 따라간다 (`sim.js` 의 `P` 는 못 읽을 때의 기본값).
- rim3 앱(master)이 기체와 붙는다 (USB·LTE·ELRS). ku·gram·sw 앱(remote)은 같은 화면에서 기체 Pi5 백엔드를 거친다 (FC 미션·값 쓰기는 rim3 만, 2026-11-08) — [README](README.md#remote-app-on-ku-gram-and-sw).

| 항목 | 결정 (2026-10-15) |
|---|---|
| 스택 | Electron + 로컬 Python 백엔드 |
| 연결 | FC USB(브리지) · LTE(기체 Pi5, GPS2 UART → Tailscale) · ELRS 백팩 WiFi |
| 업로드 | **시동 꺼짐에서만** (어느 링크든) |
| 기록 | 업로드하면 `FC_CHANGELOG.md` 자동 기록 + 커밋. 푸시는 인터넷 될 때 |
| QGC | 평소 끔. 필요할 때만 shadex-link 포트로 붙는다 |

## 하트비트

PX4 근거 (소스):

- `MAV_TYPE_GCS` 하트비트가 하나라도 오면 지상국이 연결된 것으로 본다 — QGC 일 필요가 없다 (`mavlink_receiver.cpp` `handle_message_heartbeat`).
- `NAV_DLL_ACT=2` 라 **GCS 하트비트가 없으면 시동이 거부된다** ("Preflight Fail: No connection to the GCS").
- 한 번 받은 뒤 `COM_DL_LOSS_T=10` 초 끊기면 **RTL**.

그래서:

1. **GCS 하트비트는 rim3 SHADEX 앱만 보낸다.** 백엔드가 `127.0.0.1:14561`(shadex-link 상행)로 1 Hz
   `HEARTBEAT(type=GCS, sysid 255 / comp 190)` 를 보내고, shadex-link 가 **활성 링크 전부**(USB·LTE·ELRS)로 내보낸다.
2. 창(preload)이 1초마다 IPC 로 신호를 주면 `main.js` 가 `POST /api/alive` 를 보내고(창의 fetch 가 아니다), 3초 끊기면 백엔드가 하트비트를 멈춘다. 창이 멈추거나 백엔드가 죽어도 멈춘다.
3. **앱이 꺼진 채로는 시동이 안 걸리고**, 비행 중 앱이 꺼지면 **약 10초 뒤 RTL** 이다 — 비가시권 비행을 위한 의도된 동작이다.
   ARM 중에 창을 닫으려 하면 확인창이 뜬다.
4. ku·gram·sw 원격 앱은 하트비트와 무관하다 — 원격 앱 백엔드는 `alive` 를 어디로도 안 넘기고, Pi5 백엔드의 Tailscale 입구(peer entry)는 `alive` 를 403 으로 거부한다.
5. shadex-link 는 GCS 하트비트를 보내지 않는다. QGC 를 켜면 QGC 도 GCS 하트비트를 보낸다.

## 구조와 포트표

```
 FC ─USB─ mav_bridge 127.0.0.1:14550 ──┬─► 트래커 127.0.0.1:14551 (USB)
                                       │
 FC ─ELRS─ 백팩 10.0.0.1 ──────────────┤
 FC ─GPS2─ Pi5 브리지 100.113.82.108:14550 ┤  (Tailscale · LTE)
                                       ▼
                                  shadex-link (항상 켜짐)
                                   ├─► 127.0.0.1:14552 트래커 (ELRS)
                                   ├─► 127.0.0.1:14553 트래커 (LTE)
                                   ├─► 127.0.0.1:14560 ─► SHADEX 백엔드
                                   │   ◄─ 127.0.0.1:14561 (상행)
                                   └─► 127.0.0.1:14570 ─► QGC (기본 꺼짐 — SHADEX_LINK_QGC 로 연다)
                                       ◄─ 127.0.0.1:14571 (상행)
 SHADEX 앱 (Electron) ── http://127.0.0.1:4500 ── SHADEX 백엔드 (Python)
 Pi5: 브리지 127.0.0.1:14551 ─► Pi5 트래커 ─► shade-livepush(「공유」) ─► 웹
```

웹 중계(`shade-livepush`)는 기체 Pi5 가 한다. rim3 앱의 「공유」 버튼은 Pi5 백엔드 `/api/share` 로 켜고 끈다 (기본 꺼짐).

| 포트 | 누가 듣나 | 무엇 |
|---|---|---|
| `127.0.0.1:14550` | 브리지 | FC USB 시리얼 ↔ UDP. shadex-link 가 피어로 붙는다 |
| `100.113.82.108:14550` | Pi5 브리지 | FC GPS2 UART(예비 USB) ↔ UDP, Tailscale 주소. 상행은 rim3(`100.117.47.105`)만 허용 — shadex-link LTE 링크가 피어로 붙는다 |
| `127.0.0.1:14551` | 트래커 | 브리지 하행 (USB). 이 포트의 상행은 브리지가 버린다 |
| `127.0.0.1:14552` | 트래커 | shadex-link 가 넘기는 ELRS 하행 |
| `127.0.0.1:14553` | 트래커 | shadex-link 가 넘기는 LTE 하행 |
| `127.0.0.1:14560` | SHADEX 백엔드 | shadex-link 하행 (미션 응답 등) |
| `127.0.0.1:14561` | shadex-link | 백엔드 상행 (하트비트·RTL·미션) |
| `127.0.0.1:14570` | QGC | shadex-link 하행 |
| `127.0.0.1:14571` | shadex-link | QGC 상행 — 🔴 기본 꺼짐 (2026-11-18, rim3 의 아무 프로세스나 FC 에 쓸 수 있는 입구라) |
| `127.0.0.1:4400` | 트래커 | `/api/state`·`/api/playback/*` |
| `127.0.0.1:4500` | SHADEX 백엔드 | 앱 화면·API. master 백엔드는 Tailscale 입구도 연다 — Pi5 `100.113.82.108:4500` (ku·gram·sw 가 기본으로 붙는다, `SHADEX_MASTER`), rim3 `100.117.47.105:4500` (peer 만 받는다) |
| `127.0.0.1:4590` | shadex-link | 링크 선택 제어 (`GET /state`, `POST /select`) |

트래커는 **받은 포트로** 경로를 가른다 (14551 = USB, 14552 = ELRS, 14553 = LTE, `LIVE_BACKPACK_AUTOBIND=0`).
화면에 쓰는 링크는 USB > LTE > ELRS 순이다 (`LINK_PRIORITY`).

## shadex-link — 링크 서비스

`shadex/link/shadex_link.py`, systemd user 유닛 `shadex-link.service`. 설정은 `~/.config/shadex-link.env`.

- **USB**: 브리지 `127.0.0.1:14550` 에 피어로 붙는다.
- **ELRS**: 백팩 AP 에 붙어 `10.0.0.x` 주소가 생기면 그 주소의 백팩 send 포트를 잡는다 (3초마다 확인).
- **LTE**: 기체 Pi5 브리지(`--pi` / `SHADEX_LINK_PI` = `100.113.82.108:14550`, Tailscale)에 피어로 붙는다. 기본 꺼짐 — rim3 의 `~/.config/shadex-link.env` 가 켠다.
- **깨우기**: 링크마다 1 Hz 로 보낸다. 백팩·브리지가 「말을 건 곳」을 배우게 할 뿐 지상국으로 세지 않는다 —
  기본 `heartbeat-generic`(`MAV_TYPE_GENERIC`, sysid 250 / comp 191). `SHADEX_LINK_WAKE=raw|off` 로 바꾼다.
- **하행**: 받은 바이트를 그대로 트래커(ELRS → 14552, LTE → 14553 — USB 는 브리지가 14551 로 직접 준다)·백엔드(14560)·QGC(14570)로 보낸다.
- **상행**: 프레임 단위로 파싱한다.
  - HEARTBEAT·RTL(`COMMAND_LONG` `MAV_CMD_NAV_RETURN_TO_LAUNCH`)은 **활성 링크 전부**로, 그 밖은 **선택 링크 하나**로만.
  - 선택: `auto`(기본 — USB → LTE → ELRS 순으로 처음 살아 있는 링크) · `USB` · `LTE` · `ELRS`. 「살아 있음」= 최근 3초 안에 바이트를 받았다.
    고정한 링크가 5초 넘게 끊기면 살아 있는 다른 링크로 넘어가고, 살아나면 되돌아온다.
  - **미션 잠금**: `MISSION_REQUEST_LIST`·`MISSION_COUNT` 를 보낸 클라이언트가 잠금을 잡고(ACK 또는 10초), 그동안
    다른 클라이언트의 `MISSION_*` 는 버리고 로그를 남긴다.
- **하행 두절 = 자동 RTL 없음.** 앱의 LINK LOST 화면에서 「RTL」→「RTL 실행」을 두 번 눌러야 나가고, 응답을 못 보니
  3초 동안 6번 되풀이한다. 상행 두절은 FC 가 `NAV_DLL_ACT=2` 로 10초 뒤 RTL.

## 백팩

ELRS 백팩은 조종기 WiFi AP(SSID `SHADE01`, `10.0.0.1`)다. AP 프로파일은 [아래](#백팩-ap--networkmanager-프로파일).

- 백팩은 **GCS 가 먼저 말을 걸어야** 그 주소로 텔레메트리를 보낸다. 재부팅하면 GCS 주소를 잊는다 — 깨우기 패킷이
  1초 안에 다시 가르친다.
- 포트는 백팩에 묻는다 (AP 가 돌아올 때마다). 두 포트는 **반대 방향**이다:

```bash
curl -s http://10.0.0.1/mavlink
# "ports": {"listen": 14555,   ← 백팩이 듣는다. 깨우기를 여기로 보낸다
#           "send":   14550}   ← 백팩이 보낸다. shadex-link 가 10.0.0.x:14550 에서 받는다
# "ip": {"gcs": "10.0.0.100"}  ← IP UNSET 이면 보낼 곳을 모른다
```

| # | 확인 | 뜻 |
|---|---|---|
| 1 | `packets_down` 이 느나 | 안 늘면 기체·RF 문제 — 전원, 조종기 텔레메트리, TX `Link Mode = MAVLink`, 백팩 `Telemetry = wifi` |
| 2 | `ip.gcs` 가 `IP UNSET` | 깨우기가 `listen` 포트로 안 간다 — `journalctl --user -u shadex-link` |
| 3 | 늘어나는데 화면이 0 | 포트·주소 불일치 — `ports.send` 와 `ss -ulnp` 를 맞춰 본다 |
| 4 | `ip.gcs` 가 남의 IP | 다른 GCS 가 먼저 잡았다 |

`curl http://10.0.0.1/config` 가 `"RadioMaster Boxer Internal 2.4GHz TX"` 를 내는 것은 정상이다 (TX 와 백팩이 ESP 하나를 공유).

### 백팩 AP — NetworkManager 프로파일

NM 은 **SSID 로** 맞추므로 프로파일의 `802-11-wireless.ssid` 가 실제 방송 이름과 같아야 자동 재연결된다.

```bash
DEV=$(nmcli -t -f DEVICE,TYPE dev status | grep ':wifi$' | cut -d: -f1 | head -1)
read -rs -p '백팩 AP 비번: ' BP_PSK; echo      # 비번은 리포에 적지 않는다
nmcli con add type wifi con-name "SHADE01" ifname "$DEV" ssid "SHADE01" \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$BP_PSK" \
  connection.autoconnect-priority 100 \
  ipv4.method auto ipv4.never-default yes ipv6.never-default yes ipv4.dns-priority 200
nmcli -f 802-11-wireless.ssid,connection.autoconnect-priority,ipv4.never-default con show SHADE01
# SHADE01 / 100 / yes
```

**백팩 AP 에는 인터넷이 없다.** `never-default yes` 가 없으면 NM 연결성 검사가 「인터넷 없음」으로 보고
30초~2분 뒤 라디오를 다른 WiFi 로 도로 가져간다 —
`journalctl -u NetworkManager --since "5 minutes ago" | grep -E "SHADE01|new-activation"`.
`nmcli con add` 는 폴킷 권한이 필요해 SSH 로는 `Insufficient privileges` 가 난다 — 그 PC 에서 직접 한다.

## SHADEX 백엔드

`shadex/backend/server.py` — `127.0.0.1:4500`.

- **정적**: `web/public` 을 그대로 서빙한다.
- **텔레메트리**: `/api/live/state`·`/api/playback/*` 를 트래커(`127.0.0.1:4400`)로 프록시한다.
- **미션** (`mission.py`, 로직은 `tools/fc/missionlib.py`): `GET /api/mission`(FC 에서 읽기),
  `POST /api/mission/check`, `POST /api/mission/upload`(ARM 이면 거부 → 백업 → 업로드 → 되읽기 대조 →
  `FC_CHANGELOG.md` 한 줄 → 커밋 → 푸시 재시도), `GET /api/missions`·`POST /api/missions/save`·
  `/api/missions/rename`(번호는 그대로)·`/api/missions/delete`. 편집기 명령은 이륙·경유·호버·착륙·속도(178, frame 2)
  와 VTOL 이륙·착륙(84·85, 2026-11-16)이다. 호버(19)는 「선회·호버」 — 반경(p3, 80~500 m, 비면 80)을 받아 고정익이면 그 반경으로 돈다 (PX4 1.17 은 18 LOITER_TURNS 미지원). 끝은 항상 착륙 — `MIS_TKO_LAND_REQ=2` 라 착륙 없는 미션은 FC 가 거부한다.
  `GET|POST /api/mission/params` 는 미션 세팅의 FC 값(`RTL_RETURN_ALT`·`MPC_XY_CRUISE`)만 읽고 쓴다 — 쓰기는
  ARM 이면 거부 → `PARAM_SET` → 저장(`PREFLIGHT_STORAGE`) → 되읽기 → `FC_CHANGELOG.md` 한 줄 → 커밋.
  읽거나 올린 미션은 `~/.cache/shadex/fc_mission.json` → 트래커 → 웹 미션 탭으로 간다.
- **점검**: `POST /api/preflight/stream` 이 `tools/preflight/preflight.py --stream` 을 실행한다.
- **로그**: `logsync.py` — FC 로그 → 랩서버 (`shadex logs sync`).
- **공유**: `POST /api/share {on}` — rim3 백엔드는 Pi5 백엔드로 넘기고(`share_via`), Pi5 가 `systemctl --user start|stop shade-livepush` 한다. 상태는 `GET /api/share`.
- **링크 선택**: `/api/linkctl` → shadex-link `127.0.0.1:4590`.
- **지도 타일**: `/tiles/{z}/{x}/{y}` 는 `~/.cache/shadex/tiles` 를 먼저 보고 없으면 받아 저장한다.
