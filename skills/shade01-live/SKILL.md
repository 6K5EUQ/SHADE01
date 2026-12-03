---
name: shade01-live
description: 지금 날고 있는 기체의 실시간 상태를 rim3 트래커(localhost:4400)에서 읽는다. 링크가 붙었는지(USB/LTE/ELRS), 모드·고도·전압이 들어오는지, 화면이 안 뜰 때 진단에 쓴다. 읽기 전용이라 FC 로 아무것도 안 보낸다. 지나간 .ulg 분석은 shade01-log, 비행 전 점검(날려도 되나)은 shade01-test 쪽이다.
---

# shade01-live — 실시간 상태 읽기

rim3 의 트래커(`shade-live`, `http://localhost:4400`)가 받는 **지금 이 순간**의 기체 상태를 읽는다.
조작은 SHADEX 앱만 한다 — 트래커와 웹은 읽기 전용이다.

**이 스킬은 SHADE01 리포가 정본이다** (`skills/shade01-live/SKILL.md`).
`~/.claude/skills/shade01-live` 는 그쪽을 가리키는 심볼릭이다 — 사본을 만들지 마라.

```
<SHADE01>/web/live/mav_live.py    UDP MAVLink 수신 → 로컬 HTTP (127.0.0.1:4400)
<SHADE01>/web/live/livepush.py    웹 중계 (rim3 → shade01.shade-signals.com, 한 방향)
<SHADE01>/web/live/_selftest.py   서버쪽 자체검사 (FAIL 0 이어야 배포)
<SHADE01>/web/live/README.md      설계·함정 전문
```

## 링크 구조

```
FC ─USB─ shade-bridge ─UDP 14551─► 트래커 (USB)
 ├─GPS2 UART─ Pi5 shade-bridge ═LTE·Tailscale═ shadex-link ─UDP 14553─► 트래커 (LTE)
 └─ELRS─ 백팩 10.0.0.1 ─ shadex-link ─UDP 14552─► 트래커 (ELRS)
트래커 ─ shade-livepush ─► 웹   (SHADEX 앱 「공유」 버튼이 켜고 끈다)
```

- 여럿 들어오면 **USB → LTE → ELRS** 순으로 하나를 쓴다. 우선 경로가 2초 조용하면 아래로 넘어간다 (`LINK_PRIORITY`).
  비행 중엔 촘촘한 LTE, 끊기면 ELRS 가 이어받는다.
- 백팩 깨우기는 `shadex-link` 가 한다. 포트표·하트비트는 [`shadex/DESIGN.md`](../../shadex/DESIGN.md).
- 브리지는 rim3 트래커로만 보낸다 — 다른 PC 를 `TARGETS` 에 넣지 마라 ([근거](../../shade-bridge/README.md#relay-targets)).

## 상태 읽기

```bash
systemctl --user status shade-live shade-bridge shadex-link
curl -s 'http://127.0.0.1:4400/api/state?track=0' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["link"], d["links"])'
```

`link` 가 지금 쓰는 경로, `links` 가 붙어 있는 전부(경로→몇 초 전)다.
`/api/live/state` 도 같은 응답이다 (콕핏이 웹과 같은 이름으로 부른다).

🔴 **「서비스가 떠 있다」와 「데이터가 온다」는 다른 말이다.** `links` 가 비었거나 오래됐으면
값은 마지막 프레임이다 — 현재값처럼 말하지 마라.

🔴 **API 는 `curl` 이 아니라 파서로 확인한다.** NaN 이 섞이면 `curl` 은 200 이지만
브라우저 `JSON.parse` 가 응답 전체를 거부한다. 서버는 `dumps_json()` 으로 NaN·±Inf 를 null 로
바꾼다 — 이 경로를 우회해 `json.dumps` 를 직접 부르지 마라.

## 안 들어올 때

```bash
ss -ulnp | grep 1455                       # 누가 14550~14553 을 쥐었나
journalctl --user -u shade-live -n 30
journalctl --user -u shadex-link -n 30
```

| 증상 | 본다 |
|---|---|
| USB 없음 | `shade-bridge` 가 떠 있나, `pc_bridge.sh` 의 `TARGETS` 에 `127.0.0.1:14551` 이 있나 |
| LTE 없음 | Pi5(`shade01`)가 Tailscale 에 보이나, Pi5 `shade-bridge` 가 떠 있나, `shadex-link` 가 떠 있나 (14553 으로 넘긴다) |
| ELRS 없음 | 백팩 AP(10.0.0.1)에 붙었나, `shadex-link` 가 떠 있나 |
| 웹만 끊김 | `systemctl --user status shade-livepush` — 앱 「공유」가 꺼져 있으면 정상 |

## 기록

arm 하면 `logs/live/<시각>_KST_<경로>.tlog` 를 경로마다 따로 열고, disarm 10초 뒤 닫는다.
경로는 `USB`/`LTE`/`ELRS` (옛 파일은 `_FC` — USB·LTE 를 한 파일에 적었다, 목록·재생은 된다).
🔴 USB 는 블랙박스에 안 적는다 (2026-11-08, 지상 작업). 블랙박스는 LTE·ELRS 둘이다.
LTE·ELRS 는 블랙박스라 ARM 중에 적었으면 GPS·크기와 상관없이 전부 남긴다. 1초마다 디스크에 쓰고, SIGTERM(서비스 재시작)에도 닫고 판정한다.
지운 것은 `journalctl --user -u shade-live` 에 `기록 버림 ... (이유)` 로 남는다. 30일 지나면 지워진다.

## 고쳤으면

| 무엇 | 어떻게 |
|---|---|
| 화면(DOM) | `http://localhost:4400/_selftest.html` |
| 서버(경로 중재·기록·소켓) | `.venv/bin/python web/live/_selftest.py` |

둘 다 FAIL 0 이어야 배포한다.
