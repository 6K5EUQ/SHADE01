# 비행 로그를 웹에 올리기 — 절차

비행이 끝나면 **한 줄**이다.

```bash
./shade01 sync
```

FC 에 있는데 랩서버에 없는 로그를 받아 **번호를 붙여** 올리고, **야외 비행이
아니면 랩서버에서 지운다.** 그 한 번에 일곱 단계가 다 돈다.

> 이 문서는 [`skills/shade01-sync`](skills/shade01-sync/SKILL.md) 의 정본이다.
> `./qgc sync` 는 같은 것을 가리키는 옛 이름이다 — 둘 다 동작한다.

---

## 무엇이 도는가

| # | 단계 | 하는 일 |
|---|---|---|
| 1 | **브리지 정지** | 포트가 실제로 빌 때까지 기다린다. **어떻게 끝나든 복구된다** |
| 2 | **대조** | FC 의 로그 전부 ↔ 랩서버 보유분 + 삭제 기록. **집합 차이**다 |
| 3 | **받기** | 없는 것만. 1MB 미만은 받지도 않는다 |
| 4 | **회수** | rim3 → 이 PC 의 `logs/`. 직후 온전성 검사 |
| 5 | **업로드** | 랩서버 `~/shade01-data/logs/` (`rsync --ignore-existing`) |
| 6 | **판정·삭제** | **랩서버 안에서** 야외 비행인지 보고, 아니면 지우고 기록에 남긴다 |
| 7 | **번호 부여** | 살아남은 것에만 `log_<번호>_<KST>.ulg` |

🔴 **판정이 먼저, 번호가 나중.** 지울 것에 번호를 붙일 이유가 없다.

🔴 **브리지는 3·4단계가 끝나면 바로 되살린다.** `trap` 이 `EXIT INT TERM HUP PIPE` 를
잡아 Ctrl-C 로 끊거나 중간에 실패해도 복구가 돈다. 그동안 웹 트래커는 끊긴다.

---

## 도구 지도

| 파일 | 하는 일 | 어디서 도나 |
|---|---|---|
| [`shade01`](shade01) | 진입점 (`./qgc` 도 같은 것) | 이 PC |
| [`tools/flightsync/flightsync`](tools/flightsync/flightsync) | 7단계 전체를 몬다 | 이 PC |
| [`tools/flightsync/since.py`](tools/flightsync/since.py) | FC ↔ 랩서버 대조 (크기+시각) | 이 PC |
| [`tools/flightsync/renumber.py`](tools/flightsync/renumber.py) | 번호 부여 · 중복 삭제 | **랩서버** |
| [`web/tools/uploadable.py`](web/tools/uploadable.py) | 야외 판정 | **랩서버** |
| [`tools/qgclog/fcfetch.py`](tools/qgclog/fcfetch.py) | MAVFTP 목록·다운로드 | **rim3** |
| [`tools/qgclog/fcvote.py`](tools/qgclog/fcvote.py) | 다수결 복원 (`--verify`) | **rim3** |
| [`tools/qgclog/fclist.py`](tools/qgclog/fclist.py) | FC 엔트리 번호 조회 | **rim3** |
| [`tools/qgclog/logcheck.py`](tools/qgclog/logcheck.py) | 받은 직후 온전성 검사 | 이 PC |

## 쓰는 법

```bash
./shade01 sync                 # 이게 전부다
./shade01 sync --dry           # 무엇을 할지 보여주기만
./shade01 sync --verify        # 5회씩 받아 바이트 다수결로 복원 (느리지만 정확)
./shade01 sync --verify=7      # 더 확실하게
./shade01 sync --min-size=0.5  # 짧은 비행을 놓친 것 같을 때
./shade01 sync --keep-ground   # 지상 시험도 남긴다
./shade01 sync --no-tlog       # 실시간 기록(.tlog) 업로드를 건너뛴다
./shade01 sync --all           # 삭제·판정 기록을 무시하고 FC·랩서버 전체를 다시 본다
```

### 출력 읽는 법

| 줄 | 뜻 |
|---|---|
| `랩서버에 없는 것 N개` | 대조 결과. 0 이면 새 비행이 없다 |
| `⚠️ … 문턱에 가깝다` | **읽어라.** 짧은 비행을 놓쳤을 수 있는 유일한 경로다 |
| `🔴 … 핵심 토픽 N개 없음` | 전송 손상. `--verify` 로 다시 받아라 |
| `→ log_246_…` | 번호가 붙었다 |
| `− … ground` | 야외 비행이 아니라 랩서버에서 지웠다 |
| `✅ 브리지 복구` | **이 줄이 없으면 웹 트래커가 끊긴 채다** |

---

## 판정 기준

### 크기 문턱 — 1.0MB

FC 는 한 연결에 파일 하나만 내주고(`OpenFileRO failed, no sessions available`),
시리얼 포트도 하나뿐이라 병렬로 못 받는다. 파일마다 재연결 비용이 크므로
**받는 개수를 줄이는 것만 듣는다.**

2026-09-05 실측: 실비행·호버 **1.17 ~ 22.41 MB**, 지상·즉시 disarm **0.19 ~ 0.95 MB**.
그래서 문턱이 **1.0MB** 다. 건너뛴 것 중 가장 큰 크기를 항상 출력하고, 문턱의 80% 를
넘으면 경고한다. 짧은 비행을 놓친 것 같으면 `--min-size=0.5`.

### 무엇이 올라가는가

**`flight`·`hover`, 그리고 자동 모드 태그(`misn`·`rtl`)가 붙은 것.** 배지는
[`web/extract.py`](web/extract.py) 의 `classify()` 가 정한다 — 목록 배지를 만드는 그 함수다.

| 배지 | 기준 | 올라가나 |
|---|---|---|
| `flight` | 속도 ≥ 3 m/s **또는** 고도 ≥ 10 m | ✅ |
| `hover` | 그 밖에 6초 넘게 뜬 것 | ✅ |
| `ground` | 고도 < 0.5 m, 속도 ≤ 0.5 m/s | ❌ (`--keep-ground` 면 ✅) |
| `abort` | arm 후 **6초 이하** | ❌ |
| `noarm` | arm 안 됨 | ❌ |
| `unknown` | 고도·속도를 못 읽음 | ❌ |
| `indoor` | GPS 가 **3D fix 를 한 번도 못 잡음** | ❌ |
| `unreadable` | 서버가 렌더하지 못함 | ❌ |

안 올려도 **`.ulg` 는 이 PC 와 FC 에 그대로 남아 있다** — `./shade01 log list` 로 본다.

- 판정은 서버가 실제로 도는 경로(`armed_window` → `flight_key` → `decoded_points` →
  `build_track`)를 그대로 태운다. 요약이 멀쩡해도 `build_track()` 에서 터지는 로그가 있다.
- GPS 토픽은 `sensor_gps` 와 `vehicle_gps_position` 둘 다 본다. `fix_type` 의 0~8 밖 값은
  깨진 바이트라 버린다. GPS 토픽이 아예 없는 것은 실내로 치지 않는다 (너무 짧은 로그).

### 판정은 랩서버 안에서 돈다

판정하려면 파일을 읽어야 하고, 서버는 자기가 가진 것을 전부 읽을 수 있다. sync 가
돌기 전에 랩서버 리포에 `git pull` 을 걸어 판정 코드를 맞춘다.

🔴 **`uploadable.py` 의 사유 문자열과 6단계의 `KEEP_BADGES` 대조는 한 쌍이다.** 사유는
`hover+rtl (위성 30 · eph 0.17m)` 꼴이라 괄호 앞까지 자르고 `+` 로 쪼갠 뒤, 조각 중 하나라도
`KEEP_BADGES` 에 있으면 남긴다. 한쪽만 고치면 에러 없이 삭제 목록만 늘어난다.
`classify()`·`outdoor_enough()` 를 고쳤으면 `--all` 로 한 번 돌려라.

---

## "마지막 이후" 가 아니라 "없는 것"

증분을 **시각 cutoff** 로 잡으면 중간의 구멍(업로드 실패·손으로 지운 것)을 못 본다.
그래서 **집합 차이**다: FC 가 가진 것에서 랩서버가 가진 것과 삭제 기록을 뺀다.

FC 이름(`YYYY-MM-DD_HH_MM_SS.ulg`)은 **UTC·로그 시작** 시각, 번호가 붙은 이름
(`log_<n>_YYYY-M-D-H-M-S.ulg`)은 **KST·로그 종료** 시각이다. [`since.py`](tools/flightsync/since.py) 가 전부 **UTC** 로 맞춰 비교하고, 시작·종료 차이를
창(`_MATCH_WINDOW_S`)으로 흡수한다. ⚠️ 창을 넓히면 이웃 로그를 같은 것으로 오인해 새 비행을
안 받는다.

2단계는 랩서버가 가진 가장 최근 로그의 날짜부터의 FC 폴더만 본다 (폴더마다 SSH + MAVLink
핸드셰이크 약 8.7초). FC 폴더는 UTC, 서버 파일명은 KST 라 하루를 빼서 잡는다. 6단계는
이미 판정한 것(`~/shade01-data/judged.txt`)을 건너뛴다. 오래된 폴더의 구멍은 `--all` 로 본다.

### 지운 것은 다시 받지 않는다

6단계가 지운 로그는 랩서버 **`~/shade01-data/pruned.txt`** 에 남는다. 이게 없으면 다음
sync 가 다시 받고 판정이 다시 지운다. `--all` 은 이 기록을 무시한다.

## 로그 번호 — 판정 뒤, 랩서버에서

받은 파일은 `log_<번호>_<KST시각>.ulg` 로 개명된다. 번호는 **FC SD 카드의 로그
일련번호**다. MAVFTP 는 번호를 안 주므로 [`fclist.py`](tools/qgclog/fclist.py) 가
`LOG_REQUEST_LIST` 로 물어 온다 (목록 조회 — FC 상태를 바꾸지 않는다). 짝짓기는
**크기 우선**이고, **크기까지 일치할 때만** 붙인다.

🔴 **2026-10-12 SD 카드 교체로 번호가 다시 시작됐다** (10/13 은 `log_51`~`75`). 그래서
옛 카드의 번호와 겹친다 — 번호만으로 비행을 가리키지 말고 날짜를 같이 적어라.
🔴 **2026-11-04 에 옛 7.5 GiB 카드로 되돌려 또 한 번 겹친다** (32 GiB 카드는 10/12~11/4) — 카드가 바뀔 때마다 번호가 겹칠 수 있다.

- **랩서버에서 붙인다** ([`renumber.py`](tools/flightsync/renumber.py)). 이 PC 에서 붙이면
  서버 이름과 갈라진다.
- 붙이려는 이름이 이미 있으면 같은 비행의 사본이다 — 번호 없는 쪽을 지우고 삭제 기록에 남긴다.
- 번호가 같으면 이름 속 시각이 1~2초 달라도 그대로 둔다.
- 지운 번호는 다시 채우지 않는다 — 번호 사이의 빈칸은 지상 시험이었다는 뜻이다.

---

## 설정

주소는 [`web/tools/hosts.conf`](web/tools/hosts.conf.example) 에 있다
(**gitignore 됨** — PC 별 로컬 설정이다).

```bash
FC_HOST="rim3@rim3"                            # FC 가 USB 로 붙어 있는 PC
FC_VENV="~/.venv-mav/bin/python"               # 그 PC 의 pymavlink
FC_LOGDIR="~/SHADE01/logs"
SERVER="ku@ku-labserver"                       # = ku@100.86.239.31
SERVER_LOGS="/home/ku/shade01-data/logs"       # 정본 보관소
SERVER_VENV="~/shade01-venv/bin/python"        # 랩서버의 pyulog (판정용)
SERVER_REPO="~/SHADE01"
```

**FC 를 다른 PC 로 옮기면 `FC_HOST` 한 줄만 바꾼다.**

### 새 PC 에서 한 번만

FC 쪽 PC 에 pymavlink:

```bash
ssh rim3@rim3
python3 -m venv --without-pip ~/.venv-mav
curl -sS https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
~/.venv-mav/bin/python /tmp/get-pip.py -q
~/.venv-mav/bin/pip install pymavlink pyserial
rm -f /tmp/get-pip.py
```

## 장애 대응

| 증상 | 원인 | 대응 |
|---|---|---|
| `FC 폴더 목록을 못 읽었다 (3회 시도)` | 브리지가 아직 포트를 쥐고 있다 | `ssh $FC_HOST 'fuser -v /dev/ttyACM0'` |
| `✗ <날짜> 목록 조회 실패` 가 **일부 폴더만** | 포트 경합 — 아래 | 다시 돌린다. **그 실행의 개수를 믿지 마라** |
| `TypeError: 'NoneType' …` | pymavlink 2.4.49 간헐 버그 | **재시도가 3회 걸려 있다.** 그래도 실패하면 USB 재연결 |
| 받기 실패가 여럿 | USB 케이블 / FC 재부팅 | 다시 돌리면 받은 것은 건너뛴다 |
| `🔴 … 핵심 토픽 N개 없음` | 전송 손상 | `./shade01 sync --verify` 또는 아래 `fcvote.py` |
| `랩서버에 없는 것 0개` | 새 비행이 없다 | 정상. 판정은 그래도 돈다 |
| `판정을 못 돌렸다` | 랩서버의 venv·리포 문제 | `ssh $SERVER '~/shade01-venv/bin/python -c "import pyulog"'` |
| 서버가 502 | 캐시 굽는 중 | 15회×4초 기다린다. 그래도면 `journalctl -u lab-shade01` |
| `✗ 브리지 복구 실패` | 🔴 **웹 트래커가 끊긴 채다** | `ssh $FC_HOST 'systemctl --user start shade-bridge.service'` |

**되풀이해서 돌려도 안전하다.** 받은 것·올린 것·지운 것 전부 건너뛴다.

⚠️ **출력을 `| head` 로 자르지 마라.** SIGPIPE 로 뒷부분을 못 본다. 길면 파일로 받아라.

### 포트 경합 — `wait_port_free`

`systemctl stop` 이 돌아왔다고 포트가 빈 것이 아니다. 그 틈에 MAVFTP 를 열면
`device reports readiness to read but returned no data` 로 죽고, 최근 폴더(파일이 많아
조회가 긴 쪽)부터 통째로 빠진다 — "새 비행 없음" 으로 잘못 읽게 된다. 그래서 1단계가
포트가 실제로 빌 때까지 1초 간격으로 확인한다 (상한 15초). 넘기면 점유자 PID 를 찍고 진행한다.

---

## 손상 원리 — 전송에서 생긴다

**같은 파일을 다시 받으면 크기는 같고 내용이 다르다.** 카드가 아니라 MAVFTP 전송에서
생긴다 — 매 회차 새 연결로 재면 FC 가 낸 CRC 는 같고, 내려받은 바이트만 갈린다.

- 손상은 **512바이트 블록 단위**다. 한 블록이 통째로 다시 전송돼 다음 블록 자리를 덮는다
  (깨진 구간에 정확히 512바이트 앞의 데이터가 들어 있다). 크기는 안 바뀐다.
- 읽을 때마다 **다른 블록**이 깨진다 → 여러 번 받아 위치별 다수결을 내면 원본이 돌아온다
  (`--verify`, [`fcvote.py`](tools/qgclog/fcvote.py)). 복원본의 CRC 는 FC 가 낸 CRC 와 일치한다.
- 크기 검사로는 못 잡는다. 4단계 직후 [`logcheck.py`](tools/qgclog/logcheck.py) 가 핵심 토픽
  (`actuator_armed`·`vehicle_attitude`·`vehicle_local_position`·`battery_status`·
  `vehicle_imu_status`·`sensor_gps`)과 토픽 수(60개 미만 의심, 정상 81~101)를 본다.
- 구독 섹션 유실·포맷 정의 유실·가짜 FLAGS_BITS·깨진 float 한 샘플은 전부 이 한 블록 오류의 결과다.
- `rsync --ignore-existing` 이 손상본이 서버 정본을 덮지 않게 막는다 — 빼지 마라.
- 🔴 **CRC 만 보지 마라.** 한 연결에서 `CalcFileCRC32` 를 반복 호출하면 PX4 버퍼 재사용 탓에
  값이 흔들린다. 시험은 [`sdverify.py`](tools/qgclog/sdverify.py) 로 매 회차 새 연결 + md5 대조.
- ⚡ **정확한 로그가 필요하면 SD 를 빼서 PC 카드리더로 읽어라.** MAVFTP 를 통째로 우회한다.

한 편만 고칠 때 (전체 재다운로드 없이):

```bash
systemctl --user stop shade-bridge.service    # 포트를 비운다
.venv/bin/python tools/qgclog/fcvote.py \
    /fs/microsd/log/2026-09-11/08_26_41.ulg /tmp/restored.ulg 5
systemctl --user start shade-bridge.service   # 🔴 반드시 되살린다
```

비용은 N 배다 (22MB 는 회당 약 45초). 표차 1 이하 바이트가 많으면 7회로 다시 받아라.

---

## 지켜야 할 것

- ⚠️ **FC 파일명은 UTC.** KST = UTC+9.
- `.ulg` git 제외 · `logs/` 평면 · `pyulog` 직접 호출 금지는 [`PARSING.md`](PARSING.md) 가 정본이다.
