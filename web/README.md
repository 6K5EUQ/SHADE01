# web — shade01.shade-signals.com 비행로그 뷰어

로그를 올리면 목록이 뜨고, 클릭하면 **지도 위 궤적과 시간축 그래프가 동기화되어 재생되는**
분석 페이지가 나온다. 파싱은 리포의 [`tools/qgclog`](../tools/qgclog/) 를 그대로 쓴다.

**조회는 공개, 업로드만 공유 암호.**

```
콕핏      https://shade01.shade-signals.com/                    첫 화면 — 3D 기체 + 실시간·미션·로그 (/cockpit 도 같은 페이지)
목록      https://shade01.shade-signals.com/analysis/log
분석      https://shade01.shade-signals.com/analysis/log/<id>   ?t=113.5 로 그 순간부터
비교      https://shade01.shade-signals.com/analysis/compare?a=<id>&b=<id>
소개      https://shade01.shade-signals.com/intro               체계 소개 — 기체·페이로드·LOB→FIX
상태      https://shade01.shade-signals.com/api/health
```

옛 `/log/<id>`·`/compare` 는 새 자리로 301 한다.

🔴 **웹은 읽기 전용이다.** 미션 편집·업로드·점검·공유는 [SHADEX 앱](../shadex/README.md) 만 한다 —
같은 콕핏 파일을 `?app=1` 로 띄울 때만 켜진다.

## 콕핏 `/` (2026-09-26)

Tesla Model 3/Y 라이트 모드 형식의 기체 상태 화면. `web/public/cockpit.html`
한 장이다. 기체가 안 붙어 있으면 실시간 칸은 `—` 이다.

읽는 엔드포인트:

| 경로 | 무엇 |
|---|---|
| `/api/live/state` | 실시간 (기체 Pi5 가 올린 것) |
| `/api/logs` · `/api/logs/<id>/sum` | 기록 목록·요약 |
| `/api/playback/*` | 로그 재생 — `127.0.0.1:4401`(`shade-playback`, `mav_live.py`)로 넘긴다 |
| `/api/cam/recs` · `/api/cam/rec/<name>` | 기내 녹화 목록·파일(Range) — Pi5 가 로그 올리기 때 같이 올린 것만. 실시간 영상 경로는 웹에 없다 |
| `/terrain/dem.json` · `/terrain/dem.bin` | 미션 지형 ([terrain/README.md](public/terrain/README.md)) |

- **탭** — 비행 · 점검(앱 전용) · 미션 · 로그. 기본은 아무것도 안 고른다(정보 카드·타일 없음).
  고른 탭을 다시 누르면 풀린다. 미션 탭은 웹에서는 보기만 한다.
- **시점** — 기체 · 공간 · 지도. 왼쪽 Ctrl 을 혼자 눌렀다 떼면 이 순서로 돈다.

- **3D 모델은 `web/public/model/striver.glb`** 이고, 정본은 그것을 만드는
  Blender 스크립트 [`web/model/striver.py`](model/striver.py) 다. 치수는
  제조사 평면도(`airframes/striver-mini-vtol/images/02-structure-*`)에서, 도색·표식은
  실기 사진(2026-09-26)에서 뽑았다 — 전체 흰색, 우익 윗면 신고번호 `C2NV2850087`.
  좌익 윗면에는 같은 글씨로 기체명 `SHADE01`.
  모델을 고치면 스크립트를 고치고 다시 구워라 (Blender 4.5):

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
- 상단줄 GPS 는 `위성 수 (수평 오차 m)` — 예 `32 (0.2)`.
- 기체를 끌면 돌고, 휠·두 손가락으로 거리, 두 번 누르면 탭의 기본 시점.
  실시간이면 자세(roll/pitch)를 따라 기울고, ARM 중엔 모터 출력대로 로터가 돈다.
- **탑재칸** 6개(기수·배터리·배전·탑재·FC·GPS)를 누르면 칸이 강조되고 윗면 해치가
  들리며 동체가 비쳐 내부 부품(실치수)이 보인다. 부품 요약은 `cockpit.js` 의
  `BAYS`·`TAB_INFO` — 출처는 `components/*/README.md`. 부품을 바꾸면 여기도 고쳐라.
- **조종면**(에일러론·엘리베이터·러더)은 서보 출력대로 움직인다. 값은
  `d.servos` (−1~+1, 중립 1500us): 실시간은 `mav_live.py` 의 `SERVO_OUTPUT_RAW`
  (MAIN1/2 에일러론, port 1 = AUX1~3 엘리베이터·러더), 재생은 `playback.py` 의
  `actuator_outputs` 두 인스턴스. 크루즈는 `d.cruise` (MAIN8 %).
  ⚠️ PX4 는 AUX 스트림을 안 보내 실시간에서는 에일러론만 움직인다 (재생에는 AUX 가 있다).
  방향(`SURF_DIR`)·좌우(`SURF_SRC`)는 실기와 대조 전이다.
- **예측 경로** — 대지 속도 벡터(`vx`·`vy`)와 선회율로 3초 앞까지, 0.5초마다 화살촉.
  0.8 m/s 미만이면 끈다. 예측이지 계획 경로가 아니다.
- **땅과 홈** — 바닥은 홈(FC `HOME_POSITION`)에 고정된 땅이고 기체는 가운데 그대로 있다.
  땅·홈·고도·예측 경로는 **한 축척**(`G`, 무대 1 = 4 m)이다 — 따로 줄이면 홈이 땅 위에서 미끄러진다.
- **모터 부하** — 한 모터가 70% 넘으면 노랑, 80% 넘으면 빨강 (로컬 트래커 `live.js` 와 같은 기준).
  좌측 모터 그림과 3D 로터(원판·값)가 **같은 함수**(`thr`)를 쓴다. 어느 탭이든 그 로터
  위에 값이 뜬다.
- **공간·지도** — 공간은 3D 바닥에 위성사진(Esri World Imagery)을 땅 축척으로 깔고, 지도는 위에서 내려다본
  2D 위성사진이다. 가운데는 홈(링크가 없으면 비행장). 진하기·줌은 `cockpit.js` 의 `SAT`.
- **캠(로그 재생)** — 로그 재생 중에만 캠 버튼이 보이고, 그 비행 시각을 품은 기내 녹화(`/api/cam/recs`)를 재생 시각에 맞춰 튼다.
- **재생** — 로그 탭의 목록에서 하나를 누르면 하단 재생 바가 뜬다. 서버는 `?name=` 으로만 찾고
  「열린 파일」이 없어 **보는 사람마다 따로** 재생한다. 열 때 `/api/playback/frames` 로 비행 전체를 받아 브라우저가 보간한다.
- **점검** 탭 — 앱 전용. 판정은 [`tools/preflight/`](../tools/preflight/README.md) 가 낸다.

## 소개 페이지 `/intro`

체계 소개 한 장. `web/public/intro.html` 파일 하나이고 `server.js` 가 `/intro`
로 라우팅한다. 애니메이션은 **anime.js 4.5.0** 이며 CDN 을 쓰지 않고
`web/public/vendor/animejs/` 에 벤더링한다 (Leaflet 과 같은 규칙).

- 버전 기록용으로 `web/package.json`·`package-lock.json` 을 커밋한다.
  `web/node_modules/` 는 `.gitignore` 에 있다 — 설치본은 커밋하지 않는다.
- 🔴 **헤드리스 검증은 `--virtual-time-budget` 으로 하지 마라.** 그것은
  `setTimeout` 만 앞당기고 anime 의 rAF 엔진은 첫 프레임에서 멈춘다 —
  정지 화면을 찍고 통과로 오인한다. CDP 로 **실시간 대기**해서 찍는
  [`tools/web/cdpshot.py`](../tools/web/cdpshot.py) 를 써라:

  ```bash
  .venv/bin/python tools/web/cdpshot.py http://127.0.0.1:4400/intro.html /tmp/intro.png 12
  ```

  `websocket-client` 가 필요하다 — 시스템 python 에는 없고 `.venv` 에 있다.

## 실시간 중계 `/api/live/*`

콕핏이 실시간 값을 읽는 곳. 기체 Pi5 의 `shade-livepush`(`web/live/livepush.py`)가 LTE 로 0.1초마다 gzip·증분으로 올린다.
rim3 SHADEX 앱의 「공유」 버튼이 Pi5 의 이 서비스를 켜고 끈다 (기본 꺼짐, rim3 의 옛 중계는 껐다 — 2026-11-06).

🔴 **중계는 기체 Pi5(`shade01`)가 한다.** FC 는 Pi5 에 UART/USB 로 붙고 Pi5 의 로컬 트래커가 읽는다.
rim3 는 지상국이라 USB·LTE·ELRS 로 따로 받지만 웹으로는 안 올린다. **랩서버는 FC 를 직접 못 본다** —
Pi5 가 올려 주는 것을 받아 들고 있을 뿐이다. 그래서:

- 실시간 칸이 `—` 이면 먼저 앱의 **「공유」가 꺼져 있는지** 본다. 그다음 Pi5 가 꺼졌거나 LTE 가 없는 경우다.
- 중계를 **기체 없는 PC 에 켜 봐야 소용없다.** 그 PC 에는 기체가 안 붙어 있다.

```
[FC] ─UART/USB─> [Pi5 :4400] ──HTTPS POST 0.1초 (LTE)──> [랩서버] ──> 콕핏 (/)
      기체            기체 탑재                              ku-labserver
[FC] ─USB·LTE·ELRS─> [rim3 :4400]   지상국 화면·앱 (웹으로는 안 올린다)
```

🔴 **한 방향뿐이다.** Pi5 가 밀어 올리기만 하고, 웹에서 기체로 가는 경로는
**없다.** `server.js` 에 소켓 코드가 없고, `livepush.py` 는 FC 를 향해 아무것도
안 열며, 트래커(`mav_live.py`)는 여전히 소켓에 쓰는 코드가 0줄이다. 웹에서
ARM·모드변경을 할 길이 구조적으로 존재하지 않는다.

| | |
|---|---|
| 보기 | **공개** — 사이트의 나머지와 같다 |
| 올리기 | `LIVE_PUSH_KEY` 가 있어야 한다 (`web/.env` ↔ Pi5 의 `~/.config/shade-live.env`) |
| 끊기면 | 12초 뒤 「끊김」. 마지막 값은 남지만 `live=false` 라 화면이 얼었다고 말한다 |

⚠️ **Cloudflare 가 `Python-urllib` User-Agent 를 막는다** (`error code: 1010`).
키가 틀린 것처럼 403 이 오는데 키와 무관하다 — `livepush.py` 가 자기 UA 를
보내는 이유다.
