# web — shade01.shade-signals.com 비행로그 뷰어

로그를 올리면 목록이 뜨고, 클릭하면 **지도 위 궤적과 시간축 그래프가 동기화되어 재생되는**
분석 페이지가 나온다. 파싱은 리포의 [`tools/qgclog`](../tools/qgclog/) 를 그대로 쓴다.

**조회는 공개, 업로드만 공유 암호.**

```
콕핏      https://shade01.shade-signals.com/                    첫 화면 — 3D 기체 + 실시간·기록·점검 (/cockpit 도 같은 페이지)
목록      https://shade01.shade-signals.com/analysis/log
분석      https://shade01.shade-signals.com/analysis/log/<id>   ?t=113.5 로 그 순간부터
비교      https://shade01.shade-signals.com/analysis/compare?a=<id>&b=<id>
소개      https://shade01.shade-signals.com/intro               체계 소개 — 기체·페이로드·LOB→FIX (anime.js, 2026-09-10)
상태      https://shade01.shade-signals.com/api/health
```

2026-10-07 개편: 콕핏을 첫 화면으로 올리고 목록·분석·비교를 `/analysis` 아래로 옮겼다.
옛 `/log/<id>`·`/compare` 는 새 자리로 301 한다. 실시간 화면(`/live`)과 점검 화면(`/preflight`)은
웹에서 뺐다 — 실시간은 콕핏이, 점검은 콕핏 점검 탭이 맡는다.

## 콕핏 `/` (2026-09-26)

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
- **모터 부하** — 한 모터가 70% 넘으면 노랑, 80% 넘으면 빨강 (로컬 트래커 `live.js` 와 같은 기준).
  좌측 모터 그림과 3D 로터(원판·값)가 **같은 함수**(`thr`)를 쓴다. 어느 탭이든 그 로터
  위에 값이 뜬다. 부품 탭은 로터마다 회전 방향(OPERATIONS.md 모터 지오메트리).
- **좌측 패널** — 자세계와 계기판(고도·배터리·전류, 모터 X 그림·편차·평균).
- **지도** — 상태줄의 기체/지도 스위치. 지도는 3D 바닥에 위성사진(Esri World Imagery)을
  땅 축척으로 깔고 격자를 걷는다. 가운데는 홈(링크가 없으면 비행장). 진하기·줌은
  `cockpit.js` 의 `SAT` (지금 0.70 · 줌 18 — 비행장은 18 까지만 있다).
- **재생** — 상태줄 `재생` → 비행 목록 → 하단 재생 바. `/api/playback/*`(웹 재생과
  같은 엔진)의 상태가 실시간과 같은 모양이라 모든 칸·3D·지도가 로그로 움직인다.
  ⚠️ 재생 세션은 서버에 하나뿐이다 — 두 사람이 동시에 재생하면 서로 덮는다.
- **점검** 탭 — `/api/preflight/stream` 과 암호(`sessionStorage pf_pw`). 서버 오류 문구를 그대로 보이고, 판정 없이 스트림이 끊기면 「점검 중단」.
  묶음 판정을 해당 부위(GPS·전원·FC)에 색으로 칠한다. 판정은 여기서 하지 않는다.

## 비행 전 점검 — 콕핏 점검 탭 (2026-09-20, 2026-10-07 콕핏으로 통합)

**버튼 하나로 FC 를 읽어 항목별 GO / NO-GO 를 낸다.** 현장에서 「지금 날려도
되나」 를 묻는 기능이다. 판정은 `tools/preflight/preflight.py` 가 내고 이
화면은 그리기만 한다 — 절차·근거·배포는 [`tools/preflight/README.md`](../tools/preflight/README.md).

🔴 **이 서버는 FC 와 직접 말하지 않는다.** FC 가 꽂힌 PC(rim3)의 에이전트를
HTTP 로 부르고 JSON 을 넘겨받는다. 랩서버를 브리지 허용 목록에 넣으면 공개
웹이 도는 기계가 FC 조종 포트에 상행 권한을 얻으므로, 그 길을 안 만든다.

`.env` 에 둘을 넣어야 켜진다 (없으면 점검 탭은 뜨고 점검만 막힌다):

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

## 실시간 중계 `/api/live/*` (2026-09-06)

콕핏이 실시간 값을 읽는 곳. 웹의 실시간 화면(`/live`)은 2026-10-07 에 뺐고, 같은 화면은
현장 노트북의 로컬 트래커(`localhost:4400`)에만 남는다.

🔴 **현장 노트북은 `rim3` 다.** 비행 나갈 때 들고 나가는 PC 가 rim3 이고, FC 는
거기에 USB 나 ELRS 백팩으로 붙는다. **랩서버는 FC 를 직접 못 본다** — rim3 가
올려 주는 것을 받아 들고 있을 뿐이다. 그래서:

- rim3 가 꺼져 있거나 인터넷이 없으면 콕핏 실시간 칸이 `—` 이고 그게 정상이다.
  서버 잘못이 아니라 올려 줄 PC 가 없는 것이다.
- 중계를 **다른 PC 에 켜 봐야 소용없다.** 그 PC 에는 기체가 안 붙어 있다.

```
[FC] ──USB/ELRS──> [rim3 :4400] ──HTTPS POST 1초──> [랩서버] ──> 콕핏 (/)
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

⚠️ **Cloudflare 가 `Python-urllib` User-Agent 를 막는다** (`error code: 1010`).
키가 틀린 것처럼 403 이 오는데 키와 무관하다 — `livepush.py` 가 자기 UA 를
보내는 이유다.
