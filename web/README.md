# web — shade01.shade-signals.com 비행로그 뷰어

로그를 올리면 목록이 뜨고, 클릭하면 **지도 위 궤적과 시간축 그래프가 동기화되어 재생되는**
분석 페이지가 나온다. 파싱은 리포의 [`tools/qgclog`](../tools/qgclog/) 를 그대로 쓴다.

**조회는 공개, 업로드만 공유 암호.**

```
목록      https://shade01.shade-signals.com/
분석      https://shade01.shade-signals.com/log/<id>          ?t=113.5 로 그 순간부터
비교      https://shade01.shade-signals.com/compare?a=<id>&b=<id>
실시간    https://shade01.shade-signals.com/live              지금 뜬 기체 (아래)
소개      https://shade01.shade-signals.com/intro             체계 소개 — 기체·페이로드·LOB→FIX (anime.js, 2026-09-10)
점검      https://shade01.shade-signals.com/preflight         비행 전 점검 — FC 를 읽어 GO/NO-GO (암호, 2026-09-20)
콕핏      https://shade01.shade-signals.com/cockpit           차량 센터 디스플레이 형식 — 3D 기체 + 실시간·기록 (2026-09-26)
상태      https://shade01.shade-signals.com/api/health
```

## 콕핏 `/cockpit` (2026-09-26)

Tesla Model 3/Y 라이트 모드 형식의 기체 상태 화면. `web/public/cockpit.html`
한 장이고, 값은 `/api/live/state`(실시간)와 `/api/logs`(기록 요약)에서만
읽는다 — 새 API 는 없다. 기체가 안 붙어 있으면 실시간 칸은 `—` 이다.

- **3D 모델은 `web/public/model/striver.glb`** 이고, 정본은 그것을 만드는
  Blender 스크립트 [`web/model/striver.py`](model/striver.py) 다. 치수는
  제조사 평면도(`airframes/striver-mini-vtol/images/02-structure-*`)에서, 도색·표식은
  실기 사진(2026-09-26)에서 뽑았다 — 전체 흰색, 우익 윗면 신고번호 `C2NV2850087`.
  좌익 윗면에는 같은 글씨로 기체명 `SHADE01`.
  모델을 고치면 스크립트를 고치고 다시 구워라 (Blender 4.5, GUI 불필요):

  ```bash
  ~/tools/blender-4.5.9-linux-x64/blender -b -P web/model/striver.py -- web/public/model/striver.glb [/tmp/preview.png]
  ```

  페이지는 노드 이름으로 부품을 찾는다 — `rotor_LF/RF/LB/RB`, `prop_nose`,
  `gps`. 이름을 바꾸면 로터 회전·부위 표시가 조용히 빠진다.
- three.js **0.186.1** (`vendor/three/`, GLTFLoader 포함)과 Inter 글꼴
  (`vendor/inter/`)을 벤더링한다. CDN 을 쓰지 않는다 (anime.js 와 같은 규칙).
- **첫 화면**은 기체만 크게 뜨고 아래 가운데에 SHADE SIGNALS 워드마크(끌어서 돌려 볼 수
  있다). 기체를 누르면 기수 방향으로 날아가 사라지며(위아래로 돌린 만큼만 기운다)
  대시보드가 열리고, 뒤에서 다시 날아 들어와 선회하며 선다. `#pf`·`#map` 으로 열면 건너뛴다.
- **탭**은 기본으로 아무것도 안 고른다(정보 카드·타일 없음). 고른 탭을 다시 누르면 풀린다.
- 상단줄 GPS 는 `위성 수 (수평 오차 m)` — 예 `32 (0.2)`.
- 워드마크는 `i-brand` 심볼(shade-signals.com 의 wordmark.js 자형) — 첫 화면 아래. 하단 도크(다른 페이지 링크)는 없다.
- 기체를 끌면 돌고, 휠·두 손가락으로 거리, 두 번 누르면 탭의 기본 시점.
  실시간이면 자세(roll/pitch)를 따라 기울고, ARM 중엔 모터 출력대로 로터가 돈다.
- **탑재칸** 6개(기수·배터리·배전·탑재·FC·GPS)를 누르면 칸이 강조되고 윗면 해치가
  들리며 동체가 비쳐 내부 부품(실치수)이 보인다. 부품 요약은 `cockpit.js` 의
  `BAYS`·`TAB_INFO` — 출처는 `components/*/README.md`. 부품을 바꾸면 여기도 고쳐라.
- **조종면**(에일러론·엘리베이터·러더)은 서보 출력대로 움직인다. 값은
  `d.servos` (−1~+1, 중립 1500us): 실시간은 `mav_live.py` 의 `SERVO_OUTPUT_RAW`
  (MAIN1/2 에일러론, port 1 = AUX1~3 엘리베이터·러더), 재생은 `playback.py` 의
  `actuator_outputs` 두 인스턴스. 크루즈는 `d.cruise` (MAIN8 %).
  - ⚠️ PX4 는 지금 AUX 스트림을 안 보낸다 — 실시간에서는 에일러론만 움직이고
    엘리베이터·러더는 중립이다. 로그 재생에는 AUX 가 있다.
  - ⚠️ 방향(`SURF_DIR`)과 AUX1/AUX3 좌우(`SURF_SRC`)는 실기와 대조 전이다.
  - 호버 비행은 조종면이 1500 고정이라 안 움직이는 것이 맞다 (9/5 로그 실측).
- **예측 경로** — 대지 속도 벡터(`vx`·`vy`)의 방향과 선회율로 3초 앞까지. 기수 앞에서
  기체 높이로 나가 상승률만큼 오르내리고, 0.5초마다 흰 화살촉(간격 = 속도). 높이 떠
  있으면 땅에 옅은 그림자 경로와 끝점에서 땅까지 선. 0.8 m/s 미만이면 끈다 (호버 제자리의
  방향은 잡음이다). 예측이지 계획 경로가 아니다.
- **땅과 홈** — 바닥은 홈(ARM 한 자리, FC `HOME_POSITION`)에 고정된 땅이다. 기체는
  가운데 그대로 있고, 땅이 고도만큼 내려가고 이동한 만큼 뒤로 흐르며 기수만큼 돈다.
  땅·홈·고도·예측 경로는 **한 축척**(`G`, 무대 1 = 4 m, 선형)이다 — 따로 줄이면 홈이
  땅 위에서 미끄러진다. 홈에는 H 패드와 기체 높이까지 서는 선, 20 m 넘게 떨어지면
  거리 표지(화면 밖이면 그쪽 가장자리). 기체 밑으로 땅까지 수직선. 위치는 1 Hz 라
  사이를 속도로 잇는다. 링크가 없으면 제자리. 휠·핀치 줌 1.4~40.
- **모터 부하** — 한 모터가 70% 넘으면 노랑, 80% 넘으면 빨강 (`/live` 와 같은 기준).
  좌측 모터 그림과 3D 로터(원판·값)가 **같은 함수**(`thr`)를 쓴다. 어느 탭이든 그 로터
  위에 값이 뜬다. 부품 탭은 로터마다 회전 방향(OPERATIONS.md 모터 지오메트리).
- **좌측 패널** — 자세계와 계기판(고도·배터리·전류, 모터 X 그림·편차·평균).
- **지도** — 상태줄의 기체/지도 스위치. 지도는 3D 바닥에 위성사진(Esri World Imagery)을
  땅 축척으로 깔고 격자를 걷는다. 가운데는 홈(링크가 없으면 비행장). 진하기·줌은
  `cockpit.js` 의 `SAT` (지금 0.70 · 줌 18 — 비행장은 18 까지만 있다). 2D 지도는 `/live`.
- **재생** — 상태줄 `재생` → 비행 목록 → 하단 재생 바. `/api/playback/*`(웹 재생과
  같은 엔진)의 상태가 실시간과 같은 모양이라 모든 칸·3D·지도가 로그로 움직인다.
  ⚠️ 재생 세션은 서버에 하나뿐이다 — `/live` 재생과 서로 덮는다.
- **점검** 탭 — `/preflight` 와 같은 스트림·암호(`sessionStorage pf_pw` 공유).
  묶음 판정을 해당 부위(GPS·전원·FC)에 색으로 칠한다. 판정은 여기서 하지 않는다.

## 비행 전 점검 `/preflight` (2026-09-20)

**버튼 하나로 FC 를 읽어 항목별 GO / NO-GO 를 낸다.** 현장에서 「지금 날려도
되나」 를 묻는 화면이다. 판정은 `tools/preflight/preflight.py` 가 내고 이
화면은 그리기만 한다 — 절차·근거·배포는 [`tools/preflight/README.md`](../tools/preflight/README.md).

🔴 **이 서버는 FC 와 직접 말하지 않는다.** FC 가 꽂힌 PC(rim3)의 에이전트를
HTTP 로 부르고 JSON 을 넘겨받는다. 랩서버를 브리지 허용 목록에 넣으면 공개
웹이 도는 기계가 FC 조종 포트에 상행 권한을 얻으므로, 그 길을 안 만든다.

`.env` 에 둘을 넣어야 켜진다 (없으면 화면은 뜨고 점검만 막힌다):

```
PREFLIGHT_KEY=<에이전트와 같은 값>
PREFLIGHT_AGENTS=100.117.47.105:4402,100.99.120.110:4402
PREFLIGHT_PASSWORD=<화면 접속 암호>
```

🔴 접속 암호는 **업로드와 다른 값**이다. 업로드는 로그를 영구히 남기고 점검은
그때뿐인 조회라, 하나로 묶으면 점검용으로 짧게 바꾸는 순간 업로드까지 약해진다.

## 소개 페이지 `/intro` (2026-09-10)

체계 소개 한 장. `web/public/intro.html` 파일 하나이고 `server.js` 가 `/intro`
로 라우팅한다. 애니메이션은 **anime.js 4.5.0** 이며 CDN 을 쓰지 않고
`web/public/vendor/animejs/` 에 벤더링한다 (Leaflet 과 같은 규칙).

- 버전 기록용으로 `web/package.json`·`package-lock.json` 을 커밋한다.
  `web/node_modules/` 는 `.gitignore` 에 있다 — 설치본은 커밋하지 않는다.
- 도입부는 SVG 실루엣을 Z 로 쌓아 만든 3D 기체(Striver Mini 4+1)와 한반도
  지도 위 임무 연출이 한 판에서 39초 주기로 돈다.
- 🔴 **헤드리스 검증은 `--virtual-time-budget` 으로 하지 마라.** 그것은
  `setTimeout` 만 앞당기고 anime 의 rAF 엔진은 첫 프레임에서 멈춘다 —
  정지 화면을 찍고 통과로 오인한다. CDP 로 **실시간 대기**해서 찍는
  [`tools/web/cdpshot.py`](../tools/web/cdpshot.py) 를 써라:

  ```bash
  .venv/bin/python tools/web/cdpshot.py http://127.0.0.1:4400/intro.html /tmp/intro.png 12
  ```

  `websocket-client` 가 필요하다 — 시스템 python 에는 없고 `.venv` 에 있다.

## 실시간 (2026-09-06)

목록 화면 상단의 **실시간** 버튼. 현장 노트북이 밀어 올리는 동안에만 점이
초록이고, 누르면 로컬 화면(`localhost:4400`)과 **같은 HUD·같은 차트**가 뜬다.

🔴 **현장 노트북은 `rim3` 다.** 비행 나갈 때 들고 나가는 PC 가 rim3 이고, FC 는
거기에 USB 나 ELRS 백팩으로 붙는다. **랩서버는 FC 를 직접 못 본다** — rim3 가
올려 주는 것을 받아 들고 있을 뿐이다. 그래서:

- rim3 가 꺼져 있거나 인터넷이 없으면 **점은 회색이고 그게 정상이다.**
  서버 잘못이 아니라 올려 줄 PC 가 없는 것이다.
- 중계를 **다른 PC 에 켜 봐야 소용없다.** 그 PC 에는 기체가 안 붙어 있다.

```
[FC] ──USB/ELRS──> [rim3 :4400] ──HTTPS POST 1초──> [랩서버] ──> /live
      현장                현장 노트북                    ku-labserver
```

🔴 **한 방향뿐이다.** rim3 가 밀어 올리기만 하고, 웹에서 기체로 가는 경로는
**없다.** `server.js` 에 소켓 코드가 없고, `livepush.py` 는 FC 를 향해 아무것도
안 열며, 트래커(`mav_live.py`)는 여전히 소켓에 쓰는 코드가 0줄이다. 웹에서
ARM·모드변경을 할 길이 구조적으로 존재하지 않는다.

| | |
|---|---|
| 보기 | **공개** — 사이트의 나머지와 같다 |
| 올리기 | `LIVE_PUSH_KEY` 가 있어야 한다 (`web/.env` ↔ rim3 의 `~/.config/shade-live.env`) |
| 끊기면 | 12초 뒤 「끊김」. 마지막 값은 남지만 `live=false` 라 화면이 얼었다고 말한다 |

⚠️ **화면 파일은 한 벌뿐이다** (`web/live/public/`). `live.js` 가 경로를 보고
어느 API 를 쓸지만 고른다 — 사본을 만들면 한쪽만 고쳐져 두 화면이 갈라진다.

⚠️ **Cloudflare 가 `Python-urllib` User-Agent 를 막는다** (`error code: 1010`).
키가 틀린 것처럼 403 이 오는데 키와 무관하다 — `livepush.py` 가 자기 UA 를
보내는 이유다.

## 왜 만들었나

CLI 분석은 `gram` 한 대에 묶여 있었고, 결과가 터미널 텍스트라 **시간축을 못 보여줬다.**
[#184 지오펜스 사건](../flights/2026-09-02-log184-geofence-lockout.md)을 밝힌 결정적 증거는
"113.5초 failsafe 발동 → 스로틀 -1.00 인데 하강률 0.00 → 165.5초 POSCTL 전환 후에야
-1.5 m/s" 라는 **시간에 따른 변화**였고, 그건 표로 옮겨 적어야 겨우 보였다.
이제 `?t=155` 로 열면 한눈에 보인다.

로그가 PC 3대에 흩어져 있던 문제도 같이 해결한다 — 서버가 정본 보관소다.

## 구조

```
server.js        node:http 서버. 외부 의존 0. 라우팅·업로드·gzip·정적 서빙
extract.py       .venv 로 실행. qgclog 로 파싱해 JSON 을 stdout 으로
public/          index.html(목록) log.html(분석) compare.html(비교)
                 chart.js(SVG 차트) player.js(재생) app.css
                 vendor/leaflet/  자체 호스팅 (CDN 미사용)
deploy/          systemd 유닛 2개 + cloudflared ingress + deploy.sh
tools/           uploadable.py — sync 6단계가 랩서버에서 돌리는 야외 판정
```

**Node 가 Python 을 서브프로세스로 부른다.** `qgclog` 는
`contextlib.redirect_stdout` 으로 전역 `sys.stdout` 을 바꾸고 `_patch_pyulog()` 로
pyulog 클래스를 영구 변형하므로 **스레드로 돌리면 서로 밟는다.** 프로세스를 나누면
그 문제가 원천적으로 없다. 실측 파싱 비용이 10MB 에 0.45초라 감당이 된다.

결과는 `DATA_DIR/cache/v1.<지문>/` 에 굽는다. **지문은 `qgclog.py` + `extract.py` 의
해시**라 파서를 고치면 캐시가 저절로 무효화된다 — 오늘 고친 버그가 캐시에 굳어
계속 보이는 일이 없다.

## 반드시 지킬 것

🔴 **`pyulog` 를 직접 부르지 마라.** 잘린 메시지 하나에서 읽기를 포기해 23MB 로그가
27초로 보인다. `extract.py` 가 유일한 파싱 경로다. 근거:
[PROCEDURE.md](../PROCEDURE.md) "분석기 — 잘린 메시지에서 멈추지 않는다".

🔴 **업로드는 한 디렉토리에 평면으로 쌓는다.** `qgclog._repair()` 가 구독 섹션이
유실된 로그를 복구할 때 **자기 디렉토리의 형제 로그**를 기증자로 쓴다. 하위 폴더를
만들면 기증자 풀이 쪼그라들어 복구가 안 된다.

🔴 **고도는 `_agl()` 을 거친다.** `z` 를 그대로 읽으면 EKF 원점 기준이라 지상 로그가
`-7.0 m` 로 나온다.

🔴 **`kill` / `fuser -k` 금지.** `Restart=` 때문에 TERM 을 보내면 유닛이 죽은 채 남는다.
`systemctl` 로만 다룬다.

🔴 **`.ulg` 원본은 웹으로 안 내보낸다.** 조회가 공개라 링크를 아는 누구나 받아가게
되고, 로그에는 비행장 좌표와 기체 전체 텔레메트리가 들어 있다. 분석에 필요한 값은
`sum`/`trk` 로 나가므로 원본을 열 이유가 없다. `/api/logs/<id>/file` 은 403 이다.
원본이 필요하면 서버의 `~/shade01-data/logs/` 에서 직접 가져와라.

🔴 **리포는 public 이다.** 서버 IP·터널 UUID·업로드 암호를 커밋하지 마라.
설정에는 `localhost` 만 쓴다 (앱이 루프백에 바인딩하므로 실제로 동작한다).

## 데이터 계약

`extract.py full <path>` 가 `{ok, row, sum, trk}` 를 낸다.

- **`row`** — 목록 한 줄. `badge` 는 규칙 기반 분류
  (`flight`/`hover`/`ground`/`abort`/`noarm`/`unknown`).
- **`sum`** — `qgclog.analyse()` 결과 그대로 + `uuid`. 최대/최소는 **원본 레이트**에서 뽑는다.
- **`trk`** — **균일 5 Hz 격자** 시계열. 토픽마다 레이트가 달라(자세 20Hz, 위치 10Hz,
  배터리·스틱 5Hz) 각자의 시간축을 보내면 지도·차트·커서가 서로 다른 인덱스를 쓰게 된다.
  격자 하나를 공유하면 `i = round(t * hz)` 하나로 전부 정렬된다.

⚠️ **격자 값은 보여주기용이다.** 5Hz 는 79.3A 같은 순간 첨두를 놓칠 수 있으므로
최대값은 항상 `sum` 을 쓴다. (실측: 격자 78.5A vs 요약 79.3A)

### 올릴 값이 없는 로그는 안 올라간다 (2026-09-05 · 2026-09-07 정정)

🔴 **지금 규칙은 [FLIGHT-SYNC.md](../FLIGHT-SYNC.md#무엇이-올라가는가) 다** — `flight`·`hover` 만
올리고 나머지는 `./shade01 sync` 6단계가 랩서버에서 지운다. 아래 표는 2026-09-05 의
`gather.sh`(2026-09-07 삭제) 규칙이라 **`ground` 행이 지금과 다르다.** 기록으로만 둔다.

옛 `gather.sh` 가 업로드 전에 거르던 세 가지:

| 사유 | 기준 |
|---|---|
| `unreadable` | **서버가 렌더하지 못한다** |
| `abort` | arm 하자마자 disarm (6초 이하) |
| `indoor` | GPS 가 붙어 있는데 **3D fix 를 한 번도 못 잡았다** |

`ground`·`hover`·`noarm`·`unknown` 은 올렸다 — 그래서 sync 와 싸웠고, 지웠다.

판정은 [`web/tools/uploadable.py`](tools/uploadable.py) 가 하고, 배지는
`extract.py` 의 `classify()` 를 그대로 쓴다 — 기준을 두 곳에 두면 "목록에
`abort` 로 보이는데 올라와 있는" 어긋남이 생긴다.

🔴 **판정은 서버가 실제로 도는 경로를 그대로 태운다.** `summarize()` 만 보고
통과시키면 안 된다 — **요약이 멀쩡해도 `build_track()` 에서 터지는 로그가 있다.**
실측(2026-09-05): `SP` 미정의로 6개가 회색 행이 됐는데 `extract.py row` 로는
전부 정상으로 보였다. 그래서 `armed_window`·`flight_key`·`decoded_points`·
`build_track` 까지 같은 순서로 부른다.

#### 실내 판정에 함정이 둘 있다 — 둘 다 실측으로 찾았다

**1. 토픽 이름이 펌웨어마다 다르다.** `sensor_gps` 만 보면 9/2 의 **실제 야외
비행**(`log_182`·`log_186`)이 "GPS 없음"으로 잡힌다 — 그쪽은
`vehicle_gps_position` 을 쓴다. 둘 다 봐야 한다.

**2. `fix_type` 에도 깨진 바이트가 들어온다.** `log_182` 는 1584샘플이 4(RTK)인데
한 샘플만 **215** 였다. 0~8 밖의 값을 버리고 최대를 본다.

⚠️ **GPS 토픽이 아예 없는 것은 실내로 치지 않는다.** 너무 짧아 한 번도 발행되지
않았을 수 있다 (실측: 9/5 야외 세션의 1.5초 로그).

🔴 **서버에 이미 있는 파일은 판정하지 않는다.** 기준이 나중에 바뀌어도 서버
목록이 저절로 흔들리면 안 된다.

⚠️ **판정이 터지면 올리는 쪽으로 기운다.** 막는 쪽으로 기울면 멀쩡한 비행이
조용히 사라진다 — 서버가 정본 보관소다.

2026-09-05 에 이 기준으로 서버를 정리했다: **117 → 72개.**
`abort` 34, `unreadable` 3, `indoor` 8 (8/31 세션 전체). 사본은 `ku` 에
전부 남아 있고, 문서가 인용한 5건은 수치 인용이라 링크가 깨지지 않는다.

## 로컬에서 돌리기

```bash
cd <repo>
LOG_DIR=$PWD/logs DATA_DIR=$PWD/web/data QGCLOG_PYTHON=$PWD/.venv/bin/python \
  PORT=4399 ~/.nvm/versions/node/v20.20.1/bin/node web/server.js
# http://localhost:4399
```

## 서버 설치 (ku-labserver, 최초 1회)

```bash
# 1. 리포 — public 이라 배포키가 필요 없다
ssh ku@<서버> 'git clone https://github.com/6K5EUQ/SHADE01.git ~/SHADE01'

# 2. venv — 이 서버에는 pip 도 ensurepip 도 없다. get-pip 로 부트스트랩한다.
ssh ku@<서버> '
  python3 -m venv --without-pip ~/shade01-venv
  curl -sS https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
  ~/shade01-venv/bin/python /tmp/get-pip.py -q
  ~/shade01-venv/bin/pip install -q -r ~/SHADE01/web/requirements.txt
  rm -f /tmp/get-pip.py
  ~/shade01-venv/bin/python -c "import pyulog, numpy; print(\"ok\")"'

# 3. 설정 — 암호는 여기서 만들고 커밋하지 않는다
ssh ku@<서버> '
  mkdir -p ~/shade01-data/logs
  cd ~/SHADE01/web && cp .env.example .env
  sed -i "s|^UPLOAD_PASSWORD=.*|UPLOAD_PASSWORD=$(openssl rand -base64 18)|" .env
  grep UPLOAD_PASSWORD .env'      # ← 이 값을 조종자에게 알려준다

# 4. 로그 올리기 — 어느 PC 에서든
./shade01 sync                # FC → 랩서버 → 웹 (FLIGHT-SYNC.md)다

# 5. 터널 — UUID 는 create 가 만들어 준다
ssh ku@<서버> '
  ~/.local/bin/cloudflared tunnel create shade01
  # 출력된 UUID 로 config 를 채운다
  sed "s/REPLACE_WITH_TUNNEL_UUID/<UUID>/g" ~/SHADE01/web/deploy/config-shade01.yml \
    > ~/.cloudflared/config-shade01.yml'
# DNS 는 `cloudflared tunnel route dns` 로 만들지 마라 — 서버 cert.pem 이 bewe.co.kr 존이라
# shade01.shade-signals.com.bewe.co.kr 로 잘못 만든다. Cloudflare API 로 CNAME
# shade01 → <UUID>.cfargotunnel.com (proxied) 를 만든다. 절차: 랩서버 ~/shade-signals/DEPLOY.md §4.4

# 6. systemd
ssh ku@<서버> '
  sudo cp ~/SHADE01/web/deploy/lab-shade01.service /etc/systemd/system/
  sudo cp ~/SHADE01/web/deploy/lab-tunnel-shade01.service /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable --now lab-shade01 lab-tunnel-shade01
  systemctl is-active lab-shade01 lab-tunnel-shade01'
```

### logs 는 심볼릭 링크다 — git 이 계속 "삭제됨" 이라 하지 않게

서버에서는 `~/SHADE01/logs` 가 데이터 디렉토리(`~/shade01-data/logs`)를 가리키는
심볼릭 링크다. 그래서 리포가 추적하는 `logs/.gitkeep` 이 그 자리에 없고, git 이
매번 `D logs/.gitkeep` + `?? logs` 로 보고한다. **배포가 `git pull --ff-only` 를
쓰므로 워킹트리가 더러우면 언젠가 걸린다.**

한 번만 걸어 두면 조용해진다 (2026-09-10):

```bash
ssh ku@<서버> 'cd ~/SHADE01 &&
  git update-index --skip-worktree logs/.gitkeep &&
  printf "logs\n" >> .git/info/exclude &&
  git status -sb'          # "## main...origin/main" 만 나와야 한다
```

🔴 **리포를 고쳐서 풀지 마라.** `.gitkeep` 을 지우면 `logs/` 가 없는 PC 에서
로그 수집이 깨진다. 이건 **그 서버만의 구성**이라 서버 로컬 설정으로 막는 것이 맞다.
`.git/info/exclude` 와 `skip-worktree` 는 둘 다 커밋되지 않는다.

## 배포 (이후)

```bash
ssh ku@<서버> 'cd ~/SHADE01 && ./web/deploy/deploy.sh'
```

## 장애 대응

| 증상 | 확인 | 대응 |
|---|---|---|
| **`git pull` 이 `Could not resolve host: github.com`** | `ssh ku@<서버> 'getent hosts github.com'` | 아래 「기관 DNS 가 죽으면」 절 |
| 500 / 페이지 안 뜸 | `systemctl status lab-shade01`, `tail ~/shade01-data/server.log` | `sudo systemctl restart lab-shade01` |
| 502 / 도메인만 죽음 | `systemctl status lab-tunnel-shade01` | 터널만 재시작. 다른 도메인엔 영향 없다 |
| 전부 "파싱 실패" | `curl .../api/health` 의 `upload`·`logs` | venv 가 깨졌다. 위 2단계를 다시 |
| 업로드 401 | `.env` 의 `UPLOAD_PASSWORD` | 비어 있으면 업로드가 막힌다 (의도된 동작) |
| 수치가 옛날 값 | `/api/health` 의 `fingerprint` | 파서를 고쳤으면 지문이 바뀌어 자동 재계산된다 |
| 디스크 | `df -h /`, `du -sh ~/shade01-data` | 실측 67개 = 209MB. 여유 205GB |

### 🔴 기관 DNS 가 죽으면 배포가 멈춘다 (2026-09-12)

**네트워크는 멀쩡한데 이름만 못 찾는 상태가 된다.** 랩서버는 기관 DNS
`203.253.179.3` · `203.253.179.2` 만 쓰고 있었는데, 그 둘이 동시에 응답을
멈췄다. `git pull` 이 `Could not resolve host: github.com` 으로 죽고 배포가
통째로 막힌다. ssh·Tailscale 은 IP 직접 연결이라 멀쩡해서 더 헷갈린다.

진단 — **공용 DNS 로 직접 물어보면 갈린다:**

```bash
ssh ku@<서버> 'getent hosts github.com'            # 실패
ssh ku@<서버> 'nslookup github.com 1.1.1.1'        # 성공  ← resolver 문제
ssh ku@<서버> 'nslookup github.com 203.253.179.3'  # timed out ← 기관 DNS 사망
```

⚠️ **`systemd-resolved` 재시작으로는 안 풀린다.** 서버가 죽은 것이라
resolver 는 잘못이 없다. `FallbackDNS=` 도 소용없다 — 그것은 DNS 가 **하나도
설정되지 않았을 때만** 쓰이고, 링크에 DNS 가 있으면 그것만 시도하다 타임아웃한다.

고친 방법 — **링크 DNS 목록 뒤에 공용 DNS 를 덧붙인다:**

```bash
ssh ku@<서버> '
  sudo nmcli con mod netplan-enp4s0 \
      ipv4.dns "203.253.179.3,203.253.179.2,1.1.1.1,8.8.8.8"
  sudo nmcli con up netplan-enp4s0
  resolvectl status enp4s0 | grep "DNS Server"'
```

🔴 **기관 DNS 를 앞에 둔다.** 기관 내부 이름(랩 장비 등)은 그쪽만 안다.
살아 있으면 기관 DNS 가 쓰이고, 죽었을 때만 공용으로 넘어간다.

⚠️ **`nmcli` 로 바꿔야 영구적이다.** `/etc/netplan/90-NM-*.yaml` 은
NetworkManager 가 생성하는 파일이라 직접 고치면 덮인다. `nmcli con mod` 는
그 파일까지 같이 갱신한다.

#### DNS 가 죽은 동안 배포하는 법 — git bundle

고치기 전에 급히 배포해야 하면 rim3 에서 번들로 밀어넣는다 (github 경유 없이):

```bash
SRV=$(ssh ku@<서버> 'cd ~/SHADE01 && git rev-parse HEAD')
git bundle create /tmp/u.bundle ${SRV}..HEAD --branches=main
scp /tmp/u.bundle ku@<서버>:/tmp/
ssh ku@<서버> 'cd ~/SHADE01 && git fetch /tmp/u.bundle HEAD && git merge --ff-only FETCH_HEAD'
```

⚠️ `git bundle create <범위>` 만 쓰면 브랜치 이름이 안 담겨 `couldn't find
remote ref main` 이 난다. `--branches=main` 을 붙이거나, 받는 쪽에서
`HEAD` 를 참조하라 (위 예시가 후자다).
