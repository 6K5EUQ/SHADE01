---
name: shade01-sync
description: 비행이 끝난 뒤 한 줄로 FC 로그를 웹에 올린다. "qgc sync" 로 그날 실제로 뜬 비행만 FC 에서 받아 shade01.shade-signals.com 에 등록한다. 지상 시험·즉시 disarm·실내·읽기 실패는 받지도 올리지도 않는다. 비행 후 정리, "로그 올려줘", "오늘 비행 웹에 등록" 에 쓴다. 지나간 .ulg 분석은 shade01-log, 실시간 화면은 shade01-live, 비행 전 점검은 shade01-test 쪽이다.
---

# shade01-sync — 비행 로그를 랩서버에 올린다

비행이 끝나면 **한 줄**이다.

```bash
./shade01 sync
```

**이 스킬은 SHADE01 리포가 정본이다** (`skills/shade01-sync/SKILL.md`).
`~/.claude/skills/shade01-sync` 는 그쪽을 가리키는 심볼릭이다 — 사본을 만들지 마라.

근거·실측치 전문은 **[`FLIGHT-SYNC.md`](../../FLIGHT-SYNC.md)** 에 있다.
파싱·읽기 실패를 만나면 **[`PARSING.md`](../../PARSING.md)** 가 정본이다 —
🔴 **고치기 전에 그 문서의 §1 진단 순서를 밟아라.** 파일부터 의심하면 헛다리를 짚는다.

```
<SHADE01>/shade01                       진입점 (./qgc 도 같은 것)
<SHADE01>/tools/flightsync/flightsync   본체 (bash)
<SHADE01>/tools/flightsync/since.py     FC ↔ 랩서버 대조
<SHADE01>/tools/flightsync/renumber.py  번호 부여 · 중복 삭제 (랩서버에서 돈다)
<SHADE01>/web/tools/uploadable.py       야외 판정 (랩서버에서 돈다)
<SHADE01>/web/tools/hosts.conf          주소 (gitignore 됨)
```

## 사용자가 뭘 말하면 이걸 쓰나

"비행 로그 올려줘" / "오늘 비행 웹에 등록" / "shade01 에 반영" /
"로그 받아서 올려" / "비행 끝났어 정리해줘"

지나간 로그 **분석**은 `shade01-log`. 지금 날고 있는 것을 **보는** 것은 `shade01-live`.
비행 **전** "날려도 되나" 는 `shade01-test` (`./shade01 test`).

## 한 줄이 하는 일 (7단계)

| # | 단계 | |
|---|---|---|
| 1 | 브리지 정지 | `shade-bridge` 를 멈춘다 — 끝나면 어떻게 끝나든 되살린다 |
| 2 | **대조** | FC 전체 ↔ 랩서버 보유 + 삭제 기록 (**집합 차이**) |
| 3 | 받기 | 없는 것만. 1MB 미만은 받지도 않는다 |
| 4 | 회수 + **온전성 검사** | rim3 → 이 PC. 받은 `.ulg` 를 파싱해 핵심 토픽이 있는지 본다 |
| 5 | 업로드 | 랩서버 `~/shade01-data/logs/` |
| 6 | **판정·삭제** | **랩서버 안에서** 돈다. 야외 비행이 아니면 지우고 기록 |
| 5b | **`.tlog`** | 실시간 기록(`logs/live/*.tlog`)을 랩서버 `logs/live/` 로. 야외 ARM·링크별 크기 문턱(ELRS 50KB·USB 1MB)을 이미 넘긴 것만 남아 있어 다시 판정하지 않는다. `--no-tlog` 으로 끈다 |
| 7 | **번호** | 랩서버에서 `log_<번호>_<KST>.ulg`. 🔴 **판정 뒤**다 — 남을 것이 정해진 다음에 번호를 준다 |

## 그냥 올려 달라고 하면

```bash
./shade01 sync
```

인자가 필요 없다. 날짜도, 옵션도. 끝나면 마지막 줄을 그대로 전한다.

## 출력 읽는 법

| 줄 | 뜻 |
|---|---|
| `랩서버에 없는 것 N개` | 대조 결과. 0 이면 새 비행이 없다 — **단 `✗ … 목록 조회 실패` 가 없을 때만** |
| `✗ … 목록 조회 실패` | 🔴 **위 숫자를 믿지 마라.** 못 읽은 폴더는 세지도 못했다. 다시 돌려라 |
| `⚠️ … 문턱에 가깝다` | **사용자에게 전해라.** 짧은 비행을 놓쳤을 수 있다 |
| `→ log_246_…` | FC 비행 번호가 붙었다 |
| `− … ground` / `abort` / `indoor` | 야외가 아니라 랩서버에서 지웠다. 정상 |
| `✅ 브리지 복구` | **이 줄이 없으면 사용자에게 알려라** |
| `🔴 <파일> 핵심 토픽 N개 없음` | 🔴 **전송 중 깨졌다. 그 파일만 다시 받아라** — 아래 절 |

## 옵션 — 놓친 것 같을 때만

```bash
./shade01 sync --dry           # 무엇을 할지 보여주기만
./shade01 sync --verify[=N]    # N회씩 받아 바이트 다수결 (기본 5, 시간 N배)
./shade01 sync --min-size=0.5  # 짧은 비행이 빠진 것 같을 때 (기본 1.0 MB)
./shade01 sync --keep-ground   # 지상 시험도 남긴다
./shade01 sync --all           # 삭제·판정 기록을 무시하고 FC·랩서버 전체를 다시 본다
./shade01 sync --no-tlog       # 실시간 기록(.tlog) 업로드를 건너뛴다
```

기본은 **최근 것만** 본다 — 서버 최신 날짜 이후 FC 폴더, `judged.txt` 에 없는 로그만 (실측 36초, `--all` 은 130초+).

⚠️ **`--all` 을 습관적으로 붙이지 마라.** 판정에서 지운 것을 전부 다시 받아 다시 지운다. 쓸 때:

- `classify()`·`outdoor_enough()` 등 **판정 기준을 바꿨을 때** — 안 그러면 옛 판정이 영영 갱신되지 않는다
- 오래된 폴더에 구멍이 의심될 때 (업로드 실패·손으로 지움)

⚠️ **`--keep-ground` 는 사용자가 "지상 것도 올려" 라고 할 때만.** 목록이 회색 줄로 덮인다.

문턱을 낮추면 받는 개수가 늘어 **느려진다** — 파일당 재연결이 7.7초다.
`0.5` 아래로는 내리지 마라. 그 아래는 arm 도 못 한 로그다.

## 🔴 항상 남길 파일은 `always-keep.txt` 에 적어라

랩서버 `~/shade01-data/always-keep.txt` 에 이름을 한 줄씩 적으면 **판정을 아예
건너뛰고 절대 안 지운다.** **FC 에서 온 것이 아닌 로그(`REF_*` 등)는 반드시 여기 넣어라** —
sync 가 다시 받아올 수 없어 한 번 지우면 복구가 안 된다.

## 🔴 지운 번호는 다시 채우지 않는다

6단계가 지운 로그는 랩서버의 `~/shade01-data/pruned.txt` 에 남는다. 그래야
다음 sync 가 다시 받아오지 않는다 — 안 그러면 받기·지우기가 무한 반복이다.

**번호에 구멍이 나는 것은 정상이다.** `log_243` 다음이 `log_246` 이면 그 사이가
지상 시험이었다는 뜻이다. 번호는 FC 가 매기는 것이라 메울 수도 없다.

## 🔴 지켜야 할 것

**출력을 `| head` 로 자르지 마라.** SIGPIPE 로 뒷부분을 못 본다. 길면 파일로 받아라.

**브리지 복구를 확인하고 보고하라.** `trap` 이 `EXIT INT TERM HUP PIPE` 를 잡아
Ctrl-C 나 실패에도 돌지만, ssh 자체가 끊기면 못 돈다. 출력에 `✅ 브리지 복구` 가 없으면
**USB 경로(트래커·SHADEX 앱)가 끊긴 채 남아 있다.** 복구 (rim3 에서):

```bash
systemctl --user start shade-bridge.service
```

**FC 를 만지는 작업이다.** 다만 **읽기 전용**이다 — MAVFTP 로 파일만 읽고
`PARAM_SET` 을 보내지 않는다. 그래서 `FC_CHANGELOG.md` 에 적을 것이 없다.

**되풀이해서 돌려도 안전하다.** 받은 파일·올린 파일은 건너뛴다.

## 왜 크기로 거르나

🔴 **FC 는 한 연결에 파일 하나만 내준다** (`OpenFileRO failed, no sessions available`).
시리얼 포트도 하나뿐이라 **병렬화는 불가능하다.** 파일당 재연결 **7.7초**가 총시간의 72% 라,
받는 개수를 줄이는 것만 남는다. 1MB 게이트로 **49개 → 10개, 562초 → ~208초**.
실비행·호버는 1.17MB 이상이고 지상·abort 는 0.95MB 이하였다 (실측).
근거 전문은 [FLIGHT-SYNC.md](../../FLIGHT-SYNC.md).

## 무엇이 올라가는가

`flight`(속도 ≥3 m/s 또는 고도 ≥10 m)와 `hover`(6초 넘게 뜬 것),
그리고 **자동 모드 태그(`misn`·`rtl`)가 붙은 것**. 태그는 주 배지와 나란히 붙는다:

```
호버 + RTL              호버 중 RTL 로 복귀
지상 + 미션 + RTL       미션을 걸었으나 못 뜨고 RTL
실비행 + 미션 + RTL     미션 비행 후 복귀
```

- `misn` — `AUTO_MISSION` 진입, 또는 진입이 **거부된** 흔적(`Switching to Mission
  is currently not available` 등). 모드가 안 바뀐 시도도 잡는다
- `rtl` — `AUTO_RTL` 로 복귀

**태그가 있으면 배지가 `ground` 여도 올린다** — 못 뜬 미션 시도도 증거로 남긴다.

⚠️ **야외에서만 인정한다.** 위성 15기 이상 · eph 1.0m 이하를 추가로 요구한다
(`uploadable.outdoor_enough`). 창가 실내는 fix 3 이 잡혀 `gps_verdict()` 만으로는
안 걸린다.

⚠️ **크기 문턱(3단계)은 이것과 무관하다.** 받기 전에 걸리므로 내용을 모른다.
작은 미션 로그를 가져오려면 **`./shade01 sync --min-size=0.5`** 로 받아라.

`ground`·`abort`·`noarm`·`unknown`·`indoor`·`unreadable` 은 안 올린다
(자동 모드 태그가 없을 때). 안 올려도 **`.ulg` 는 이 PC 와 FC 에 그대로 있다** —
`./qgc log list` 로 본다.

배지는 `web/extract.py` 의 `classify()` 가 정한다. **여기서 기준을 새로 세우지
마라** — 목록 배지와 갈리면 "목록엔 abort 인데 올라와 있는" 어긋남이 생긴다.

## 설정을 바꿔야 할 때

FC 를 다른 PC 로 옮겼으면 `web/tools/hosts.conf` 의 `FC_HOST` 한 줄만 바꾼다.

🔴 **`hosts.conf` 는 gitignore 돼 있다. 주소를 커밋하지 마라** — 리포가 public 이다.

## 장애

| 증상 | 대응 |
|---|---|
| `HEARTBEAT 없음` | 브리지가 포트를 쥐고 있다. `ssh $FC_HOST 'fuser -v /dev/ttyACM0'` |
| 받기 실패 여럿 | USB 케이블·FC 재부팅. 다시 돌리면 받은 것은 건너뛴다 |
| `올릴 비행이 없다` | 전부 지상 시험이었다. 아니면 `--min-size=0.5` |
| 서버 502 | 캐시 굽는 중. 12회×5초 기다린다 |
| `설정이 없다` | `cp web/tools/hosts.conf.example web/tools/hosts.conf` 후 채운다 |
| `FC 목록을 못 읽었다` | **로그가 없는 것과 다르다.** 폴더마다 3회 시도한 뒤의 실패다. 브리지·USB 확인 후 재실행 |
| `✗ <날짜> 목록 조회 실패` 가 **일부 폴더만** | 아래 절 |

### ✗ 일부 폴더만 조회 실패 — 그 결과를 믿지 마라

🔴 **이 줄이 하나라도 있으면 `랩서버에 없는 것 N개` 는 부분집합이다.** 못 읽은
폴더의 비행은 세지도 못했다. 그냥 다시 돌려라 — 멱등이라 안전하다.

브리지와의 포트 경합은 `wait_port_free` 로 막아 두었다. 그래도 나오면 브리지가 아닌
점유자를 의심하라 — `fcfetch.py` 가 로그를 받는 중이거나 QGC 가 잡은 것이다:

```bash
ssh $FC_HOST 'fuser -v /dev/ttyACM0'
```

## 🔴 받은 로그가 깨지면 4단계가 잡는다

**크기만으로는 못 잡는다** — MAVFTP 손상은 바이트 수가 그대로다. 4단계가 받은 것을
파싱해 본다 (`tools/qgclog/logcheck.py`):

| 검사 | 기준 |
|---|---|
| 핵심 토픽 | `actuator_armed` · `vehicle_attitude` · `vehicle_local_position` · `battery_status` · `vehicle_imu_status` · `sensor_gps` |
| 토픽 수 | 60 미만이면 의심 (정상 81~101) |

### 걸렸을 때 — 그 편만 다시 받는다

전체를 `--verify` 로 돌리면 오래 걸린다. **한 편만 고칠 때는 `fcvote.py` 직접:**

```bash
systemctl --user stop shade-bridge.service    # 포트를 비운다
.venv/bin/python tools/qgclog/fcvote.py \
    /fs/microsd/log/<날짜>/<이름>.ulg /tmp/restored.ulg 5
systemctl --user start shade-bridge.service   # 🔴 반드시 되살린다
```

복원본을 로컬·서버 양쪽에 덮어쓰고, 서버는 캐시를 다시 굽는다:

```bash
cp /tmp/restored.ulg logs/<원래이름>.ulg
scp /tmp/restored.ulg ku@ku-labserver:~/shade01-data/logs/<서버이름>.ulg
ssh ku@ku-labserver 'sudo systemctl restart lab-shade01'
```

🔴 **서버 파일을 덮기 전에 백업하라** — `cp <파일> /tmp/<이름>.bak`.

`leave-one-out: 동일` 이 나오면 복원이 안정적이라는 뜻이다.
`표차 1 이하 N개` 경고가 뜨면 그 자리는 확신이 낮다 — 횟수를 7로 올려라.

## ⚠️ 받은 로그는 매번 다르다 — `--verify` 가 고친다

같은 파일을 다시 받으면 **크기는 같고 내용이 다르다.** 손상은 **MAVFTP 전송**에서
생기고 SD 카드는 정상이다 — 원리는 [FLIGHT-SYNC.md](../../FLIGHT-SYNC.md).
정확한 값이 필요하면 `./shade01 sync --verify` (바이트 다수결, 시간 5배).
판정 도구는 `tools/qgclog/sdverify.py` (바이트 대조) — `fccrc.py` 의 CRC 만으로는 카드를 판정하지 마라.

**이미 받은 파일은 다시 받지 마라.** 스크립트가 건너뛰고, 업로드도
`rsync --ignore-existing` 이라 서버 정본을 덮지 않는다.
