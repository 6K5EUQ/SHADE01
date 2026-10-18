# QGroundControl (QGC) — 접속 절차

[Striver Mini VTOL](../../airframes/striver-mini-vtol/README.md) 기체([Pixhawk 6C Mini](../../components/fc/holybro-pixhawk-6c-mini/README.md) / PX4)를
QGC 로 보고 설정하는 절차. 배선·부품 사양은 각 부품 문서에 있다.

| 항목 | 값 |
|---|---|
| 버전 | **QGroundControl v5.1.4** — 직접 빌드 + VTOL 패치 ([BUILD.md](BUILD.md)) |
| rim3 | `~/SHADE01/qgc-5.1.4/bin/QGroundControl` (`.deb` 를 홈에 푼 것) |
| 대상 FC 펌웨어 | PX4 v1.17.0 커스텀 |
| 프로토콜 | MAVLink v2 |

> 버전 확인: QGC 실행 → 좌상단 **Q 아이콘** → `About`.

🔴 **평소에는 QGC 를 끈다.** 지상국 하트비트·미션 업로드는 [SHADEX 앱](../../shadex/README.md) 이 한다.
QGC 도 GCS 하트비트를 보내므로 QGC 만 켜 둔 상태에서도 시동·비행은 된다 —
[하트비트](../../shadex/DESIGN.md).

---

## 설치 (Ubuntu)

### 1. 시리얼 권한

USB 직결을 쓰려면 계정이 `dialout` 그룹이어야 한다. **재로그인해야 적용된다.**

```bash
sudo usermod -aG dialout $USER
sudo apt remove -y modemmanager        # FC USB 포트를 가로채므로 제거
```

### 2. 바이너리

rim3 은 [BUILD.md](BUILD.md) 대로 빌드한 `.deb` 를 `~/SHADE01/qgc-5.1.4/` 에 풀어 쓴다.
런처는 [`qgc`](qgc) 다. 빌드 트리가 없는 PC 는 `~/SHADE01/Applications/QGroundControl.AppImage` 를 쓴다.

> ⚠️ **버전을 임의로 올리지 마라.** 커스텀 PX4 라 QGC 가 표준 릴리스 기준으로 파라미터 경고를 낼 수 있다.

### 3. 실행

```bash
setsid ~/SHADE01/qgc-5.1.4/bin/QGroundControl >/dev/null 2>&1 &
```

그냥 `&` 로 띄우면 셸이 종료될 때 QGC 도 같이 죽는다.

### 4. 바탕화면 아이콘

메뉴 항목은 [BUILD.md 「메뉴·아이콘으로 띄우기」](BUILD.md#메뉴아이콘으로-띄우기) 대로 만든다.

- `Exec` 은 **절대경로**여야 한다. `~` 는 `.desktop` 에서 확장되지 않는다.
- 바탕화면 아이콘이 회색 물음표면 `gio set <파일> metadata::trusted true` 를 안 한 것이다.
- QGC 버전을 바꾸면 **앱 목록과 바탕화면 두 곳의 `Exec`** 를 같이 고친다.

#### 조종기 ELRS 링크 아이콘

백팩 AP 로 전환해서 QGC 를 띄우는 항목. 저장소 사본([`qgc-elrs-backpack.desktop`](qgc-elrs-backpack.desktop))의
`Exec` 계정명만 고쳐서 쓴다:

```bash
sed "s|/home/[^/]*/|$HOME/|g" gcs/qgroundcontrol/qgc-elrs-backpack.desktop \
  > ~/.local/share/applications/qgc-elrs-backpack.desktop
cp ~/.local/share/applications/qgc-elrs-backpack.desktop ~/Desktop/
chmod +x ~/Desktop/qgc-elrs-backpack.desktop
gio set ~/Desktop/qgc-elrs-backpack.desktop metadata::trusted true
update-desktop-database ~/.local/share/applications 2>/dev/null
```

`Terminal=true` 는 의도된 것이다 — AP 전환 진행을 보여주고, 창을 닫을 때 원래 WiFi 로 되돌리는 `trap` 이 돌아야 한다.

---

## 링크 구성

**QGC 는 기체에 직접 붙지 않는다.** USB(브리지)와 ELRS 백팩은 `shadex-link` 가 쥐고, QGC 는 그 서비스가 여는
로컬 포트로 붙는다 — 포트표 정본은 [shadex/DESIGN.md](../../shadex/DESIGN.md).

| QGC 링크 | 값 |
|---|---|
| Type | UDP |
| Listening Port | `14570` (shadex-link 가 하행을 여기로 보낸다) |
| Target Host | `127.0.0.1:14571` (shadex-link 가 상행을 받는 곳) |
| High Latency | 끔 — [아래](#-high_latency-를-켜지-마라) |

- 상행은 shadex-link 가 고른 링크 하나(기본 USB 우선, 없으면 ELRS)로만 나간다.
- 미션 송수신은 한 번에 한 클라이언트만 한다 — SHADEX 앱과 QGC 가 동시에 걸면 먼저 건 쪽만 진행된다.
- 🔴 **백팩(`10.0.0.1`)에 QGC 링크를 직접 만들지 마라.** 백팩 송신 포트는 shadex-link 가 쥐고 있다.

rim3 의 `~/.config/QGroundControl/QGroundControl.ini` 현재 값 (2026-10-18):

```ini
[AutoConnect]
autoConnectPixhawk=true
autoConnectSiKRadio=true
autoConnectUDP=false

[LinkConfigurations]
count=0
```

등록된 링크가 없으므로 shadex-link 로 붙으려면 위 표대로 링크를 추가한다.
🔴 **`autoConnectPixhawk` 는 FC 가 꽂힌 PC 에서 브리지와 시리얼을 다툰다** —
[브리지 문서의 autoConnect 함정](../../shade-bridge/README.md#-qgc-의-autoconnect--fc-가-꽂힌-pc-에서-시리얼을-다툰다).

⚠️ **QGC 를 끄고 `.ini` 를 고친다.** 켜진 채로 고치면 종료할 때 메모리 값으로 덮어쓴다.
고친 뒤 켰다 끄고 값이 남았는지 확인한다.

`autoConnectUDP=true` 는 쓰지 마라 — 등록된 링크와 별개로 익명 UDP 링크를 하나 더 만들어 같은 기체가
두 링크로 보이고 `Comm Lost` → `Switching communication to secondary link` 팝업이 뜬다.

### 백팩 AP — NetworkManager 프로파일

ELRS 백팩은 조종기 WiFi AP(**SSID `SHADE01`**, `10.0.0.1`)다. NM 은 **SSID 로** 맞추므로 프로파일의
`802-11-wireless.ssid` 가 실제 방송 이름과 같아야 자동 재연결된다.

```bash
DEV=$(nmcli -t -f DEVICE,TYPE dev status | grep ':wifi$' | cut -d: -f1 | head -1)
read -rs -p '백팩 AP 비번: ' BP_PSK; echo      # 비번은 리포에 적지 않는다
nmcli con add type wifi con-name "SHADE01" ifname "$DEV" ssid "SHADE01" \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$BP_PSK" \
  connection.autoconnect-priority 100 \
  ipv4.method auto ipv4.never-default yes ipv6.never-default yes ipv4.dns-priority 200
```

확인:

```bash
nmcli -f 802-11-wireless.ssid,connection.autoconnect-priority,ipv4.never-default con show SHADE01
# SHADE01 / 100 / yes
```

**백팩 AP 에는 인터넷이 없다.** `never-default yes` 가 없으면 NM 연결성 검사가 「인터넷 없음」으로 보고
30초~2분 뒤 라디오를 다른 WiFi 로 도로 가져간다. 확인:

```bash
journalctl -u NetworkManager --since "5 minutes ago" | grep -E "SHADE01|new-activation"
```

`nmcli con add` 는 폴킷 권한이 필요해 SSH 로는 `Insufficient privileges` 가 난다 — 그 PC 에서 직접 한다.

⚠️ 노트북 WiFi 는 하나뿐이다. 백팩 AP 에 붙어 있는 동안은 그 라디오로 인터넷·Tailscale 이 안 된다.
백팩 링크는 **WiFi 장치가 있는 PC 에서만** 된다 (`ku-dgs1` 은 유선뿐).

### 실행 — `elrs-backpack`

AP 전환·QGC 실행·원복을 한 번에 한다. 창을 닫으면 원래 WiFi 로 되돌아간다.

```bash
./gcs/qgroundcontrol/elrs-backpack            # 복귀망 = 지금 붙어 있는 WiFi
./gcs/qgroundcontrol/elrs-backpack eduroam    # 복귀망 지정
```

환경변수: `ELRS_DEV`(WiFi 장치), `ELRS_AP`(AP 프로파일 이름), `QGC_BIN`(실행파일).

### 백팩 링크는 느리다

병목은 WiFi 가 아니라 앞단의 ELRS RF 링크다. 제원·실측은
[FC_CHANGELOG 2026-09-09](../../FC_CHANGELOG.md#-2026-09-09--sensor-lost-원인-규명과-해결-mav_0_forward--extrastxt--mav_0_rate).
접속 시 QGC 가 파라미터 1354개(약 45 KB)를 받으므로 백팩으로는 수 분 걸린다.

- `[Mavlink] noInitialDownloadWhenFlying=true` (rim3 적용) — 비행 중 접속하면 파라미터·미션 다운로드를 건너뛴다.
- 파라미터 캐시 `~/.config/QGroundControl/ParamCache/1_1.v2` — `MAV_HASH_CHK_EN=1` 이라 재접속 때 해시만 대조한다.
  파라미터를 바꾸면 다음 접속에서 한 번은 전량 다시 받는다.
- **대량 전송(파라미터 조회·수정, 미션, 펌웨어)은 USB 로 한다.** 백팩은 비행 중 모니터링용이다.

### ❌ `high_latency` 를 켜지 마라

미션·지오펜스·랠리 로드를 건너뛰어 빨라 **보이지만** 부작용이 크다:

| 부작용 | 근거 (QGC 소스) |
|---|---|
| GCS 하트비트 송신 중단 | `MultiVehicleManager.cc:280` |
| 링크 전환 시 `MAV_CMD_CONTROL_HIGH_LATENCY` — **송신 중단 명령** | `VehicleLinkManager.cc:324` |
| 컴포넌트 정보 요청 생략 | `RequestMetaDataTypeStateMachine.cc:248` |

이 링크는 고지연이 아니라 저대역이다. 하트비트가 끊기면 `NAV_DLL_ACT=2` 로 RTL 이다.

---

## USB 직결 — 펌웨어·캘리브레이션

FC USB 는 평소 브리지가 쥐고 있다. QGC 로 직접 붙어야 하는 작업(펌웨어 플래시·ESC 캘리브레이션)은
브리지를 잠시 멈춘다 — 절차는 [브리지 문서](../../shade-bridge/README.md#fc-에-직접-붙는-작업을-할-때-mavftp파라미터-쓰기).
플래시는 [docs/firmware/](../../docs/firmware/BUILD.md) 절차를 따른다.

### 🔴 수동 USB 링크를 등록하지 마라

Comm Links 에 시리얼 링크를 직접 등록해 Connect 하면 **약 1초 만에 끊긴다.** QGC 는 저장된 링크와 무관하게
autoconnect 동적 링크(`PX4 FMU V6C on ttyACM0 (AutoConnect)`)를 따로 만들고, 실제로 유지되는 것은 그쪽이다.
USB 는 autoconnect 로만 붙는다.

- ⚠️ **USB 전원만으로는 서보·ESC 가 안 돈다.** 액추에이터 시험에는 서보 레일 전원과 메인 배터리가 필요하다.

### 무선으로 하면 안 되는 작업

| 작업 | 이유 |
|---|---|
| ESC 캘리브레이션 | QGC 가 무선 링크에서는 허용하지 않는다 |
| 펌웨어 플래싱 | 중간에 끊기면 FC 가 벽돌이 될 수 있다 |
| 파라미터 대량 읽기/쓰기 | 누락·타임아웃 |
| 액추에이터 시험 | 응답 지연이 오판을 부른다 |

---

## QGC 로 하는 설정 작업

| 작업 | QGC 위치 | 참조 |
|---|---|---|
| 액추에이터 출력 배정 | Vehicle Setup → Actuators | [OPERATIONS.md 출력 배치](../../OPERATIONS.md) |
| ESC 캘리브레이션 | Vehicle Setup → Power (⚠️ **프로펠러 제거**, 🔴 **USB 직결에서만**) | [ESC 650](../../components/esc/mfe-esc-650-50a/README.md) |
| 배터리 / 전원 | Vehicle Setup → Power / Parameters | [PM08-CAN](../../components/power/holybro-pm08-can/README.md) |
| CAN | Parameters → `UAVCAN_ENABLE`, `UAVCAN_SUB_BAT`, `BAT1_SOURCE` | [PM08-CAN](../../components/power/holybro-pm08-can/README.md) |
| RC 수신기 | Vehicle Setup → Radio | [RP4TD-M](../../components/receivers/radiomaster-rp4td-m/README.md) — TELEM1 MAVLink (`MAV_0_CONFIG=101`) |

> ⚠️ 파라미터를 바꾸기 전에 Parameters → Tools → **Save to file** 로 백업한다.
> FC 값을 바꿨으면 [`FC_CHANGELOG.md`](../../FC_CHANGELOG.md) 에 기록한다.

### `COM_RC_IN_MODE` — RC 가 안 먹을 때 먼저 본다

`1` 은 「Joystick only」 라 RC 입력을 통째로 무시한다. 현재 값은 `3`.
QGC·스크립트가 `1065353216` 처럼 보여주면 float `1.0` 의 비트 패턴을 정수로 읽은 것이다.

## 관련 문서

| 문서 | 관계 |
|---|---|
| [shade-bridge](../../shade-bridge/README.md) | FC USB 브리지·autoConnect 함정 |
| [shadex/DESIGN.md](../../shadex/DESIGN.md) | 하트비트·포트표·백팩 |
| [Pixhawk 6C Mini](../../components/fc/holybro-pixhawk-6c-mini/README.md) | FC 포트·파라미터 |
| [PM08-CAN](../../components/power/holybro-pm08-can/README.md) | 배터리 텔레메트리 |
| [RadioMaster RP4TD-M](../../components/receivers/radiomaster-rp4td-m/README.md) | TELEM1 의 수신기 (MAVLink over ELRS) |
