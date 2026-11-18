# PC 접속 — Tailscale

SHADE01 을 다루는 PC 들. **전부 Tailscale 주소로 붙는다** — 집/학교 어디에 있든 같은 주소다.
공인 IP·포트포워딩 없다. 공개키 인증이고 비밀번호는 안 받는다.

## 주소

| 호스트 | Tailscale | SSH | 리포 | 비고 |
|---|---|---|---|---|
| `rim3` | 100.117.47.105 | `ssh rim3@100.117.47.105` | `~/SHADE01` | **비행 지상국** — FC USB 직결 + ELRS 백팩 + Pi5 LTE 링크를 모두 받는 유일한 PC (FC 값 쓰기·미션 업로드·하트비트도 이 PC 의 앱만). MagicDNS 이름 `rim3` 도 같다 |
| `shade01` | 100.113.82.108 | `ssh shade01@100.113.82.108` | `~/SHADE01` | **기체 탑재 Pi5** — FC GPS2 UART·LTE 링크·카메라·웹 중계. ku·gram·sw 앱의 백엔드. [`pi/`](../pi/README.md) |
| `ku-dgs1` | 100.99.120.110 | `ssh ku@100.99.120.110` | `~/SHADE01` | 유선뿐 |
| `gram` | 100.99.245.29 | `ssh dsa@100.99.245.29` | `~/SHADE01` | 들고 나가는 노트북 — 꺼져 있거나 절전이면 안 붙는다 |
| `central` | 100.87.138.109 | `ssh central@central` | — | BEWE 운영 서버. **Tailscale 피어 릴레이** (Pi5 LTE ↔ rim3, UDP 40000) — [`relay/`](relay/README.md) |
| `sw` | 100.118.253.39 | `ssh sw@100.118.253.39` | `~/SHADE01` | SHADEX 앱 PC (Pi5 백엔드로 붙는다, 뷰어) |
| `ku-labserver` | 100.86.239.31 | `ssh ku@100.86.239.31` | — | 웹(shade01.shade-signals.com)·**로그 정본** `~/shade01-data/logs/` |
| `rim` | 100.107.83.47 | `ssh rim@100.107.83.47` | `~/SHADE01` | 🟡 **수동 갱신 전용** — 원격 push·scp·ssh 조작 안 함, 그 PC 에서 `git pull` |

⚠️ **사용자명이 호스트마다 다르다.** 다른 이름으로 붙으면 `Permission denied` 다.

## SSH 도달 매트릭스 (2026-09-06 실측)

세로가 출발지, 가로가 목적지.

| ↓에서 →로 | ku | rim3 | rim | labserver | gram |
|---|---|---|---|---|---|
| **ku** | — | ✅ | ✅ | ✅ | ✅ |
| **rim3** | ✅ | — | ✅ | ✅ | ✅ |
| **gram** | ✅ | ✅ | ✅ | ✅ | — |
| **labserver** | ✅ | ✅ | ✅ | — | ✅ |
| **rim** | ❌ | ❌ | — | ✅ | ❌ |

### `rim` 은 다른 tailnet 이다

`rim` 은 `yyrrm@` tailnet 에 있어 거기서 보이는 것은 공유된 `ku-labserver` 하나뿐이다 — 키로는 못 푼다.
rim 쪽 tailnet 의 `rim3`(`100.105.212.78`)은 **우리 rim3 이 아니다.**

## 키 등록

```bash
# 받는 쪽 PC 에서
mkdir -p ~/.ssh && chmod 700 ~/.ssh
cat >> ~/.ssh/authorized_keys <<'KEY'
<보내는 쪽의 ~/.ssh/id_ed25519.pub 한 줄>
KEY
chmod 600 ~/.ssh/authorized_keys
```

각 PC 공개키 (2026-09-06):

| PC | 공개키 |
|---|---|
| ku | `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOPMFV3mXT+XCFN7Mlxfk4te1NP1/d3ammlzhIGDz/IR ku@ku` |
| rim3 | `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAHrVD8K7BonvmxjBtCeSrALGUehIIQwh/zr2uWoS3hq rim3@bewe` |
| gram | `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBqX9y81HzHHQ+hjhUN/ja1kGTmuQFj4KRn7KvOll3fU dsa@gram` |
| rim | `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFcgpqpYFL0RdAB6/0oNZFgqgxfsQWzbnGgpEtHGkM5s` |
| labserver | `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHD+Bu61aJCl/roKRazmvaPYHX18XtzccwsjbWia9c55 labserver-love-sync` |

`known_hosts` 는 이미 검증된 PC(ku)의 항목을 옮긴다 — `ssh-keyscan` 으로 무작정 받지 않는다.

## git

원본은 `github.com/6K5EUQ/SHADE01` 하나다. 각 PC 의 `origin` 이 그것만 가리켜야 한다:

```bash
git remote -v      # origin  …6K5EUQ/SHADE01.git 만 나와야 한다
```

### rim3 push 해결 — SSH 키로 (2026-09-06)

rim3 은 SSH(`git@github.com:6K5EUQ/SHADE01.git`)로 push 한다 (HTTPS 는 `gh` 자격증명이 `yyrrm` 이라 403). 공개키는 **`6K5EUQ` 계정**에 등록돼 있어야 한다 —
`ssh -T git@github.com` 의 인사말에 계정 이름이 찍힌다.

⚠️ **`web/tools/hosts.conf` 는 gitignore 라 git 으로 안 따라간다.** 새 PC 에서 sync 를 돌리려면 손으로 만든다
([예시](../web/tools/hosts.conf.example)). rim3 은 `FC_HOST="rim3@rim3"` 로 자기를 가리킨다.

## PC 별 하드웨어

| | WiFi 라디오 | ELRS 백팩 링크 |
|---|---|---|
| `rim3` | `wlo1` | ✅ |
| `gram` | `wlp0s20f3` | ✅ |
| `ku-dgs1` | 없음 (유선 `enp3s0`) | ❌ 동글 필요 |
| `rim` | 없음 (유선) | ❌ 동글 필요 |

## 살아있는지 확인

```bash
tailscale status                  # 전체 목록 + offline 여부
ping -c1 100.99.120.110
```

`offline, last seen ...` 이면 **그 PC 가 꺼진 것**이다. Tailscale 주소는 껐다 켜도 안 바뀐다.

## 로그

**로그 정본은 랩서버다** (`ku@100.86.239.31:~/shade01-data/logs/`). PC 의 `logs/` 는 작업 사본이다.

```bash
scp 'ku@100.86.239.31:~/shade01-data/logs/*<날짜>*.ulg' logs/
```

분석 venv·로그 규칙은 [PARSING.md](../PARSING.md).

## 인터넷이 막힌 PC 에 설치하기

### git — Tailscale 로 직접 밀어넣기

```bash
git push ssh://ku@100.99.120.110/home/ku/SHADE01 main:refs/heads/from-gram
ssh ku@100.99.120.110 'cd ~/SHADE01 && git merge --ff-only from-gram && git branch -d from-gram'
```

⚠️ 체크아웃된 브랜치(`main`)로 직접 push 하면 거부된다. 임시 브랜치로 받아 병합한다.

### pip — 휠을 미리 받아 옮기기

받는 PC 와 Python 버전이 같아야 한다 (`ku` 는 3.12.3 → `cp312` 휠).

```bash
# 인터넷 되는 PC 에서
.venv/bin/pip download -d /tmp/wheels pyulog numpy pymavlink pyserial
scp /tmp/wheels/*.whl ku@100.99.120.110:/tmp/shade-wheels/

# 받는 PC 에서 — 새 venv 는 pip 이 없으므로 get-pip 으로 넣는다
cd ~/SHADE01
python3 -m venv --without-pip .venv
.venv/bin/python /tmp/shade-wheels/get-pip.py -q    # 휠과 함께 옮겨 둔 get-pip.py
.venv/bin/pip install --no-index --find-links /tmp/shade-wheels pyulog numpy pymavlink pyserial
```
