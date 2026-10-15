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

## GCS 하트비트

백엔드가 `127.0.0.1:14561` 로 1 Hz 송신. 창의 alive 가 3초 끊기면 멈춘다 (FC 는 10초 뒤 RTL).
상태: `GET /api/hb`.

## 시험

```
.venv/bin/python -m pytest shadex/backend -q
.venv/bin/python shadex/tools/prefetch_tiles.py --lat 35.1811 --lon 128.5538 --radius-km 2 --zoom 14-19 --dry
```
