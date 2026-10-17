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

🔴 **기체와 양방향인 것은 rim3 하나다** (2026-10-16). 기체 ↔ 조종기(ELRS) ↔ rim3, 기체 ↔ USB ↔ rim3 만 있다.
**웹은 읽기 전용, 제어는 SHADEX 앱만** 한다 (2026-10-17). 앱은 rim3·ku·gram 에 있다 — rim3 앱이 기체와 붙고(master),
ku·gram 앱(remote)은 같은 화면에서 rim3 백엔드를 거쳐 **미션 업로드까지 똑같이** 한다. rim3 백엔드의 바깥 입구는
Tailscale 주소 하나이고 ku-dgs1·gram 주소만 받는다(브라우저·하트비트 요청 거부). ku·gram 앱은 켜져 있는 동안에만
rim3 에 묻는다(상태 초당 2번·gzip, 창이 가려지면 멈춤) — 꺼지면 rim3 에서 나가는 것이 0 이다. 타일·로그·재생은 rim3 를
거치지 않는다. 앱의 「공유」 버튼은 웹 중계(`shade-livepush`)를 켜고 끈다. 브리지·트래커·링크 서비스는 localhost 에만 열려
있고, 앱 백엔드·링크 서비스는 남의 웹페이지가 보내는 요청(CSRF)을 거부한다. 웹 점검·웹→rim3 링크 지정(pin)은 없앴다.

🔴 **SHADEX 앱은 이 저장소의 [`shadex/`](shadex/README.md) 다** (2026-10-17, 별도 SHADEX 저장소를 합쳤다 — 그 저장소는 없다).
웹과 앱은 같은 콕핏 [`web/public/cockpit.*`](web/public/cockpit.js) 을 쓰고, `?app=1` 일 때만 미션 편집·공유·하트비트·로그
업로드가 켜진다 — 화면을 고치면 웹과 앱이 함께 바뀐다. 앱이 FC 에서 읽거나 올린 미션은 `~/.cache/shadex/fc_mission.json`
→ 트래커 → 웹 미션 탭으로 간다. DRONE01 에는 반영하지 않는다 (요청할 때만).

🔴 **지상국 하트비트는 rim3 의 SHADEX 앱만 보낸다** (2026-10-16 배포). ku·gram 앱은 하트비트와 무관하다. 앱(또는 QGC)이 꺼져 있으면 **시동이 안 걸리고**
(`NAV_DLL_ACT=2`), 비행 중 앱을 끄면 **약 10초 뒤 RTL** 이다 — 비가시권 비행을 위한 의도된 동작이다.
백팩 깨우기는 `shadex-link` 서비스가 하고(GCS 아님), `shade-backpack`(`backpack_poke.py`)은 퇴역했다 —
[`shadex/DESIGN.md`](shadex/DESIGN.md). 둘이 다 살아 있으면 **USB 경로가 우선**이다.

🔴 **브리지는 rim3 트래커(→ 웹)로만 보낸다** (2026-10-12). 다른 PC(`ku-dgs1`·`rim`·
`gram-labtop`)의 QGC·트래커를 [`pc_bridge.sh`](shade-bridge/pc_bridge.sh) 의 `TARGETS`
에 **다시 넣지 마라.** LTE 동글 뒤에서 Tailscale Tokyo 중계를 타 상행 ~186 KB/s
(시간당 ~670 MB)를 먹었다. 보는 창은 웹이고, QGC 는 rim3 에서 직접 본다.
「다른 PC 에서 링크 없음」은 고장이 아니라 이 결정이다 —
[근거](shade-bridge/README.md#중계-대상).

🔴 **천이는 전부 막혀 있다** (2026-10-13). `RC_MAP_TRANS_SW=0` — SD 스위치(CH7)가 아무 기능도 안 한다. 9/17 에 연 수동 천이를 되돌렸다.
**자동 천이는 계속 막혀 있다** — 미션 이착륙이 `22`/`21` 이라 `84`/`85` 로
바꾸는 순간 미션 시동만으로 천이가 걸린다.

🟢 **에어스피드 영점은 판정됐다** (2026-10-13). `SENS_DPRES_OFF=-3.0643` 이 **2026-09-11
16:48(KST) 부터** 들어가 있고, 그 뒤 로그에서 7 m/s 넘는 구간의 공기속도가 GPS 속도보다
**약 1 m/s 낮다** (`log_338` 8.7→7.3, `log_363` 10.5→9.4). 그 전(`-4.518`)에는 5~10 m/s 낮았다.
🔴 **정지·저속 값은 영점 판정에 쓰지 마라** — 차압 센서 **온도**에 따라 −5 ~ +4.6 m/s 로 흔들린다
(1 °C 당 약 −2.8 Pa, 32.8 °C 에서 0 — 오늘은 센서가 30 °C 라 +4.3). 남은 것은 **배율**
(`ASPD_SCALE_1=1.0` 미학습)과 고속 구간의 약 −10 %다.
`VT_ARSP_TRANS=14` 는 영점 흡수용으로 올렸던 값이다 — 되돌릴지는 별도 결정이다.
근거는 [`FC_CHANGELOG.md`](FC_CHANGELOG.md) 2026-10-13 「에어스피드 영점 판정」 절.

## 문서 지도

| 파일 | 내용 |
|---|---|
| [`README.md`](README.md) | 소개 — 무엇을 하는 저장소인가 (화면 위주) |
| [`OPERATIONS.md`](OPERATIONS.md) | **운용 상세** — 기체 식별·링크 구성·현재 상태·다음 비행 전 |
| [`FC_CHANGELOG.md`](FC_CHANGELOG.md) | **FC 변경 이력 — 작업 전 필독** |
| [`FLIGHT-SYNC.md`](FLIGHT-SYNC.md) | **비행 직후 한 줄** — `./qgc sync` 로 FC → 웹 |
| [`PARSING.md`](PARSING.md) | 🔴 **로그 파싱 정본 — 읽기 작업 전 필독** |
| [`PROCEDURE.md`](PROCEDURE.md) | 로그 수집 → 분석 → 기록 절차 (손으로 할 때) |
| [`shadex/`](shadex/README.md) | **SHADEX 지상국 앱** (rim3) — 실행·CLI·구조. 설계는 [`DESIGN.md`](shadex/DESIGN.md) |
| [`docs/firmware/`](docs/firmware/BUILD.md) | **펌웨어 빌드·플래시** — `.px4` 는 git 에 없다, 절차가 정본 |
| [`skills/shade01-test/`](skills/shade01-test/SKILL.md) | **비행 전 점검** — `./shade01 test` (읽기 전용, 3~6초) |
| [`tools/preflight/`](tools/preflight/README.md) | 점검의 **정본**(임계값·판정). 콕핏 점검 탭은 앱에만 있다 (웹에서는 없앴다) |
| [`docs/emergency/`](docs/emergency/README.md) | **현장 체크리스트** (이륙 전·직후·비상) — FC 값을 바꿨으면 여기 표도 같이 고쳐라 |
| [`missions/`](missions/README.md) | **미션 `.plan` 정본** — 번호로 관리. 올리는 법·금지 명령 |
| [`config/SETTINGS.md`](config/SETTINGS.md) | 9/2 스냅샷의 **구조** 정리본 — 값은 낡았다, 인용 금지 |
| [`gcs/ACCESS.md`](gcs/ACCESS.md) | PC 별 Tailscale 주소·계정·제약 |
| [`print3d/`](print3d/README.md) | **3D 프린터 출력 모형** — `web/model/striver.py` 형상을 출력용으로 가공 (준비 단계) |
| [`flights/`](flights/) | 비행별 분석 — `.ulg` 가 사라져도 남는 정본 |

## 🔴 값을 뽑을 때 — 실내 조회값과 실비행값을 섞지 마라

**이 기체는 대부분 실내에 있다.** 배터리를 뺀 채 FC 를 `rim3` 에 USB 로 직결해
상태를 조회하는 일이 잦고, **야외 실비행은 가끔이다.** 그래서 "지금 FC 가 내는 값"
은 대개 **실내·무배터리·GPS 불량** 조건의 값이다.

**어떤 수치를 문서·판정에 쓰려면 실비행 로그에서 뽑아라.** 지금 붙어 있는 FC 를
읽어 그대로 적으면 안 된다. 실측으로 겪은 것들:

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

⚠️ **편차를 반드시 적는다.** 기압계는 편차 1.6m 라 "−10.4m" 하나만 적으면 다음에
−12m 를 보고 "틀렸다" 고 판단하게 된다. 범위와 조건(공중/지상, 편수, 날짜)을 함께 남겨라.

## 알아 둘 것

- 🔴 **FC 에 붙는 도구는 [`tools/fc/fcport.py`](tools/fc/fcport.py) 로 연다.** USB id(Pixhawk 6C)로 고르고
  첫 하트비트가 PX4(12)·VTOL(22) 가 아니면 멈춘다 — `/dev/ttyACM0` 을 그대로 열지 마라.
  펌웨어를 새로 올려 `MAV_TYPE` 이 초기화되면 전부 거부되므로 QGC 직결로 먼저 복원한다.
- **`.ulg` 는 git 에 안 들어간다** (`.gitignore`). 수치를 문서로 남기는 것이 유일한
  영구 기록이다. 정본 보관소는 [shade01.shade-signals.com](https://shade01.shade-signals.com).
- **로그는 `logs/` 에 평면으로 쌓는다.** 날짜 하위폴더를 만들지 마라 —
  `_repair()` 가 같은 디렉토리의 형제 로그만 기증자로 쓴다.
- 🔴 **로그를 읽는 작업 전에 [`PARSING.md`](PARSING.md) 를 읽어라.** 분석·목록·웹
  표시·"파싱이 깨졌다" 는 보고가 전부 해당한다. **지금까지 "깨졌다" 로 보고된 것의
  대부분이 파일 문제가 아니었다** — 파일은 멀쩡한데 도구·직렬화·전송이 깨진 것이었다.
  파일부터 의심하면 매번 헛다리를 짚고, 실제로 여섯 번 그랬다.
- **`pyulog` 를 직접 부르지 마라.** 잘린 메시지에서 조용히 멈춘다. `./qgc` 를 거쳐라.
- **`rim3` 도 이제 push 된다** (2026-09-06, SSH 키로 해결). 원인은 `gh` 로그인이
  아니라 `credential.helper` 가 `gh auth git-credential` 이라 HTTPS push 에
  `yyrrm` 토큰이 쓰이던 것이었다. origin 을 SSH 로 바꿔 우회했다 —
  [절차](gcs/ACCESS.md#rim3-push-해결--ssh-키로-2026-09-06).
  **`rim` 은 수동 갱신 전용이다** (2026-09-10 결정) — 원격에서 push·scp·ssh 조작을 하지 않고,
  그 PC 에 앉아 `git pull` 로만 맞춘다. 자동화 대상(`hosts.conf` SOURCES·브리지 후보)에서 뺐다.
- 🔴 **raspb1 은 쇼트로 죽었다** (2026-09-10 확정). 컴패니언·공중 노드 없음. `raspb1@…` 절차는 전부 기록이다.
