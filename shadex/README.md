# SHADEX

SHADE01 데스크톱 지상국. 설계 정본은 [DESIGN.md](DESIGN.md). 셸·백엔드·링크 서비스·미션 편집·업로드까지 쓴다.

## 실행

```
shadex/scripts/shadex-run.sh        # 첫 실행에 npm ci
shadex/scripts/install-desktop.sh   # 앱 메뉴 + 바탕화면 아이콘
```

`git pull` 이 곧 업데이트다 (소스에서 바로 실행).

## 구조

| 경로 | 역할 |
|---|---|
| `app/main.js` | 백엔드를 자식으로 띄우고 `http://127.0.0.1:4500/cockpit?app=1` 창을 연다. 창을 닫으면 백엔드 종료. 시동 중 닫으면 확인창 |
| `app/preload.js` | 1초마다 IPC 로 main 에 창 신호 — `POST /api/alive` 는 `main.js` 가 보낸다 |
| `backend/server.py` | `127.0.0.1:4500` — 정적(`web/public`), 트래커(4400) 프록시, GCS 하트비트, 점검 스트림, 공유, 타일 캐시 |
| `backend/mission.py` | 미션 읽기·검사·업로드·되읽기·`FC_CHANGELOG` 기록·커밋·푸시 |
| `backend/logsync.py` | FC 로그 → 랩서버 (`shadex logs sync`) |
| `link/shadex_link.py` | 링크 서비스 (`shadex-link.service`) — USB·LTE(기체 Pi5)·ELRS 링크와 트래커·백엔드·QGC 를 잇는다 |
| `cli/shadex.py` | CLI (`shadex …`) |
| `tools/prefetch_tiles.py` | 비행장 타일 미리 저장 |

## CLI

```
shadex/scripts/install-cli.sh       # ~/.local/bin/shadex 링크
```

모든 명령은 백엔드(`127.0.0.1:4500`, `SHADEX_URL`)를 거친다. 앱이 떠 있으면 그 백엔드를, 없으면 그 명령 동안만 임시 백엔드를 띄운다
(alive 를 안 보내므로 지상국 하트비트 없음). 모든 명령에 `--json`.

| 명령 | 하는 일 |
|---|---|
| `shadex status [-w [초]]` | 링크·시동·비행모드·배터리·GPS·고도·속도·미션 진행·하트비트·공유 |
| `shadex link [auto\|usb\|lte\|wifi]` | 링크 보기·선택 (`wifi` = ELRS). 자동은 USB → LTE → ELRS |
| `shadex share [on\|off]` | 웹 실시간 공유 |
| `shadex mission read [--out 파일.plan]` | FC 미션 표 |
| `shadex mission list` · `show <이름>` · `check <파일\|이름>` | `missions/` 목록·보기·검사 |
| `shadex mission upload <파일\|이름> [--yes]` | 검사 → 확인(y/N) → 업로드 → 되읽기·커밋·푸시. 시동 중이면 거부 |
| `shadex mission save <이름> <파일.plan>` | `missions/` 에 번호 붙여 저장 |
| `shadex check [-t 초]` | 비행 전 점검. 종료코드 0 GO · 1 NO-GO · 2 확인 필요 |
| `shadex logs` | 로그 목록 |
| `shadex logs sync [--dry]` | FC 로그 → 랩서버 (없는 것만 받아 올리고 야외 판정·번호 부여). 시동 중이면 거부 |
| `shadex tiles prefetch [--lat --lon --radius-km --zoom]` | 비행장 타일 미리 저장 |
| `shadex run` | 창 없는 앱 — 백엔드를 띄우고 1초마다 alive. 시동 중 Ctrl-C 는 한 번 더 확인 |

이름은 `02-hover-test` · `02` · `hover-test` 모두 된다.

## GCS 하트비트

rim3 앱만 보낸다. 창의 alive 가 3초 끊기면 멈춘다 (FC 는 10초 뒤 RTL). 상태: `GET /api/hb`.
정본은 [DESIGN.md 하트비트](DESIGN.md#하트비트).

지키는 것 (2026-11-18):
- **콕핏 신호가 근거다** — 콕핏이 끝까지 떠서 1초마다 내는 신호가 없으면 alive 도 없다(깨진 화면은 하트비트를 안 낸다).
- **멈춘 화면은 앱이 바로 다시 띄운다** — 신호가 3초(새로 뜬 화면은 10초) 끊기면, 20초에 한 번까지. RTL(약 13초) 전에 돌아오게.
- **화면 파일은 앱을 켤 때 것만** — 비행 중 다시 떠도 `git pull`·편집 중 파일이 안 섞인다. 새 화면은 앱을 다시 켜야 반영.
  🔴 그래도 백엔드가 죽어 다시 뜰 땐 디스크의 코드를 읽는다 — **비행 중 rim3 에서 `git pull` 하지 마라.**
- **종료 신호(SIGTERM·SIGINT·SIGHUP)는 창 닫기와 같은 확인을 지난다.** 백엔드는 SIGTERM 을 무시하고 앱이 stdin 을 닫아 내린다. `kill -9` 는 못 막는다.
- **기록은 `~/.cache/shadex/app.log`** (앱·백엔드 함께, 20 MB 넘으면 `.1`) — 화면 잠금 뒤 출력 파이프가 끊겨도 앱이 안 멈춘다.

## ku·gram·sw 원격 앱

같은 앱을 ku·gram·sw 에서 켜면 원격(remote)으로 돈다 — 호스트 이름이 `rim3` 가 아니면 원격 (`SHADEX_ROLE` 로 덮는다).
화면은 rim3 앱과 같고, `/api/*` 는 **기체 Pi5 백엔드**의 Tailscale 입구(`100.113.82.108:4500`, `SHADEX_MASTER`)로 넘긴다.
🔴 **FC 미션 읽기·업로드·FC 값 쓰기는 rim3 앱만** (2026-11-08) — Pi5 백엔드가 `SHADEX_FC_CONTROL=0` 으로 거절하고(403), 원격 앱엔 그 버튼이 없다.
저장된 미션 보기·편집·검사, 공유, 점검, 로그 올리기, 캠은 된다. 캠은 한 번에 한 PC — 먼저 켠 PC 가 끌 때까지 다른 PC 는 「사용 중」.

**녹화 영상은 재생한 PC 의 `~/Videos/shade01/` 에 남는다** (2026-11-18) — 처음 재생할 때 Pi5 에서 받아 두고 지우지 않는다(디스크는 직접 관리). 예전 자리 `~/.cache/shadex/camrec/` 의 것은 앱을 켤 때 옮긴다. Pi5 원본은 30일 뒤 지워진다.

- 입구는 `SHADEX_PEERS`(기본 ku-dgs1·rim3·gram·sw) 주소만 받고, `alive`(하트비트)·정적 파일·브라우저 요청은 거부한다.
- 원격 앱은 켜져 있는 동안에만 묻는다: 실시간 상태 초당 2번(gzip ~1 KB), 상태 칸 2초. 창이 가려지면 묻지 않는다.
- 지도 타일은 그 PC 가 받고, 로그 목록·재생은 웹(랩서버)에서 받는다 — Pi5 LTE 업링크를 쓰지 않는다.
- 설치: `git pull` 후 `shadex/scripts/install-desktop.sh` (첫 실행에 npm ci).

## 디버깅 (다른 PC 에서 앱 창 보기)

앱은 원격 디버깅을 `127.0.0.1:9222` (rim3 루프백)에만 연다. gram 등에서:

```
ssh -N -L 9222:127.0.0.1:9222 rim3@rim3
```

크롬 `chrome://inspect` → Configure 에 `localhost:9222` → 「SHADE01」 아래 inspect. 실제 앱 창의 화면·콘솔·네트워크가 보인다.
🔴 DevTools 는 앱 창 그대로라 버튼·콘솔 명령이 실기에 간다 (미션 업로드 등). 보기·디버깅만 한다.

## 시험

```
.venv/bin/python -m pytest shadex/backend -q
.venv/bin/python -m pytest shadex/cli -q
.venv/bin/python shadex/tools/prefetch_tiles.py --lat 35.1811 --lon 128.5538 --radius-km 2 --zoom 14-19 --dry
```
