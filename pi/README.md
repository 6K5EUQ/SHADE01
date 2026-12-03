# Pi5 — 기체 탑재 컴패니언 (`shade01`)

기체 안에 늘 넣어 두는 Raspberry Pi 5 — **기내 탑재 메인 PC**. FC 와 직결(GPS2 UART, 실내 작업 땐 USB)해
LTE 링크·카메라 녹화·로그 미리 받기·웹 중계를 하고, ku·gram·sw 앱의 백엔드다. 조종은 ELRS, 하트비트는 rim3 앱이 낸다.

| 항목 | 값 |
|---|---|
| 접속 | `ssh shade01@100.113.82.108` (Tailscale 노드 `shade01`) — sudo 는 비밀번호 없이 된다 |
| OS | Ubuntu 26.04, 커널 `7.0.0-1020-raspi` |
| 인터넷 | **LTE 동글** LDW931-K (KT) → USB `enx344b50000000`, DHCP `192.168.0.100`, 설정 없이 뜬다 |
| LTE 우선 | [`lte-failover`](lte-failover.sh) 서비스 — LTE ping 3번 연속 되면 와이파이 끔, LTE 가 1분 넘게 끊기면 와이파이 켬 — 시동 중이거나 시동 상태를 모르면 손대지 않고, wlan0 이 Osmo Nano 에 붙어 있으면 내리지 않음 (2026-11-28). 경로도 LTE 먼저([`20-lte.network`](20-lte.network), metric 100 < 와이파이 600). 부팅 때는 동글이 ~20초 늦게 떠 그동안 와이파이로 붙는다 |
| 동글 관리 | `http://192.168.0.1` (Pi 에서), 기본 계정 `admin`. 🔴 **동글 Wi-Fi 는 비행 전에 끈다** — 2.4 GHz 라 ELRS(2.4 GHz) 옆. 앱 점검 탭이 동글·Pi5 와이파이를 보고 켜져 있거나 동글 USB 가 없으면 NO GO, 「끄기」 버튼으로 끈다 (동글이 Pi5 에 USB 로 붙어 LTE 가 될 때만 — 아니면 Pi5 가 그 와이파이로 붙어 있어 끊긴다). 다시 켜는 것은 동글 관리 화면에서 |
| 동글 드라이버 | 수신 16 KB 백포트 — [`rndis-agg/`](rndis-agg/README.md). 없으면 하향 ~90 KB/s |
| FC 연결 | 메인 **GPS2 UART** — Pi 8(TX)→GPS2 3, Pi 10(RX)←GPS2 2, Pi 6 GND→GPS2 6. `/dev/ttyAMA0` **921600**. 서브 USB(`/dev/ttyACM0`) |
| FC 브리지 | `shade-bridge` (system 서비스, [`shade-bridge.service`](shade-bridge.service)) — UART 메인, 5초 끊기면 USB, 30초마다 메인 복귀 확인. UDP `100.113.82.108:14550`(Tailscale — 상행은 rim3 `100.117.47.105` 만 허용) → `127.0.0.1:14551`(Pi5 로컬 트래커, 읽기 전용) |
| 상태 기록 | [`ups-log`](ups-log.py) (system 서비스) — 1초마다 UPS 전압·잔량·외부 전원(GPIO6)·CPU 온도/사용률·RAM → `/var/log/shade-ups/YYYY-MM-DD.csv`, 지난 날은 gz, 7일 뒤 삭제. 잔량 `pct` 는 칩 값 (충전 중엔 전압이 4.20 V 에 붙어 전압으론 못 본다), state 는 `bat`·`chg`·`hold`. **충전 제어**(X1202 GPIO16): 칩 잔량 90% 이상이면 충전 끔(`hold`), 80% 아래면 다시 켬 (2026-11-30). EEPROM `PSU_MAX_CURRENT=5000` (2026-11-30) |
| 네트워크 기록 | [`net-log`](net-log.py) (user 서비스) — 1초마다 LTE RSRP·RSSI·신호 막대·셀 ID·접속 상태(동글, 5초마다), rim3·랩서버 ping ms(`x` = 손실), Tailscale 경로(direct/relay), LTE 송수신 B/s, 시동 → `~/shade-net/YYYY-MM-DD.csv`, 30일 보관. 비행 중 LTE 끊김 원인을 가르려고 (2026-11-11). 이 동글은 RSRQ·SINR 을 안 준다 |
| 카메라 | [`shadex-cam`](cam/shadex_cam.py) (user 서비스) — IMX219. **시동 중 1080p 30fps H.264 녹화** (2026-11-10 720p 에서 올림, ultrafast crf26) → `~/shade-cam/rec/YYYYMMDD_HHMMSS.mp4` (조각 mp4, 약 1.3코어). 앱 캠 버튼을 누른 동안만 1280×720 15fps MJPEG (망이 밀리면 자동으로 낮춤 — 🔴 텔레메트리 우선 (2026-11-18): net-log 의 rim3 왕복이 0.4초를 넘으면 바로 내리고 1초를 넘거나 손실이면 송출을 쉼(5초에 한 장), 30초 좋고 0.25초 미만일 때만 한 단계 올림, 시동 중엔 640×360 10fps 상한) 를 Pi5 백엔드 `/api/cam/live` 로 낸다 — 시동 꺼진 채로 보면 송출만. 링크가 끊겨 시동 상태를 모르면 10분 더 녹화. **30일 뒤 자동 삭제.** 실시간은 한 번에 한 PC(먼저 켠 쪽)만, 앱이 사라지면 5초 안에 끊는다. 예전 폰용 `shade-cam`(`~/SHADE_APP/cam`)은 카메라를 같이 못 잡아 껐다 (2026-11-08) |
| Python | `~/shade-venv` (pymavlink·pyserial) |
| 저장소 | `~/SHADE01` — rim3 에서 `git push ssh://shade01@100.113.82.108/home/shade01/SHADE01 main` |

- Tailscale 은 LTE 라 도쿄 중계(DERP)를 탄다 — 지연 120~180 ms (와이파이는 직접 연결 ~8 ms). 속도 제한의 원인은 아니다.
- 와이파이(`wlan0`)는 netplan 에 `eduroam`·`iptimE` 만 있다. 그 둘이 없는 곳에서는 꺼진 채 검색만 한다.
  `iw` 가 없다 — 검색은 `sudo wpa_cli -i wlan0 scan` → `scan_results`.
- `~/SHADE_APP` 는 폰 앱용이다. 그 `shade-cam` 서비스는 꺼 뒀다 (카메라는 `shadex-cam` 이 쓴다).
- 비행 중 갑자기 받는 일이 없게 껐다 (2026-11-07): Tailscale 자동 업데이트(`tailscale set --auto-update=false`, 확인만 한다),
  `fwupd-refresh.timer`. apt 자동 업데이트·snap 은 원래 없다. Tailscale 업데이트는 지상에서 `sudo tailscale update`.
- `ModemManager` 는 끄고 mask 했다 (2026-11-06) — FC USB 시리얼(`ttyACM0`)에 AT 명령을 보내 볼 수 있다. 동글은 RNDIS 라 필요 없다.
- 🔴 **`ttyAMA0` 에 시리얼 콘솔을 걸지 마라.** 켜져 있으면 FC 의 921600 데이터를 break·SysRq 로 읽어 Pi 가 멈춘다
  (2026-11-06 실제로 멈췄다). 꺼 둔 곳: `/boot/firmware/current/cmdline.txt`·`old/cmdline.txt` 에서 `console=serial0,115200`
  제거, `serial-getty@ttyAMA0` mask, `/etc/sysctl.d/90-no-sysrq.conf`(`kernel.sysrq=0`). 커널을 올린 뒤 cmdline 에 콘솔이 돌아왔는지 본다.
