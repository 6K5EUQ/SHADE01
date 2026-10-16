# SHADEX

SHADE01 데스크톱 지상국. 설계 정본은 [DESIGN.md](DESIGN.md). 현재 P1 (셸 + 로컬 백엔드).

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
| `app/preload.js` | 1초마다 `POST /api/alive` |
| `backend/server.py` | `127.0.0.1:4500` — 정적(`web/public`), 트래커(4400) 프록시, GCS 하트비트, 점검 스트림, 중계, 타일 캐시 |
| `tools/prefetch_tiles.py` | 비행장 타일 미리 저장 |

## CLI

```
shadex/scripts/install-cli.sh       # ~/.local/bin/shadex 링크
```

모든 명령은 백엔드(`127.0.0.1:4500`, `SHADEX_URL`)를 거친다. 앱이 떠 있으면 그 백엔드를, 없으면 그 명령 동안만 임시 백엔드를 띄운다
(alive 를 안 보내므로 지상국 하트비트 없음). role 은 `/api/role`, 없으면 `SHADEX_ROLE`. 모든 명령에 `--json`.

| 명령 | 하는 일 |
|---|---|
| `shadex status [-w [초]]` | 링크·시동·비행모드·배터리·GPS·고도·속도·미션 진행·하트비트·공유·중계 |
| `shadex link [auto\|usb\|wifi]` | 링크 보기·선택 (`wifi` = ELRS) |
| `shadex share [on\|off]` · `shadex relay [on\|off]` | 외부 공유 · 웹 중계 |
| `shadex mission read [--out 파일.plan]` | FC 미션 표 |
| `shadex mission list` · `show <이름>` · `check <파일\|이름>` | `missions/` 목록·보기·검사 |
| `shadex mission upload <파일\|이름> [--yes]` | 검사 → 확인(y/N) → 업로드 → 되읽기·커밋·푸시. 시동 중이면 거부 |
| `shadex mission save <이름> <파일.plan>` | `missions/` 에 번호 붙여 저장 |
| `shadex check [-t 초]` | 비행 전 점검. 종료코드 0 GO · 1 NO-GO · 2 확인 필요 |
| `shadex logs` | 로그 목록 |
| `shadex tiles prefetch [--lat --lon --radius-km --zoom]` | 비행장 타일 미리 저장 |
| `shadex run [--viewer]` | 창 없는 앱 — 백엔드(viewer 면 보기 트래커도)를 띄우고 master 면 1초마다 alive. 시동 중 Ctrl-C 는 한 번 더 확인 |

이름은 `02-hover-test` · `02` · `hover-test` 모두 된다. viewer 에서 쓰기 명령은 「보기 전용」 으로 거절된다.

## GCS 하트비트

백엔드가 `127.0.0.1:14561` 로 1 Hz 송신. 창의 alive 가 3초 끊기면 멈춘다 (FC 는 10초 뒤 RTL).
상태: `GET /api/hb`.

## 시험

```
.venv/bin/python -m pytest shadex/backend -q
.venv/bin/python -m pytest shadex/cli -q
.venv/bin/python shadex/tools/prefetch_tiles.py --lat 35.1811 --lon 128.5538 --radius-km 2 --zoom 14-19 --dry
```
