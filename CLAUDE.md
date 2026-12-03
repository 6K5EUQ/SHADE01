# SHADE01 — 작업 전 지침

Striver Mini VTOL(4+1) 기체 한 대의 운용 저장소.

## 🔴 FC 를 만지기 전에 [`FC_CHANGELOG.md`](FC_CHANGELOG.md) 를 읽어라

기체 FC 의 값이 바뀌는 작업 — **파라미터 쓰기, 캘리브레이션, 펌웨어 플래시,
미션·지오펜스 업로드, 액추에이터 재배치** — 은 전부 거기에 기록한다.
**읽는 것도 쓰는 것도 의무다.** 마지막 변경을 모른 채 만지면 스냅샷과 실기가
어긋난 것을 모르고 낡은 값을 정본으로 착각한다.

작업 후 기록 → **커밋·푸시까지** 해야 끝난다. 로컬에만 두면 다른 PC 가 못 읽는다.

FC 를 꽂은 PC 의 브리지는 상행이 열려 있다. `PARAM_SET` 한 줄로
ARM·모드변경·미션업로드가 실기에 들어간다 — 그래서 기록이 유일한 추적 수단이다.

## 지금 걸려 있는 제한

🔴 **기체 탑재 컴퓨터는 Pi5(`shade01`), 비행 지상국은 rim3 다** (2026-11-06). 기체 ↔ 링크는 셋이다 —
**ELRS**(조종기·백팩 ↔ rim3, 메인), **LTE**(FC ─GPS2 UART/USB─ Pi5 ═LTE·Tailscale═ rim3), **USB**(rim3 직결, 지상 작업).
rim3 링크 서비스·트래커는 셋을 다 받고 **USB → LTE → ELRS** 순으로 하나만 쓴다 — 비행 중엔 촘촘한 LTE, 끊기면 ELRS.
미션·명령도 같은 순서의 링크로, 하트비트·RTL 은 살아 있는 링크 전부로 나간다. Pi5 브리지는 rim3 만 받는다.
**웹은 읽기 전용, 제어는 SHADEX 앱만** — rim3·ku·gram·sw (앱으로 붙는 PC 는 제어도 한다, 2026-11-08). ku·gram·sw 앱(remote)은 **Pi5 백엔드**를 거친다.
웹 중계(`shade-livepush`)는 Pi5 가 하고, rim3 앱의 「공유」 버튼이 그것을 켜고 끈다 — 기본 꺼짐, rim3 의 옛 중계는 껐다. [`pi/`](pi/README.md).
🔴 **FC 미션 읽기·업로드·FC 값 쓰기는 rim3 앱만** (2026-11-08) — ku·gram 앱은 Pi5 백엔드에서 403 이다. 웹은 보기만 (캠·미션 없음).
브리지·트래커·링크 서비스는 localhost(Pi5 브리지는 Tailscale 주소)에만 열려 있고, 앱 백엔드·링크 서비스는 CSRF 를 거부한다.

🔴 **SHADEX 앱은 이 저장소의 [`shadex/`](shadex/README.md) 다.** 웹과 앱은 같은 콕핏
[`web/public/cockpit.*`](web/public/cockpit.js) 을 쓰고, `?app=1` 일 때만 점검·미션 편집·공유·하트비트·로그 업로드가
켜진다 — 화면을 고치면 웹과 앱이 함께 바뀐다. 앱이 FC 에서 읽거나 올린 미션은 `~/.cache/shadex/fc_mission.json`
→ 트래커 → 웹 미션 탭으로 간다. DRONE01 에는 반영하지 않는다 (요청할 때만).

🔴 **지상국 하트비트는 rim3 의 SHADEX 앱만 보낸다.** 앱(또는 QGC)이 꺼져 있으면 **시동이 안 걸리고**
(`NAV_DLL_ACT=2`), 비행 중 앱을 끄면 **약 10초 뒤 RTL** 이다 — 의도된 동작이다. 백팩 깨우기는 `shadex-link`
서비스가 한다 — [`shadex/DESIGN.md`](shadex/DESIGN.md). 트래커는 **USB → LTE → ELRS** 순으로 우선이다.

🔴 **rim3 브리지는 rim3 트래커로만 보낸다** (2026-10-12). 다른 PC 의 QGC·트래커를
[`pc_bridge.sh`](shade-bridge/pc_bridge.sh) 의 `TARGETS` 에 **다시 넣지 마라** — LTE 상행 ~186 KB/s 를 먹었다.
「다른 PC 에서 링크 없음」은 고장이 아니라 이 결정이다 — [근거](shade-bridge/README.md#relay-targets).

🛩 **고정익 비행이 열려 있다** (2026-11-16). SD 스위치(CH8, `RC_MAP_TRANS_SW=8`) 수동 천이와 미션 `84`/`85` 천이 둘 다.
퀵슈트(15 m · 피치 35° · 롤 45° · 고도손실 15 m → 쿼드 복귀 후 RTL, 2026-11-18)가 안전망이다. 속도 기준 실속 10 / 최소 15(첫 편 여유, 원래 13) / 순항 20 / 최대 25 (제조사 ArduPlane 4.6.3 값에 맞춤),
천이 17 m/s (2026-11-18, 최소속도 + 2 — 피토 잡음 여유) — [근거](FC_CHANGELOG.md#2026-11-16-1203--고정익-비행-준비-속도퀵슈트rtl천이-스위치).

🔴 **USB 를 뺐으면 배터리로 재부팅한 뒤 미션을 건다.** 부팅 후 USB 분리가 미션 실패(`dataman timeout`)의
원인이다 — [OPERATIONS.md](OPERATIONS.md#미션-실패--usb-분리).

🔴 **에어스피드 영점은 센서 온도로 움직인다** (1 °C 당 약 −2.5 Pa) — 9~10월엔 `−3.06`, 11월엔 `22.41` 이 맞다. 고정값 하나로
「판정 끝」이라 적지 마라. **고정익 비행 당일 피토관 끝을 덮고 SHADEX 피토 보정**을 한다. 남은 것은 배율(`ASPD_SCALE_1=1.0`).

## 문서 지도

| 파일 | 내용 |
|---|---|
| [`README.md`](README.md) | 소개 — 무엇을 하는 저장소인가 (화면 위주) |
| [`OPERATIONS.md`](OPERATIONS.md) | **운용 상세** — 기체 식별·링크 구성·현재 상태·다음 비행 전 |
| [`FC_CHANGELOG.md`](FC_CHANGELOG.md) | **FC 변경 이력 — 작업 전 필독** |
| [`FLIGHT-SYNC.md`](FLIGHT-SYNC.md) | **비행 직후 한 줄** — `./shade01 sync` 로 FC → 웹 |
| [`PARSING.md`](PARSING.md) | 🔴 **로그 파싱 정본 — 읽기 작업 전 필독** |
| [`shadex/`](shadex/README.md) | **SHADEX 지상국 앱** — 실행·CLI·구조. 설계는 [`DESIGN.md`](shadex/DESIGN.md) |
| [`docs/firmware/`](docs/firmware/BUILD.md) | **펌웨어 빌드·플래시** — `.px4` 는 git 에 없다, 절차가 정본 |
| [`skills/shade01-test/`](skills/shade01-test/SKILL.md) | **비행 전 점검** — `./shade01 test` (읽기 전용, 3~6초) |
| [`tools/preflight/`](tools/preflight/README.md) | 점검의 **정본**(임계값·판정). 콕핏 점검 탭은 SHADEX 앱에만 있다 |
| [`tools/simcheck/`](tools/simcheck/README.md) | **미션 사전 검토**(`mission.mjs`)·연습 탭 시뮬을 실비행 로그로 맞춰 보는 도구 |
| [`missions/`](missions/README.md) | **미션 `.plan` 정본** — 번호로 관리. 올리는 법·금지 명령 |
| [`config/SETTINGS.md`](config/SETTINGS.md) | 9/2 스냅샷의 출력 배치·RC 매핑 구조 — 값 인용 금지 |
| [`gcs/ACCESS.md`](gcs/ACCESS.md) | PC 별 Tailscale 주소·계정·제약 |
| [`pi/`](pi/README.md) | **기체 탑재 Pi5** — 접속·LTE 동글·동글 드라이버 수정(`rndis-agg/`) |
| [`print3d/`](print3d/README.md) | **3D 프린터 출력 모형** — `web/model/striver.py` 형상을 출력용으로 가공 (준비 단계) |
| [`flights/`](flights/) | 비행별 분석 — `.ulg` 가 사라져도 남는 정본 |

## 🔴 값을 뽑을 때 — 실내 조회값과 실비행값을 섞지 마라

**이 기체는 대부분 실내에 있다** — 배터리를 뺀 채 `rim3` USB 로 조회하는 일이 잦다.
"지금 FC 가 내는 값" 은 대개 **실내·무배터리·GPS 불량** 조건의 값이다.
**문서·판정에 쓸 수치는 실비행 로그에서 뽑아라.**

| 값 | 실내 조회 | 실비행 로그 | 왜 |
|---|---|---|---|
| 기압계 오차 | **−38 m** | **−10.4 m** | 실내는 GPS 수직오차가 7.8m 폭으로 널뛴다 |
| 대기속도 | **+2.2 m/s** | 정지 시 ≈0 | 에어컨 바람을 피토관이 읽는다 |
| 배터리 | `volt=None`, `pct` 잔재값 | 실제 전압·잔량 | 배터리를 빼 놨다 |
| GPS `fix`/`sats` | 0 / 0기 | 3 / 28~32기 | 실내라 안 잡힌다 |
| 전류 | 0 A | 45~90 A | 모터가 안 돈다 |

**절차:**

1. 웹 카탈로그에서 그날 로그를 찾는다 — `curl -s -A 'Mozilla/5.0' 'https://shade01.shade-signals.com/api/logs?all=1'`
2. **랩서버에서 받는다** — `scp 'ku@100.86.239.31:~/shade01-data/logs/*<날짜>*.ulg' logs/`
   ([FC 를 만지지 마라](tools/qgclog/FETCHING.md#-먼저-웹에-이미-올라간-로그면-랩서버에서-받아라-2026-09-11))
3. **공중 구간만 쓴다** — `vehicle_land_detected.landed == 0`. 지상 구간이 섞이면
   중앙값이 통째로 흔들린다
4. **여러 편을 본다** — 편차를 같이 적는다. 한 편만 보면 그날 조건이 값처럼 보인다

⚠️ **편차를 반드시 적는다** — 범위와 조건(공중/지상, 편수, 날짜)을 함께. 기압계는 편차 1.6m 라
"−10.4m" 하나만 적으면 다음에 −12m 를 보고 틀렸다고 판단하게 된다.

## 알아 둘 것

- 🔴 **FC 에 붙는 도구는 [`tools/fc/fcport.py`](tools/fc/fcport.py) 로 연다.** USB id(Pixhawk 6C)로 고르고
  첫 하트비트가 PX4(12)·VTOL(22) 가 아니면 멈춘다 — `/dev/ttyACM0` 을 그대로 열지 마라.
  펌웨어를 새로 올려 `MAV_TYPE` 이 초기화되면 전부 거부되므로 QGC 직결로 먼저 복원한다.
- 🔴 **로그를 읽는 작업 전에 [`PARSING.md`](PARSING.md) 를 읽어라.** 분석·목록·웹 표시·"파싱이 깨졌다"
  보고가 전부 해당한다. "깨졌다" 의 대부분은 파일이 아니라 도구·직렬화·전송 문제였다.
  `pyulog` 직접 호출 금지 · `logs/` 평면 · `.ulg` git 제외도 거기가 정본이다.
- **`rim3` 는 SSH origin 으로 push 한다** — [절차](gcs/ACCESS.md#rim3-push-해결--ssh-키로-2026-09-06).
  **`rim` 은 수동 갱신 전용이다** — 원격 조작 없이 그 PC 에서 `git pull` 로만 맞춘다.

## 진단 교훈 — 원인을 말하기 전에

- **간헐적으로 틀린 값은 캐시 만료부터 본다.** 갱신 시각 없는 값은 링크가 끊겨도 마지막 숫자를 계속 보여
  배율 오류처럼 보인다 (9/11 조종기 `Eph` 39.0 vs 3.97 — 파서는 정확했고, GPS 수렴 중 39 m 프레임이 박제됐다.
  `0x4E`/`0x4F` 한 비트가 3.9 m/39 m). 계측 화면은 수신 시각을 같이 두고 TTL(실측 도달률의 약 10배, GPS 5초)을
  넘으면 `--` 로 떨군다. 10·100배 어긋나 보여도 스케일 버그로 단정하지 마라.
- **중간 뷰어의 빈 화면은 장치가 비었다는 뜻이 아니다.** 트래커 `mission: []` 였지만 `mission_push.py backup`
  으로 받으니 6항목이 있었다 — 장치에 직접 물어서 확인한다.
- **병목은 전 구간을 재고 말한다.** 소스 → 중계 → 서버 → 화면, 구간마다 Hz·지연 표를 먼저 만든다. 한 구간을
  고쳤으면 사용자가 보는 그 화면에서 다시 잰다 (9/11: `POLL_MS=200` 을 고친 뒤에도 `livepush.py` 1 Hz 가 남아 있었다).
  갱신률은 **메시지 도착 수**로 잰다 — 값 변화로 재면 지상 정지 기체의 멀쩡한 링크가 죽어 보인다.
- **간접 지표 하나로 하드웨어 불량을 단정하지 마라.** 9/6~9/9 "SD 카드 불량" 은 오판이었다 — 같은 회차에
  FC CRC 와 받은 파일 md5 를 나란히 재니 FC 값은 4회 같고 받은 바이트만 갈렸다 (MAVFTP 전송 결함). 판정 전
  `fuser -v /dev/tty*`·`pgrep -af <도구>` 로 다른 세션이 장치를 잡고 있는지 본다. 결론이 뒤집히면 퍼진 문서를 전부 정정한다.
