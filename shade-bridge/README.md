# PC 직결 브리지

FC 를 **rim3 에 USB 로 직결**하고, 그 시리얼을 localhost UDP 로 중계한다.
기체와 양방향인 PC 는 rim3 하나다 (USB + ELRS 백팩 + 기체 Pi5 LTE).

```
FC ─USB─ mav_bridge (127.0.0.1:14550) ─► 트래커 127.0.0.1:14551 (읽기 전용, USB 경로)
                       ▲
                       └─ shadex-link 가 피어로 붙는다 (SHADEX 앱·QGC 의 상행)
```

🔴 **웹 중계는 rim3 가 아니라 기체 Pi5 가 한다** (2026-11-06) — Pi5 가 FC 를 UART(예비 USB)로 잡아 **같은
`mav_bridge.py`** 를 돌린다 ([`pi/shade-bridge.service`](../pi/shade-bridge.service)). Pi5 는 로컬 트래커로 보내고
(`127.0.0.1:14551`), Tailscale 주소(`100.113.82.108:14550`)에 열어 rim3 링크 서비스(LTE 경로)에만 상행을 허용한다.
rim3 의 이 브리지는 USB 경로(지상 작업)이고 localhost 에만 열려 있다.

## 쓰는 법

평소에는 systemd 서비스로 돈다 ([아래](#자동-시작--systemd-user-서비스)). 손으로 띄우려면:

```bash
./shade-bridge/pc_bridge.sh
```

이 기체 FC(Pixhawk 6C)의 by-id 링크만 잡는다 (`/dev/serial/by-id/usb-Auterion*v6C*-if00`).
**열 때마다 이 패턴으로 다시 찾는다** — FC 는 켜질 때 부트로더 이름(`usb-Auterion_PX4_BL_FMU_v6C.x`)으로
먼저 잡혔다가 `PX4_FMU_v6C.x` 로 바뀐다. 부트로더 이름은 건너뛴다. `ttyACM*` 는 훑지 않는다.
장치는 보이는데 FC 데이터가 30초 넘게 없으면 브리지가 스스로 종료하고 systemd 가 3초 뒤 다시 띄운다.

🔴 열고 나서 첫 FC 하트비트가 PX4 · VTOL(autopilot=12 type=22) 이 아니면 중계하지 않고 포트를 닫는다
(30초마다 다시 본다). 확인 전에는 GCS 명령도 FC 로 안 보낸다.

## 중계 대상

`pc_bridge.sh` 의 `TARGETS` 배열이다. **`127.0.0.1:14551`(rim3 트래커) 하나뿐이다.**

🔴 **다른 PC 를 넣지 마라** (2026-10-12). LTE 동글 뒤에서 Tailscale 이 Tokyo 중계를 타 상행 ~186 KB/s
(시간당 ~670 MB)를 먹었다. 보는 창은 웹이고, 제어는 SHADEX 앱이 한다.

`14551` 은 읽기 전용 자리다 — `mav_bridge.py` 의 `READONLY_PORTS` 가 그 포트에서 온 UDP 를 FC 로 안 보낸다.

## 🔴 FC 를 바꿨으면 기록해라

이 브리지는 상행이 열려 있어 **`PARAM_SET` 한 줄로 실기 설정이 바뀐다.** 바꿨으면
[`FC_CHANGELOG.md`](../FC_CHANGELOG.md) 에 일시(KST)·작업 PC·경로·값·이유를 적고 커밋·푸시한다.
**작업 전에도 읽어라.**

## 노출 범위

브리지는 받은 UDP 를 **해석하지 않고 그대로 FC 에 쓴다.** 이 포트에 닿는 누구나 ARM·모드변경·미션업로드를
할 수 있다. PX4 쪽에 서명도 인증도 없다. 그래서:

- **`127.0.0.1` 에만 바인딩한다** (2026-10-16). `~/.config/systemd/user/shade-bridge.service.d/bind.conf` 의
  `Environment=MAV_BIND=127.0.0.1`.
- 허용 송신자 밖에서 온 UDP 는 버린다 (고정 대상·`127.0.0.1` 은 자동 포함).
- `MAV_BIND` 를 안 주면 Tailscale 주소를 찾아 거기에 연다. 못 찾으면 `0.0.0.0` 으로 가지 않고 기다린다 —
  와일드카드는 백팩 AP 주소(`10.0.0.x`)까지 먹는다.

| 환경변수 | 뜻 |
|---|---|
| `MAV_BIND` | 바인딩 주소. rim3 은 `127.0.0.1`, Pi5 는 Tailscale `100.113.82.108` (`MAV_ALLOW` 로 rim3 만 상행) |
| `MAV_ALLOW` | 허용 송신자 추가 (쉼표 구분) |
| `MAV_ALLOW_ANY=1` | 송신자 검사를 끈다. **쓰지 마라** |
| `MAV_SERIAL` | 시리얼 경로. 주면 by-id 링크로 준다 (`ttyACMn` 은 다시 꽂으면 다른 장치가 받을 수 있다) |
| `MAV_SERIALS` | 우선순위 목록 `경로@보레이트,…` (`usb` = by-id). 앞이 메인 — 5초 데이터가 없으면 다음 후보, 예비로 돌 땐 30초마다 메인 하트비트를 보고 되돌아간다. 기체 탑재 Pi5 는 `/dev/ttyAMA0@921600,usb` ([pi/](../pi/README.md)) |
| `MAV_STAMP_MAX_MS` | LTE 상행 허용 지연 (기본 1000). 아래 「늦은 상행 버림」 |

확인 — 시작 로그의 바인딩 주소로 본다:

```bash
journalctl --user -u shade-bridge | grep "udp=" | tail -1
#   udp=127.0.0.1:14550 (MAV_BIND 지정)   정상
ss -ulnp | grep 14550                      # 127.0.0.1:14550 이어야 한다
```

## 늦은 상행 버림 (2026-11-18)

rim3 링크 서비스(`shadex-link`)는 LTE 로 보내는 datagram 앞에 `SXT1` + 보낸 시각(float64 초)을 붙인다.
Pi5 브리지(`StaleGate`)는 그것을 떼고, 평소 지연보다 `MAV_STAMP_MAX_MS` 넘게 늦은 것은 **FC 에 안 쓴다** —
하트비트도. Tailscale 이 도쿄 중계(DERP, TCP)를 타면 LTE 가 멈춘 동안 패킷이 쌓였다가 한꺼번에 오기 때문이다
(11/17 비행 1728초 전부 relay:tok). 평소 지연은 받은 패킷의 최근 30초 최솟값이라 두 PC 시계가 어긋나도 된다.
늦은 것만 10초 넘게 이어지면 시계가 뛴 것으로 보고 기준을 새로 잡는다. 표시 없는 datagram(점검 도구 등)은 예전대로 통과.
journal: `늦은 상행 버림`. 같은 브리지가 UART 손실 카운터(overrun·frame)가 는 초마다 `UART 손실` 한 줄을 남긴다.

🔴 **Pi5 브리지를 먼저 올리고 rim3 링크 서비스를 올린다** — 옛 브리지는 앞머리를 FC 에 그대로 쓴다.

## 🔴 QGC 의 autoConnect — FC 가 꽂힌 PC 에서 시리얼을 다툰다

QGC 는 `autoConnectPixhawk=true` 면 USB 에 붙은 Pixhawk 를 **직접 시리얼로 잡으려 한다.** FC USB 는 하나뿐이라
브리지와 나눠 쓸 수 없다. QGC 가 잡으면 브리지·트래커·SHADEX 앱 링크가 전부 끊긴다.

브리지는 `exclusive=True` 로 시리얼을 열어 먼저 잡은 동안은 뺏기지 않는다. 그래도 **브리지가 재시작되는
짧은 틈**(FC 재부팅·30초 먹통 종료)에 QGC 가 선점할 수 있다.

rim3 의 `~/.config/QGroundControl/QGroundControl.ini` 현재 값 (2026-10-18):

```ini
[AutoConnect]
autoConnectPixhawk=true
autoConnectSiKRadio=true
autoConnectUDP=false
```

- 브리지를 돌리는 동안 QGC 를 켜려면 `autoConnectPixhawk=false` 로 두고 shadex-link 포트로 붙는다.
- `true` 는 브리지를 멈추고 QGC 로 USB 직결할 때(펌웨어·ESC 캘리브레이션)의 값이다.
- ⚠️ QGC 는 **종료할 때 설정을 덮어쓴다.** QGC 를 끄고 고치고, 켰다 끈 뒤 값이 남았는지 확인한다.

## 자동 시작 — systemd user 서비스

유닛 파일은 [`shade-bridge.service`](shade-bridge.service).

```bash
mkdir -p ~/.config/systemd/user
cp shade-bridge/shade-bridge.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now shade-bridge      # FC 가 꽂힌 PC(rim3)에서만
```

확인:

```bash
systemctl --user is-active shade-bridge
journalctl --user -u shade-bridge -n 20 --no-pager
fuser -v /dev/serial/by-id/usb-Auterion*v6C*-if00   # 브리지(python3) 가 잡고 있어야 한다
```

### ⚠️ 손으로 띄우면 서비스가 조용히 죽는다

서비스와 손으로 띄운 브리지가 같은 UDP 포트를 다투면 서비스는 `Address already in use` 로 재시작을
반복하다 systemd 재시작 한도에 걸려 멈춘다 (2026-09-02, 634회). **둘을 같이 띄우지 마라.**
코드를 고치며 손으로 띄울 때는 먼저 `systemctl --user stop shade-bridge`, 끝나면 `start`.

### FC 에 직접 붙는 작업을 할 때 (MAVFTP·파라미터 쓰기)

브리지가 시리얼을 독점하므로 **잠시 멈췄다가 반드시 되살린다.** 상태 파악 → stop → 작업 → start 순서와 함정은
[FC_CHANGELOG 「포트를 쓰는 작업」](../FC_CHANGELOG.md#-포트를-쓰는-작업은-상태-파악--잠시-끄고--우리-것--되살리기) 에 있다.
🔴 `kill` 이 아니라 `systemctl --user stop` 이다 — `Restart=always` 라 되살아난다.

## 함정

- **dialout 그룹** — 시리얼 접근 권한이 없으면 스크립트가 알려준다: `sudo usermod -aG dialout $USER` 후 재로그인.
- **14550 이 비어 있어야 한다** — 다른 프로세스가 `127.0.0.1:14550` 을 쥐고 있으면 브리지가 바인딩에 실패한다.
- SSH 접속은 [gcs/ACCESS.md](../gcs/ACCESS.md).

## 왜 pymavlink 를 안 쓰나

[`mav_bridge.py`](mav_bridge.py) 는 프레임을 해석하지 않고 바이트만 옮긴다. 의존성은 `pyserial` 뿐이다
(FC 확인용 하트비트 판별만 직접 한다).
