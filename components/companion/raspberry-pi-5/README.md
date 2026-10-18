# Raspberry Pi 5 (raspb1) — 컴패니언 컴퓨터 / MAVLink 브리지

> 🔴 **raspb1 은 2026-09-10 쇼트로 사망 — 아래는 기록이다.**
> 지금 기체와 양방향인 것은 `rim3` 하나다 (USB + ELRS 백팩) — [CLAUDE.md 「지금 걸려 있는 제한」](../../../CLAUDE.md#지금-걸려-있는-제한).
> 기체 탑재 컴패니언이 다시 필요하면 새 보드에 아래 구성(USB 직결 브리지, 유닛 파일)을 재현한다.

- 모델: Raspberry Pi 5 Model B Rev 1.0, Ubuntu 24.04.4 LTS (aarch64)
- 호스트명: `raspb1` / Tailscale `raspb1-dgs3`
- FC 연결: USB-C ↔ `/dev/ttyACM0` (2026-08-31 ~ 09-03)
- 이전 기기 `raspb2` 는 2026-08-30 고장으로 제거됐다.

## 🔵 FC ↔ raspb1 USB 직결 (2026-08-31 ~ 09-03)

FC USB-C ↔ Pi USB-A. `lsusb`: `ID 3185:0038 Auterion PX4 FMU v6C.x`. 실측 수신 약 21~24 kB/s.

- USB 는 노트북 직결과 동시에 못 쓴다.
- USB 커넥터는 진동에 약하다 — 비행 전 고정.
- FC 를 USB 로만 급전하면 서보·ESC 계통이 죽은 채 부팅된다 — 진단용으로만.

## MAVLink 브리지 (`mav_bridge.py`)

자체 제작 스크립트 (`pyserial` + `socket`). 정본은 이 repo — [mav_bridge.py](mav_bridge.py), [mavlink-bridge.service](mavlink-bridge.service).

| 항목 | 값 |
|---|---|
| 시리얼 | `/dev/ttyACM0` (유닛 `Environment=MAV_SERIAL`) |
| UDP 리슨 | `0.0.0.0:14550` (`MAV_UDP_PORT`) |
| 송신 대상 | ExecStart 인자의 고정 대상 + 최근 30초 안에 말을 건 GCS |
| 재시작 | `Restart=always`, `RestartSec=3` |

- UDP 로 들어온 패킷은 필터 없이 FC 로 간다 — 여러 GCS 가 쓰면 마지막 명령이 이긴다.

## 부수 도구 — `px4_param.py`

[px4_param.py](px4_param.py) — pymavlink 없이 MAVLink v2 로 파라미터를 읽고 쓴다 (`PARAM_SET` / `PARAM_REQUEST_READ`).

```bash
./px4_param.py get SENS_DPRES_OFF
./px4_param.py set COM_ARM_WO_GPS 0 --type int32
```

정수 파라미터는 `--type int32`. 브리지와 같은 시리얼을 열므로 동시 실행 불가.

[pxsh.py](pxsh.py) — MAVLink SERIAL_CONTROL(msgid 126)로 NSH 셸을 연다. ⚠️ MAVLink v2 헤더는 **10바이트**(msgid 3바이트) — 2바이트로 넣으면 FC 가 조용히 버린다.

## 🔴 TELEM2 포트 사망 → USB 링크로 전환 (2026-08-31)

FC TELEM2(UART5) 포트가 죽었다 — 빈 포트에서 자기 송신이 그대로 되돌아오고(rx ≈ tx), 5V 도 안 나온다.
2026-10-12·10-14 재시험에서도 같다 — 사망 확정, `MAV_1_CONFIG=0`. GPS2(UART8)는 정상 포트다 (2026-10-14).
근거는 [FC_CHANGELOG.md](../../../FC_CHANGELOG.md) 2026-10-12·10-14 절.

옛 TELEM2 ↔ Pi GPIO 결선(기록): FC 2번(TX) → Pi 물리 10번(RX), FC 3번(RX) → 물리 8번(TX), 6번 GND ↔ 물리 6번. 1번 5V 는 연결하지 않는다.
