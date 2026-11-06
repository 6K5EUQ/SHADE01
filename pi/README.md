# Pi5 — 기체 탑재 컴패니언 (`shade01`)

기체 안에 늘 넣어 두는 Raspberry Pi 5. FC 와 직결해 SHADE01 데이터를 처리·중계하는 서브(고대역폭) 링크다.
메인 링크(조종·하트비트)는 ELRS 그대로다.

| 항목 | 값 |
|---|---|
| 접속 | `ssh shade01@100.113.82.108` (Tailscale 노드 `shade01`) — sudo 는 비밀번호 없이 된다 |
| OS | Ubuntu 26.04, 커널 `7.0.0-1020-raspi` |
| 인터넷 | **LTE 동글** LDW931-K (KT) → USB `enx344b50000000`, DHCP `192.168.0.100`, 설정 없이 뜬다 |
| 동글 관리 | `http://192.168.0.1` (Pi 에서), 기본 계정 `admin`. **동글 Wi-Fi 는 꺼 뒀다** — 2.4 GHz 라 ELRS(2.4 GHz) 옆 |
| 동글 드라이버 | 수신 16 KB 백포트 — [`rndis-agg/`](rndis-agg/README.md). 없으면 하향 ~90 KB/s |
| FC 연결 | 메인 GPS2 UART(`/dev/ttyAMA0`, GPIO14/15) · 서브 USB(`/dev/ttyACM0`) — 구축 중 |
| Python | `~/shade-venv` (pymavlink·pyserial) |
| 저장소 | `~/SHADE01` — rim3 에서 `git push ssh://shade01@100.113.82.108/home/shade01/SHADE01 main` |

- Tailscale 은 LTE 라 도쿄 중계(DERP)를 탄다 — 지연 약 120 ms. 속도 제한의 원인은 아니다.
- 와이파이(`wlan0`)는 netplan 에 `eduroam`·`iptimE` 만 있다. 그 둘이 없는 곳에서는 꺼진 채 검색만 한다.
  `iw` 가 없다 — 검색은 `sudo wpa_cli -i wlan0 scan` → `scan_results`.
- `~/SHADE_APP`·`shade-cam` 서비스(카메라)는 따로 있다.
