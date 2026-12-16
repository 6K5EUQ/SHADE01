#!/usr/bin/env python3
"""FC 로그 → 랩서버. SHADE01 `tools/flightsync/flightsync` 의 규칙을 그대로 옮긴 것이다.

    FC 목록 ↔ 랩서버 대조(집합 차이) → 없는 것만 받기(1MB 미만 제외) → 온전성 검사 →
    랩서버 업로드 → 랩서버에서 야외 판정(지상시험·즉시 disarm·실내·읽기 실패는 지운다) → 번호 부여

근거·실측은 SHADE01 의 FLIGHT-SYNC.md 와 flightsync 주석이 정본이다. 다른 점만 적는다:

- FC 가 USB(또는 Pi5 GPS2 UART)로 붙은 PC(rim3·기체 Pi5)에서 돈다 — FC 도구(fcfetch·fclist)를 ssh 없이 여기서 돌린다.
- 🔴 FC 에는 **읽기만** 한다 (MAVFTP ls·get, LOG_REQUEST_LIST). 쓰기·재부팅 없음.
- 🔴 시리얼 포트는 브리지가 쥐고 있다. 멈췄으면 **어떻게 끝나든** 되살린다 (finally).
- 🔴 서버 주소는 코드에 없다 — 런타임에 `$SHADE01_ROOT/web/tools/hosts.conf` 를 읽는다.
- `.tlog` 업로드·`--verify` 다수결·`--all` 은 옮기지 않았다.
"""
import contextlib
import datetime as dt
import glob
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get('SHADE01_ROOT') or Path(__file__).resolve().parents[2]).expanduser()
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools' / 'access'))
import cf_access  # noqa: E402 — PUBLIC_URL(웹)로 가는 요청에 Cloudflare Access 서비스 토큰 헤더 (토큰이 없으면 그대로)
CONF = ROOT / 'web' / 'tools' / 'hosts.conf'
QGCLOG = ROOT / 'tools' / 'qgclog'
BRIDGE_UNIT = 'shade-bridge.service'
FC_DEV = '/dev/serial/by-id/usb-Auterion*v6C*-if00'   # fcfetch 기본값과 같은 이 기체 FC
# FC 에 붙는 경로, 우선순위 "경로@보레이트,…" ("usb" = 위 by-id). 기체 Pi5 는 "/dev/ttyAMA0@921600,usb" —
# GPS2 UART 로 받고, UART 로 FC 가 안 보일 때만 USB (2026-11-06 사용자 결정).
FC_DEVICES = os.environ.get('SHADEX_FC_DEVICES', 'usb')
# 브리지 서비스를 다루는 명령. rim3 는 user 서비스, Pi5 는 system 서비스라 "sudo -n systemctl".
BRIDGE_CTL = os.environ.get('SHADEX_BRIDGE_CTL', 'systemctl --user').split()
# 브리지 UDP "주소:포트" — 주면 빈 경로가 없을 때 브리지를 세우지 않고 그 너머로 받는다 (링크 유지, Pi5 2026-11-10).
# 브리지는 FTP 응답을 요청한 쪽에만 준다 — LTE 로 rim3 에 가지 않는다.
BRIDGE_UDP = os.environ.get('SHADEX_FC_UDP', '')
VIA_BRIDGE = 'bridge'                 # Transport.only 값 — 브리지 경유
# 기내 녹화 (pi/cam/shadex_cam.py 의 REC_DIR) — 올리기 끝에 랩서버 <데이터>/camrec 로 같이 올린다 (웹 재생)
CAM_REC = Path(os.environ.get('CAM_REC_DIR', str(Path.home() / 'shade-cam' / 'rec')))
REC_PAD_S = 30                        # 로그 시작 전·끝 뒤 이만큼까지 겹치면 그 비행 녹화로 본다


def parse_devices(spec):
    """'/dev/ttyAMA0@921600,usb' → [('/dev/ttyAMA0', 921600), (None, None)] — None 은 by-id 기본."""
    out = []
    for item in (spec or 'usb').split(','):
        path, _, baud = item.strip().partition('@')
        if path:
            out.append((None, None) if path == 'usb' else (path, int(baud or 921600)))
    return out or [(None, None)]
KEEP_BADGES = ('flight', 'hover', 'misn', 'rtl')
MIN_MB = 1.0
ENTRIES = 'fc_entries.json'           # 미리 받을 때 같이 저장하는 FC 엔트리 번호 (랩서버 번호 부여용)
# 시동 꺼짐 뒤 FC 로그를 USB 로 미리 받아 둔다 (기체 Pi5 만 켠다 — 2026-11-07 사용자 결정)
PREFETCH = os.environ.get('SHADEX_LOG_PREFETCH', '') == '1'
PREFETCH_SETTLE_S = 10.0              # 시동 꺼진 뒤 FC 로거가 파일을 닫을 때까지
CONF_KEYS = ('SERVER', 'SERVER_LOGS', 'SERVER_VENV', 'SERVER_REPO', 'PUBLIC_URL', 'FC_VENV',
             'PRUNED_FILE', 'JUDGED_FILE', 'KEEP_FILE', 'SERVER_UNIT')
_DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_SRV_DAY = re.compile(r'log_\d+_(\d{4})-(\d{1,2})-(\d{1,2})-')


TRACKER = os.environ.get('SHADEX_TRACKER', 'http://127.0.0.1:4400')
BRIDGE_MARKER = '.bridge-stopped'     # local_dir 안 — 올리기가 브리지를 세웠다 (되살리기 전에 죽으면 다음 기동이 살린다)
ABORTED = '비행 중 — 중단'


def tracker_live(url=TRACKER):
    """이 PC 트래커가 FC 링크를 받고 있나. 못 물으면 False."""
    try:
        with urllib.request.urlopen(url + '/api/state?track=0', timeout=2) as r:
            return bool(json.loads(r.read()).get('live'))
    except Exception:
        return False


def fc_present(devs=None, live=None):
    """이 PC 에서 FC 가 보이나. USB(by-id)는 장치가 있으면. UART(/dev/ttyAMA0 등)는 장치 노드가 늘 있어
    그것만으로는 모른다 — 트래커가 FC 링크를 받고 있을 때만 (Pi5: 브리지가 UART 로 FC 를 듣는다)."""
    live = live or tracker_live
    devs = devs or parse_devices(FC_DEVICES)
    if any(not p and glob.glob(FC_DEV) for p, _ in devs):
        return True
    return any(p and os.path.exists(p) for p, _ in devs) and live()


FC_ARMED_RC = 7     # fcfetch.ARMED_RC — 받는 중 FC 가 시동을 알렸다


class SyncError(Exception):
    """화면에 보일 짧은 사유."""


def read_conf(path=CONF):
    """hosts.conf 는 bash 문법(배열 포함)이라 bash 로 읽는다 — flightsync 와 같은 방식."""
    if not Path(path).is_file():
        raise SyncError('설정 없음')
    script = '. "$1" >/dev/null 2>&1; for k in %s; do printf "%%s=%%s\\n" "$k" "${!k}"; done' % ' '.join(CONF_KEYS)
    p = subprocess.run(['bash', '-c', script, '_', str(path)], capture_output=True, text=True, timeout=10)
    c = {}
    for line in p.stdout.splitlines():
        k, _, v = line.partition('=')
        if v:
            c[k] = v
    if not c.get('SERVER') or not c.get('SERVER_LOGS'):
        raise SyncError('설정 없음')
    data = os.path.dirname(c['SERVER_LOGS'].rstrip('/'))
    c.setdefault('PRUNED_FILE', data + '/pruned.txt')
    c.setdefault('JUDGED_FILE', data + '/judged.txt')
    c.setdefault('KEEP_FILE', data + '/always-keep.txt')
    c.setdefault('SERVER_UNIT', 'lab-shade01')
    return c


def rq(s):
    """원격 셸 인용. 앞의 `~/` 는 풀리게 둔다 (flightsync 가 `~/...` 를 그대로 넘긴다)."""
    s = str(s)
    return '~/' + shlex.quote(s[2:]) if s.startswith('~/') else shlex.quote(s)


# ---------- 전송 계층 — 시험에서는 이것을 가짜로 바꾼다 ----------

class Transport:
    def __init__(self, conf, root=ROOT):
        self.c = conf
        self.root = Path(root)
        fv = os.path.expanduser(conf.get('FC_VENV') or '')
        venv = self.root / '.venv' / 'bin' / 'python'
        self.py = fv if fv and os.path.exists(fv) else (str(venv) if venv.exists() else sys.executable)
        self.devs = parse_devices(FC_DEVICES)
        self.dev = 0                  # 마지막으로 FC 가 보인 경로
        self.fc_armed = False         # 이번 돌기에서 fcfetch 가 FC 시동을 봤다
        self.only = None              # 정하면 이 경로만 쓴다 — 브리지가 쥔 다른 경로를 열지 않게

    @staticmethod
    def _run(args, input=None, timeout=120, abort=None):
        if abort is None:
            try:
                p = subprocess.run(args, input=input, capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                return 124, ''
            return p.returncode, p.stdout + p.stderr
        # abort() 가 참이 되면(다시 시동) 바로 끊는다
        with tempfile.TemporaryFile('w+') as out:
            p = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT, text=True)
            t0 = time.monotonic()
            while p.poll() is None:
                if abort() or time.monotonic() - t0 > timeout:
                    p.kill()
                    p.wait()
                    return (130 if abort() else 124), 'aborted'
                time.sleep(0.5)
            out.seek(0)
            return p.returncode, out.read()

    def free_dev(self, usb_only=False):
        """브리지 등 아무도 안 쥔 FC 경로 번호. 없으면 None. usb_only 면 USB 만 본다."""
        for i, (p, _) in enumerate(self.devs):
            if usb_only and p is not None:
                continue
            path = p or next(iter(sorted(glob.glob(FC_DEV))), None)
            if path and os.path.exists(path):
                rc, out = self._run(['fuser', path], timeout=10)
                if rc != 0 and not out.strip():
                    return i
        return None

    # FC — 읽기만
    def fc_present(self):
        return fc_present(self.devs)

    def fc(self, *args, timeout=900, abort=None):
        """fcfetch·fclist 를 우선 경로로 돌린다. FC 에 아예 못 붙었으면(「err=」 없이 실패) 다음 경로로."""
        if self.only == VIA_BRIDGE:
            rc, out = self._run([self.py, str(QGCLOG / args[0])] + list(args[1:]) + ['--device', 'udpout:' + BRIDGE_UDP],
                                timeout=timeout, abort=abort)
            if rc == FC_ARMED_RC:
                self.fc_armed = True
            return rc, out
        order = [self.only] if self.only is not None else \
            [self.dev] + [i for i in range(len(self.devs)) if i != self.dev]
        for i in order:
            path, baud = self.devs[i]
            dev = ['--device', path, '--baud', str(baud)] if path else []
            rc, out = self._run([self.py, str(QGCLOG / args[0])] + list(args[1:]) + dev, timeout=timeout, abort=abort)
            if rc == FC_ARMED_RC:
                self.fc_armed = True          # FC 가 직접 시동을 알렸다 — 부른 쪽 abort 가 이것도 본다
                return rc, out
            if rc == 0 or 'err=' in out:
                self.dev = i
                return rc, out
        return rc, out

    def port_holder(self):
        paths = ' '.join(p if p else FC_DEV for p, _ in self.devs)
        rc, out = self._run(['bash', '-c', 'fuser %s 2>/dev/null' % paths], timeout=10)
        return out.strip()

    def logcheck(self, path):
        rc, _ = self._run([self.py, str(QGCLOG / 'logcheck.py'), str(path)], timeout=300)
        return rc == 0

    # 브리지 (systemd --user)
    def bridge(self, verb):
        rc, _ = self._run(BRIDGE_CTL + [verb, BRIDGE_UNIT], timeout=30)
        return rc == 0

    # 랩서버
    def srv(self, cmd, input=None, timeout=300):
        return self._run(['ssh'] + ([] if input is not None else ['-n']) +
                         ['-o', 'BatchMode=yes', '-o', 'ConnectTimeout=60', '-o', 'ServerAliveInterval=30',
                          self.c['SERVER'], cmd], input=input, timeout=timeout)

    def put(self, paths, remote_dir, abort=None):
        dest = '%s:%s/' % (self.c['SERVER'], remote_dir)
        # --ignore-existing 은 안전장치다 — 다시 받은 사본이 정본을 덮으면 안 된다
        rc, _ = self._run(['rsync', '-a', '--ignore-existing'] + [str(p) for p in paths] + [dest], timeout=1800,
                          abort=abort)
        if rc == 127:
            rc, _ = self._run(['scp', '-q', '-o', 'BatchMode=yes'] + [str(p) for p in paths] + [dest], timeout=1800,
                              abort=abort)
        return rc == 0

    def catalog(self):
        """웹 로그 목록 (랩서버에 남은 로그 — 판정·번호 뒤). 못 받으면 None."""
        url = self.c.get('PUBLIC_URL')
        if not url:
            return None
        try:
            req = cf_access.apply(urllib.request.Request(url.rstrip('/') + '/api/logs?all=1', headers={'User-Agent': 'shadex-logsync'}))
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except Exception:
            return None

    def health(self):
        url = self.c.get('PUBLIC_URL')
        if not url:
            return True
        try:
            req = cf_access.apply(urllib.request.Request(url.rstrip('/') + '/api/health'))
            with urllib.request.urlopen(req, timeout=20) as r:
                return b'"ok":true' in r.read().replace(b' ', b'')
        except Exception:
            return False


# ---------- 단계 ----------

def _retry(fn, ok, n=3, pause=2.0, sleep=time.sleep):
    out = None
    for i in range(n):
        out = fn()
        if ok(out):
            return out, True
        if i < n - 1:
            sleep(pause)
    return out, False


def parse_dirs(text):
    return [w for line in text.splitlines() if 'DIR ' in line for w in line.split() if _DAY.match(w)]


def parse_files(text, day):
    """fcfetch ls 출력 → `이름<TAB>MB<TAB>폴더` (flightsync 의 awk 와 같다)."""
    out = []
    for line in text.splitlines():
        if '.ulg' not in line:
            continue
        f = line.split()
        if len(f) >= 2:
            out.append('%s\t%s\t%s' % (f[0], f[1].replace('M', ''), day))
    return out


def split_ls(text):
    """fcfetch ls 여러 경로 출력 → {경로: 그 경로 몫의 줄}. 경로마다 `[경로] err=` 줄로 시작한다."""
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r'\[(.+?)\] err=', line)
        if m:
            cur = m.group(1)
            out[cur] = [line]
        elif cur is not None:
            out[cur].append(line)
    return {k: '\n'.join(v) for k, v in out.items()}


def since_day(server_names):
    """랩서버가 가진 가장 최근 로그의 KST 날짜 − 1일 (FC 폴더는 UTC)."""
    days = []
    for n in server_names:
        m = _SRV_DAY.search(n)
        if m:
            try:
                days.append(dt.date(*(int(x) for x in m.groups())))
            except ValueError:
                pass
    return (max(days) - dt.timedelta(days=1)).isoformat() if days else None


def pick_missing(fc_lines, server_txt, pruned_txt):
    """since.py pick 을 그대로 부른다 — 기준을 새로 세우지 않는다."""
    fs = str(ROOT / 'tools' / 'flightsync')
    if fs not in sys.path:
        sys.path.insert(0, fs)
    import since
    with tempfile.TemporaryDirectory() as d:
        sf, pf = os.path.join(d, 's'), os.path.join(d, 'p')
        Path(sf).write_text(server_txt)
        Path(pf).write_text(pruned_txt)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            since.cmd_pick(sf, pf, fc_lines)
    return [l for l in buf.getvalue().splitlines() if l.strip()]


def keep_badge(why):
    """`hover+rtl (위성 30 …)` → 괄호 앞을 `+` 로 쪼개 하나라도 남길 배지면 남긴다."""
    return any(p in KEEP_BADGES for p in why.split(' (')[0].split('+'))


JUDGE = r'''
cd {logs} 2>/dev/null || {{ echo __EMPTY__; exit 0; }}
ls *.ulg >/dev/null 2>&1 || {{ echo __EMPTY__; exit 0; }}
cut -f1 {judged} 2>/dev/null | sort -u > /tmp/shade_judged_skip.txt
cut -f1 {keep} 2>/dev/null | sed 's/[[:space:]]*$//' | grep . >> /tmp/shade_judged_skip.txt 2>/dev/null || true
sort -u /tmp/shade_judged_skip.txt -o /tmp/shade_judged_skip.txt
ls *.ulg | sort > /tmp/shade_all.txt
comm -23 /tmp/shade_all.txt /tmp/shade_judged_skip.txt > /tmp/shade_todo.txt
n=$(grep -c . /tmp/shade_todo.txt || true)
echo "__TODO__$n"
[ "$n" -gt 0 ] || exit 0
tr '\n' '\0' < /tmp/shade_todo.txt | xargs -0 {venv} {repo}/web/tools/uploadable.py 2>/dev/null
'''

DELETE = r'''
cd {logs} && n=0
while IFS=$'\t' read -r f why; do
  [ -f "$f" ] || continue
  rm -f -- "$f" && n=$((n+1))
  printf '%s\t%s\t%s\n' "$f" "$why" "$(date -Is)" >> {pruned}
done
echo "$n"
'''

RECORD = r'''
cd {logs} || exit 0
while IFS=$'\t' read -r f why; do
  [ -f "$f" ] || continue
  printf '%s\t%s\n' "$f" "$why" >> {judged}
done
awk -F'\t' '!seen[$1]++' {judged} > /tmp/shade_j.new && mv /tmp/shade_j.new {judged}
'''


def fetch_one(t, d, name, mb, dest, abort=None):
    """FC 로그 하나를 dest 로. `.part` 로 받아 FC 목록 크기와 맞을 때만 이름을 바꾼다 — fcfetch 는 MAVFTP
    오류에도 0 으로 끝날 수 있다 (파일 없음·잘린 파일). 맞지 않으면 지우고 False."""
    part = dest.with_name(dest.name + '.part')
    rc, _ = t.fc('fcfetch.py', 'get', '/fs/microsd/log/%s/%s' % (d, name), str(part), abort=abort)
    try:
        size = part.stat().st_size if rc == 0 else None
    except OSError:
        size = None
    # 목록은 MB 소수 둘째 자리(%.2fM)로 반올림돼 있다
    if size is not None and abs(size / 1e6 - float(mb or 0)) <= 0.0051:
        part.rename(dest)
        return True
    part.unlink(missing_ok=True)
    return False


class Progress:
    """올리기 진행률 (0~99, 끝나야 100). 남은 일 — 받을 바이트 · 올릴 바이트 · 준비·마무리 — 을 속도로 나눠
    예상 시간을 잡고, 받는 동안은 실제 받은 바이트(.part 크기 포함)로 속도를 고친다. 숫자는 안 내려간다.
    속도·시간은 끝날 때 `RATES` 파일에 반쯤 섞어 남긴다 — 다음 예상이 이 기체·이 경로의 실측을 따른다."""
    RATES = '.sync-rates.json'
    DEF = {'prep_s': 15.0, 'post_s': 30.0, 'up_bps': 1.0e6, 'total_s': 120.0,
           'fetch_bps': {'usb': 450e3, 'uart': 60e3}}

    def __init__(self, local_dir=None, clock=time.monotonic):
        self.clock = clock
        self.file = Path(local_dir) / self.RATES if local_dir else None
        self.r = json.loads(json.dumps(self.DEF))
        try:
            saved = json.loads(self.file.read_text())
            self.r.update({k: v for k, v in saved.items() if k in self.DEF and k != 'fetch_bps'})
            self.r['fetch_bps'].update(saved.get('fetch_bps') or {})
        except Exception:
            pass
        self.t0 = clock()
        self.stage, self.pct = 'prep', 0
        self.key = 'usb'
        self.want_b = self.done_b = self.up_b = 0
        self.part = None
        self.t_fetch = self.t_post = self.put_s = self.r_prep = self.fetch_s = None

    def __call__(self, ev, **kw):
        now = self.clock()
        if ev == 'want':                 # 받을 것이 정해졌다 (준비 끝)
            self.want_b, self.key = kw['bytes'], kw.get('key', 'usb')
            self.stage, self.t_fetch = 'fetch', now
            self.r_prep = now - self.t0
        elif ev == 'file':               # 이 파일을 받는 중 — 크기를 들여다본다
            self.part = kw['part']
        elif ev == 'got':
            self.done_b += kw['bytes']
            self.part = None
        elif ev == 'post':               # 받기 끝 — 올리기·판정·번호
            if self.stage == 'prep':
                self.r_prep = now - self.t0
            self.fetch_s = now - self.t_fetch if self.t_fetch else None
            self.stage, self.t_post, self.up_b = 'post', now, kw['bytes']
        elif ev == 'video':              # 올릴 녹화 — 마무리 예상에 더한다
            self.up_b += kw['bytes']
        elif ev == 'put':                # 랩서버로 올린 시간 (로그·녹화 합)
            self.put_s = (self.put_s or 0) + kw['s']
        self.value()

    def _fetched(self):
        try:
            return self.done_b + (self.part.stat().st_size if self.part else 0)
        except OSError:
            return self.done_b

    def _fetch_bps(self, now):
        got = self._fetched()
        if self.t_fetch and now - self.t_fetch >= 3 and got:
            return got / (now - self.t_fetch)
        return self.r['fetch_bps'].get(self.key) or self.DEF['fetch_bps']['usb']

    def _post_s(self):
        return self.up_b / self.r['up_bps'] + self.r['post_s']

    def value(self):
        now = self.clock()
        el = now - self.t0
        if self.stage == 'prep':
            total = max(self.r['total_s'], self.r['prep_s'] + 5)
            left = max(total - el, 3)
        elif self.stage == 'fetch':
            left = max(self.want_b - self._fetched(), 0) / self._fetch_bps(now) + self._post_s()
        else:
            left = self._post_s() - (now - self.t_post)
        left = max(left, 2)
        self.pct = max(self.pct, min(99, int(100 * el / (el + left))))
        return self.pct

    def learn(self):
        """성공한 회차의 실측을 반쯤 섞어 남긴다."""
        if not self.file:
            return

        def mix(old, new):
            return round(old * 0.5 + new * 0.5, 1)
        now = self.clock()
        r = self.r
        if self.r_prep:
            r['prep_s'] = mix(r['prep_s'], self.r_prep)
        if self.fetch_s and self.done_b >= 1e6:
            r['fetch_bps'][self.key] = mix(r['fetch_bps'].get(self.key, 450e3), self.done_b / self.fetch_s)
        if self.put_s and self.up_b >= 1e6:
            r['up_bps'] = mix(r['up_bps'], self.up_b / self.put_s)
        if self.t_post:
            r['post_s'] = mix(r['post_s'], max(now - self.t_post - (self.put_s or 0), 1))
        r['total_s'] = mix(r['total_s'], now - self.t0)
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps(r))
        except OSError:
            pass


def _path_key():
    """받는 길의 속도 묶음 — 이 PC 에 FC USB 가 꽂혀 있으면 usb, 아니면 uart (Pi5 현장: GPS2 UART 뿐)."""
    return 'usb' if glob.glob(FC_DEV) else 'uart'


def run_sync(t, c, local_dir, dry=False, min_mb=MIN_MB, log=print, sleep=time.sleep, clock=time.monotonic,
             abort=lambda: False, prog=None):
    """한 번 돈다. 반환 {'uploaded': n, 'want': [...]}. 실패는 SyncError(짧은 사유).
    abort() 가 참이 되면(시동) 단계 사이·긴 받기 중에 멈추고 브리지를 바로 되살린다 → SyncError(ABORTED)."""
    logs, srv = rq(c['SERVER_LOGS']), c['SERVER']
    local_dir = Path(local_dir)
    stopped = False
    # 🔴 브리지를 세우면 트래커는 시동을 모른다 — FC 와 직접 붙은 fcfetch 가 본 시동도 멈춤 사유다 (2026-11-18)
    t.fc_armed = False
    _abort = abort
    abort = lambda: _abort() or getattr(t, 'fc_armed', False)
    prog = prog or (lambda ev, **kw: None)

    def chk():
        if abort():
            raise SyncError(ABORTED)

    def fc(*a, **k):
        r = t.fc(*a, abort=abort, **k)
        chk()
        return r
    chk()
    scratch = tempfile.mkdtemp(prefix='shadex-sync.')
    # 브리지가 돌면 UART 는 보지 않는다 — 브리지가 USB 를 쥐었으면 UART 가 조용해서 넘어간 것이고(기지),
    # UART 를 쥐었으면 USB 가 없다(현장). 빈 USB 가 있을 때만 그리로, 아니면 브리지 너머로.
    via = bool(BRIDGE_UDP) and t.bridge('is-active')
    free = t.free_dev(usb_only=via)
    if free is None and not t.fc_present():
        # FC 가 안 보인다 — 시동 꺼짐 뒤 미리 받아 둔 것(prefetch)만 올린다
        fetched, entries, want = _local_pending(t, c, local_dir, log)
        if not fetched:
            shutil.rmtree(scratch, ignore_errors=True)
            raise SyncError('FC 없음')
        if dry:
            shutil.rmtree(scratch, ignore_errors=True)
            return {'uploaded': 0, 'want': want}
        prog('post', bytes=sum(p.stat().st_size for p in fetched if p.exists()))
        return _upload(t, c, logs, fetched, entries, scratch, log, sleep, want, abort, prog)
    marker = local_dir / BRIDGE_MARKER
    try:
        # 1 FC 준비 — 아무도 안 쥔 경로가 있으면 브리지를 그대로 두고 그 경로로 받는다 (Pi5: 브리지는 UART, 받기는 USB)
        root, ok = (None, False)
        if free is not None:
            t.only = free
            # 빈 경로가 말이 없는 경우(UART 끊김)에 20초를 다 기다리지 않는다 — FC 하트비트는 1초마다다
            root, ok = _retry(lambda: fc('fcfetch.py', 'ls', '--hb-timeout', '6', timeout=60),
                              lambda r: 'err=0' in r[1], n=1, sleep=sleep)
            if ok:
                log('브리지 그대로 — 빈 경로로 받는다')
            else:                          # 빈 경로에 FC 가 말이 없다 (UART 끊김 등) — 브리지 경유 또는 세우고 전 경로로
                t.only = None
                log('빈 경로에 FC 응답 없음')
        if not ok and via:
            # 브리지를 세우면 링크가 끊긴다 (앱 LINK LOST) — 브리지 너머로 먼저
            t.only = VIA_BRIDGE
            root, ok = _retry(lambda: fc('fcfetch.py', 'ls', '--hb-timeout', '6', timeout=60),
                              lambda r: 'err=0' in r[1], n=2, sleep=sleep)
            if ok:
                log('브리지 그대로 — 브리지 너머로 받는다')
            else:
                t.only = None
                log('브리지 너머로 FC 응답 없음 — 브리지를 세운다')
        if not ok:
            # 브리지가 포트를 놓을 때까지 (상한 15초)
            if t.bridge('is-active'):
                local_dir.mkdir(parents=True, exist_ok=True)
                marker.write_text(str(os.getpid()))   # 세우기 전에 — 되살리기 전에 죽어도 다음 기동이 안다
                stopped = True
                if not t.bridge('stop'):
                    raise SyncError('링크 점유')
                log('브리지 정지')
            t0 = clock()
            while t.port_holder():
                chk()
                if clock() - t0 >= 15:
                    raise SyncError('링크 점유')
                sleep(1)
            chk()
            # 2 FC 목록
            root, ok = _retry(lambda: fc('fcfetch.py', 'ls', timeout=120), lambda r: 'err=0' in r[1], sleep=sleep)
        if not ok:
            raise SyncError('FC 없음')
        # 2 FC 목록 ↔ 랩서버 대조
        dirs = parse_dirs(root[1])
        rc, server_txt = t.srv("cd %s 2>/dev/null && stat -c '%%n\t%%s' *.ulg 2>/dev/null" % logs, timeout=60)
        if rc == 255:
            raise SyncError('서버 없음')
        server_txt = '\n'.join(l for l in server_txt.splitlines() if '\t' in l)
        sd = since_day(l.split('\t')[0] for l in server_txt.splitlines())
        if sd:
            recent = [d for d in dirs if d >= sd]
            if recent:                    # 전부 걸러졌으면 기준을 믿지 않는다
                dirs = recent
        # 폴더 목록은 한 연결로 — 폴더마다 붙으면 그때마다 연결·하트비트 몇 초가 더 붙는다
        lines, failed = [], 0
        paths = ['/fs/microsd/log/' + d for d in dirs]
        r, _ = _retry(lambda: fc('fcfetch.py', 'ls', *paths, timeout=120 + 10 * len(paths)),
                      lambda r: 'err=' in r[1], sleep=sleep) if paths else ((0, ''), True)
        blocks = split_ls(r[1])
        for d, p in zip(dirs, paths):
            if p not in blocks:
                failed += 1
                log('%s 목록 조회 실패' % d)
                continue
            lines += parse_files(blocks[p], d)
        if failed and not lines:          # 조회 실패를 「로그 없음」으로 바꾸지 않는다
            raise SyncError('FC 목록 실패')
        rc, pruned = t.srv('cat %s 2>/dev/null | cut -f1' % rq(c['PRUNED_FILE']), timeout=60)
        chk()
        need_num = sum(1 for l in server_txt.splitlines()
                       if not l.startswith('log_') and not l.startswith('REF_'))
        missing = pick_missing(lines, server_txt + '\n', pruned if rc == 0 else '')
        want = [l for l in missing if float(l.split('\t')[1] or 0) >= min_mb]
        log('FC %d개 · 랩서버에 없는 것 %d개 · 받을 것 %d개' % (len(lines), len(missing), len(want)))
        if dry:
            return {'uploaded': 0, 'want': want}

        # 3 없는 것만 받기 — 엔트리 번호는 FC 가 붙어 있는 지금만 물을 수 있다
        fetched, suspect = [], []
        local_dir.mkdir(parents=True, exist_ok=True)
        prog('want', key=_path_key(), bytes=sum(
            float(mb or 0) * 1e6 for name, mb, d in (l.split('\t') for l in want)
            if not (local_dir / ('%s_%s' % (d, name))).exists()))
        for l in want:
            name, mb, d = l.split('\t')
            dest = local_dir / ('%s_%s' % (d, name))
            if dest.exists():
                fetched.append(dest)
                continue
            prog('file', part=dest.with_name(dest.name + '.part'))

            def get():
                got = fetch_one(t, d, name, mb, dest, abort)
                chk()
                return got
            _, ok = _retry(get, bool, sleep=sleep)
            prog('got', bytes=dest.stat().st_size if ok else 0)
            if ok:
                fetched.append(dest)
                suspect.append(dest)
                log('받음 %s %sMB' % (dest.name, mb))
            else:
                log('받기 실패 %s' % dest.name)
        entries = os.path.join(scratch, 'entries.json')
        if fetched or need_num:
            if fc('fclist.py', '--save', entries, timeout=300)[0] != 0 or not os.path.exists(entries):
                entries = None
                log('엔트리 번호 못 받음')
        else:
            entries = None

        # 4 온전성 — flightsync 처럼 알리기만 한다
        for p in suspect:
            if not t.logcheck(p):
                log('깨진 로그 %s' % p.name)
    finally:
        t.only = None
        if stopped:
            if restore_bridge(t, marker):
                log('브리지 복구')
            else:
                log('브리지 복구 실패')
        if dry:
            shutil.rmtree(scratch, ignore_errors=True)
    prog('post', bytes=sum(p.stat().st_size for p in fetched if p.exists()))
    return _upload(t, c, logs, fetched, entries, scratch, log, sleep, want, abort, prog)


def flight_spans(rows):
    """웹 로그 목록 → [(시작, 끝)] UTC 초. 시작은 FC 이름(UTC 시각), 길이는 duration."""
    out = []
    for r in rows or []:
        m = _FC_PATH.match(str(r.get('flight') or ''))
        if not m:
            continue
        try:
            s = dt.datetime.strptime(m.group(1) + ' ' + m.group(2)[:8], '%Y-%m-%d %H_%M_%S').replace(
                tzinfo=dt.timezone.utc).timestamp()
        except ValueError:
            continue
        out.append((s, s + float(r.get('duration') or 0)))
    return out


def pick_recs(rec_dir, spans):
    """비행 시간대(spans)와 겹치는 녹화 [(mp4, json)]. 짝 .json(녹화 끝)이 있는 것만."""
    out = []
    for j in sorted(Path(rec_dir).glob('*.json')):
        v = j.with_suffix('.mp4')
        try:
            d = json.loads(j.read_text())
            t0, t1 = float(d['t0']), float(d['t1'])
        except Exception:
            continue
        if v.exists() and any(t0 <= b + REC_PAD_S and t1 >= a - REC_PAD_S for a, b in spans):
            out.append((v, j))
    return out


def _upload_recs(t, c, log, prog, abort):
    """랩서버에 남은 로그의 비행 녹화 중 아직 없는 것을 올린다. 실패해도 로그 올리기는 성공으로 둔다."""
    if not CAM_REC.is_dir():
        return
    recs = pick_recs(CAM_REC, flight_spans(t.catalog()))
    if not recs:
        return
    remote = os.path.dirname(c['SERVER_LOGS'].rstrip('/')) + '/camrec'
    rc, have = t.srv('mkdir -p %s && cd %s && ls' % (rq(remote), rq(remote)), timeout=60)
    if rc != 0:
        log('영상 올리기 실패 (랩서버)')
        return
    have = set(have.split())
    new = [p for v, j in recs if v.name not in have for p in (v, j)]
    if not new:
        return
    prog('video', bytes=sum(p.stat().st_size for p in new))
    t_put = time.monotonic()
    if t.put(new, remote, abort=abort):
        prog('put', s=time.monotonic() - t_put)
        log('영상 %d개 올렸다' % (len(new) // 2))
    else:
        log('영상 올리기 실패')


def restore_bridge(t, marker):
    """브리지를 다시 켠다. 되면 표시 파일을 지운다 — 안 되면 남겨 다음 기동이 다시 해 본다."""
    ok = t.bridge('start')
    if ok:
        Path(marker).unlink(missing_ok=True)
    return ok


def _local_pending(t, c, local_dir, log):
    """미리 받아 둔 로그 중 랩서버에 없는 것 → (파일들, 엔트리 파일, want 줄)."""
    local_dir = Path(local_dir)
    lines = []
    for f in sorted(local_dir.glob('*.ulg')):
        m = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+\.ulg)$', f.name)
        if m:
            lines.append('%s\t%.2f\t%s' % (m.group(2), f.stat().st_size / 1e6, m.group(1)))
    if not lines:
        return [], None, []
    rc, server_txt = t.srv("cd %s 2>/dev/null && stat -c '%%n\t%%s' *.ulg 2>/dev/null" % rq(c['SERVER_LOGS']), timeout=60)
    if rc == 255:
        raise SyncError('서버 없음')
    server_txt = '\n'.join(l for l in server_txt.splitlines() if '\t' in l)
    rc, pruned = t.srv('cat %s 2>/dev/null | cut -f1' % rq(c['PRUNED_FILE']), timeout=60)
    want = pick_missing(lines, server_txt + '\n', pruned if rc == 0 else '')
    files = [local_dir / ('%s_%s' % (l.split('\t')[2], l.split('\t')[0])) for l in want]
    ent = local_dir / ENTRIES
    log('FC 없음 — 미리 받은 것 %d개 중 랩서버에 없는 것 %d개' % (len(lines), len(files)))
    return files, (str(ent) if ent.exists() else None), want


def _upload(t, c, logs, fetched, entries, scratch, log, sleep, want, abort=lambda: False, prog=lambda ev, **kw: None):
    try:
        # 5 랩서버로 업로드 — 시동이면 올리지 않는다 (Pi5: LTE 상행은 비행 텔레메트리 몫)
        up = [p for p in fetched if p.exists()]
        if abort():
            raise SyncError(ABORTED)
        if up:
            t_put = time.monotonic()
            if t.srv('mkdir -p %s' % logs, timeout=60)[0] != 0 or not t.put(up, c['SERVER_LOGS'], abort=abort):
                if abort():
                    raise SyncError(ABORTED)
                raise SyncError('업로드 실패')
            prog('put', s=time.monotonic() - t_put)
            log('%d개 올렸다' % len(up))
        uploaded = {p.name for p in up}

        # 6 랩서버에서 야외 판정 · 아니면 삭제
        t.srv('cd %s && git pull -q >/dev/null 2>&1; true' % rq(c['SERVER_REPO']), timeout=120)
        rc, out = t.srv(JUDGE.format(logs=logs, judged=rq(c['JUDGED_FILE']), keep=rq(c['KEEP_FILE']),
                                     venv=rq(c['SERVER_VENV']), repo=rq(c['SERVER_REPO'])), timeout=900)
        m = re.search(r'__TODO__(\d+)', out)
        ntodo = int(m.group(1)) if m else None
        verdicts = [l.split('\t') for l in out.splitlines() if re.match(r'^(keep|skip)\t', l)]
        deleted = set()
        if '__EMPTY__' in out or ntodo == 0:
            pass
        elif not verdicts:
            raise SyncError('판정 실패')
        else:
            dels, oks = [], []
            for v in verdicts:
                if len(v) < 3:
                    continue
                b, why = os.path.basename(v[2]), v[1]
                (oks if v[0] == 'keep' and keep_badge(why) else dels).append('%s\t%s' % (b, why))
            if dels:
                rc, _ = t.srv(DELETE.format(logs=logs, pruned=rq(c['PRUNED_FILE'])), input='\n'.join(dels) + '\n')
                if rc != 0:
                    raise SyncError('삭제 실패')
                deleted = {d.split('\t')[0] for d in dels}
            if oks:
                t.srv(RECORD.format(logs=logs, judged=rq(c['JUDGED_FILE'])), input='\n'.join(oks) + '\n')
            log('판정 %d개 → 유지 %d · 삭제 %d' % (len(verdicts), len(oks), len(dels)))

        # 7 랩서버에서 번호 부여 — 판정이 끝난 뒤에
        if entries:
            data = Path(entries).read_text()
            rc, rn = t.srv('cat > /tmp/shade_entries.json && %s %s/tools/flightsync/renumber.py '
                           '/tmp/shade_entries.json %s 2>&1; rm -f /tmp/shade_entries.json'
                           % (rq(c['SERVER_VENV']), rq(c['SERVER_REPO']), logs), input=data)
            dup = [l.split('\t')[1] for l in rn.splitlines() if l.startswith('DELETED\t')]
            if dup:   # 중복으로 지운 것도 기록한다 — 안 그러면 다음에 또 받는다
                t.srv("while IFS= read -r l; do printf '%%s\\t%%s\\t%%s\\n' \"$l\" '중복(이미 번호 있음)' "
                      "\"$(date -Is)\" >> %s; done" % rq(c['PRUNED_FILE']), input='\n'.join(dup) + '\n')
                deleted |= set(dup)

        # 반영
        if up or deleted:
            if t.srv('sudo systemctl restart %s' % shlex.quote(c['SERVER_UNIT']), timeout=60)[0] != 0:
                log('서비스 재시작 실패')
            for _ in range(15):
                if t.health():
                    break
                sleep(4)
        if not abort():
            _upload_recs(t, c, log, prog, abort)
        return {'uploaded': len(uploaded - deleted), 'want': want}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def prefetch(t, local_dir, abort, log=print, clock=time.monotonic):
    """시동 꺼짐 뒤 — FC 의 가장 최근 폴더에서 아직 없는 로그를 **USB 로만** 받아 둔다. 브리지는 안 건드린다.
    UART 는 비행 텔레메트리 몫이라 쓰지 않는다. 다시 시동이 걸리면(abort) 바로 멈춘다.
    반환 {'files': n, 'mb': x, 's': 초} 또는 None(USB 없음·쥐임)."""
    i = t.free_dev(usb_only=True)
    if i is None:
        return None
    t.fc_armed = False
    _abort = abort
    abort = lambda: _abort() or getattr(t, 'fc_armed', False)
    local_dir = Path(local_dir)
    local_dir.mkdir(parents=True, exist_ok=True)
    t0, n, mb = clock(), 0, 0.0
    t.only = i
    try:
        r = t.fc('fcfetch.py', 'ls', timeout=120, abort=abort)
        dirs = parse_dirs(r[1]) if 'err=0' in r[1] else []
        if not dirs:
            raise SyncError('FC 목록 실패')
        d = max(dirs)
        r = t.fc('fcfetch.py', 'ls', '/fs/microsd/log/' + d, timeout=120, abort=abort)
        if 'err=' not in r[1]:
            raise SyncError('FC 목록 실패')
        want = [l.split('\t') for l in parse_files(r[1], d)]
        want = [w for w in want if float(w[1] or 0) >= MIN_MB and not (local_dir / ('%s_%s' % (d, w[0]))).exists()]
        for name, size, _ in reversed(want):          # 방금 내린 비행이 먼저
            dest = local_dir / ('%s_%s' % (d, name))
            if not fetch_one(t, d, name, size, dest, abort):
                if abort():
                    raise SyncError('시동 — 멈춤')
                log('미리 받기 실패 %s' % dest.name)
                continue
            n += 1
            mb += float(size or 0)
            log('미리 받음 %s %sMB %.0f초' % (dest.name, size, clock() - t0))
        if n:
            t.fc('fclist.py', '--save', str(local_dir / ENTRIES), timeout=300, abort=abort)
    finally:
        t.only = None
    return {'files': n, 'mb': round(mb, 2), 's': round(clock() - t0, 1)}


_LOG_NAME = re.compile(r'^log_\d+_\d{4}-\d{1,2}-\d{1,2}-\d{1,2}-\d{1,2}-\d{1,2}\.ulg$')
_FC_PATH = re.compile(r'^/fs/microsd/log/(\d{4}-\d{2}-\d{2})/(\d{2}_\d{2}_\d{2}\.ulg)$')


def delete_log(t, c, name, flight, local_dirs, lab=True, log=print, sleep=time.sleep):
    """앱 목록에서 지운 로그 — 랩서버 파일·이 PC 의 사본을 지운다. FC SD 원본은 안 건드린다.
    랩서버 「지운 것」(pruned)에 FC 이름으로 적어 올리기가 다시 받지 않게 한다 (since.py 는 FC 이름만 본다)."""
    if not _LOG_NAME.match(name or ''):
        raise SyncError('이름 오류')
    m = _FC_PATH.match(flight or '')
    fcname = '%s_%s' % m.groups() if m else None
    gone = 0
    for d in local_dirs:
        for n in filter(None, (name, fcname)):
            f = Path(d) / n
            if f.is_file():
                f.unlink()
                gone += 1
    if lab:
        cmd = 'cd %s && rm -f -- %s && printf \'%%s\\t%%s\\t%%s\\n\' %s %s "$(date -Is)" >> %s' % (
            rq(c['SERVER_LOGS']), rq(name), rq(fcname or name), rq('앱에서 삭제'), rq(c['PRUNED_FILE']))
        if t.srv(cmd, timeout=60)[0] != 0:
            raise SyncError('서버 없음')
        # 웹은 시작할 때만 디스크를 훑는다 — 다시 띄워야 목록에서 빠진다
        if t.srv('sudo systemctl restart %s' % shlex.quote(c['SERVER_UNIT']), timeout=60)[0] != 0:
            log('서비스 재시작 실패')
        for _ in range(15):
            if t.health():
                break
            sleep(2)
    log('삭제 %s (%s) 이 PC 사본 %d개' % (name, fcname or '-', gone))
    return {'ok': True, 'local': gone}


# ---------- 백엔드 작업 ----------

class LogSync:
    """POST 로 시작, GET 으로 상태. 한 번에 하나만 돈다."""

    def __init__(self, armed, transport=None, conf=None, local_dir=ROOT / 'logs', runner=run_sync):
        self.armed = armed            # () → True/False, 모르면 None
        self.transport = transport
        self.conf = conf
        self.local_dir = local_dir
        self.runner = runner
        self.lock = threading.Lock()
        self.fc_lock = threading.Lock()   # FC 를 쓰는 일(올리기·미리 받기)은 한 번에 하나
        self.st = {'state': 'idle', 'uploaded': 0, 'reason': ''}
        self.prog = None                  # 올리기 진행률 (Progress) — 도는 동안만
        self.thread = None
        self.pre = {}                     # 마지막 미리 받기 {'state', 'files', 'mb', 's', 'reason'}
        self._was_armed = False
        self._due = None
        self._recover_bridge()

    def _recover_bridge(self):
        """앞선 백엔드가 올리기 중 브리지를 세운 채 죽었으면(표시 파일) 다시 켠다."""
        marker = Path(self.local_dir) / BRIDGE_MARKER
        if not marker.exists():
            return
        try:
            t = self.transport or Transport(self.conf or {})
            ok = restore_bridge(t, marker)
        except Exception as e:
            ok = repr(e)
        print('logsync: 남은 브리지 정지 표시 — 다시 켬 %s' % ok, file=sys.stderr, flush=True)

    def status(self):
        with self.lock:
            st = dict(self.st, **({'pre': dict(self.pre)} if self.pre else {}))
            if st['state'] == 'running':
                st['pct'] = self.prog.value() if self.prog else 0
            return st

    def fc_present(self):
        """서버가 로그 올리기를 직접 할지 Pi5 로 넘길지 정할 때 묻는다."""
        return self.transport.fc_present() if self.transport else fc_present()

    def _set(self, **kw):
        with self.lock:
            self.st.update(kw)

    def start(self, dry=False, wait=False):
        with self.lock:
            if self.st['state'] == 'running':
                return dict(self.st)
            self.st = {'state': 'running', 'uploaded': 0, 'reason': ''}
            self.prog = Progress(self.local_dir)
        try:
            a = self.armed()
            if a:
                raise SyncError('시동 중')
            c = self.conf or read_conf()
            t = self.transport or Transport(c)
            fc = t.fc_present()
            if a is None and fc:
                raise SyncError('상태 불명')   # FC 는 있는데 시동을 모른다
            if not fc and not any(Path(self.local_dir).glob('*.ulg')):
                raise SyncError('FC 없음')     # FC 도 미리 받아 둔 것도 없다
            self.thread = threading.Thread(target=self._run, args=(t, c, dry), daemon=True)
            self.thread.start()
        except SyncError as e:
            self._set(state='error', reason=str(e))
            return self.status()
        except Exception as e:             # 무엇이 나든 'running' 에 머물지 않는다
            print('logsync start error:', repr(e), file=sys.stderr, flush=True)
            self._set(state='error', reason='오류')
            return self.status()
        if wait:
            self.thread.join()
        return self.status()

    def delete(self, name, flight, lab=True):
        try:
            t = self.transport or Transport(self.conf or read_conf())
            return 200, delete_log(t, self.conf or t.c, name, flight, [self.local_dir], lab=lab,
                                   log=lambda m: print('logsync:', m, file=sys.stderr, flush=True))
        except SyncError as e:
            return (400 if str(e) == '이름 오류' else 502), {'ok': False, 'error': str(e)}

    def tick(self, now):
        """1초마다 부른다 — 시동이 꺼지고 PREFETCH_SETTLE_S 지나면 미리 받기."""
        a = self.armed()
        if a:
            self._due = None
        elif a is False and self._was_armed:
            self._due = now + PREFETCH_SETTLE_S
        if a is not None:
            self._was_armed = a
        if self._due is None or now < self._due:
            return
        self._due = None
        if not self.fc_lock.acquire(blocking=False):
            return                         # 올리기가 돌고 있다 — 그쪽이 받는다
        try:
            with self.lock:
                self.pre = {'state': 'running'}
            t = self.transport or Transport(self.conf or read_conf())
            r = prefetch(t, self.local_dir, abort=lambda: self.armed() is not False,
                         log=lambda m: print('logsync:', m, file=sys.stderr, flush=True))
            pre = {'state': 'skip', 'reason': 'USB 없음'} if r is None else dict(r, state='done')
        except SyncError as e:
            pre = {'state': 'error', 'reason': str(e)}
        except Exception as e:
            print('logsync prefetch error:', repr(e), file=sys.stderr, flush=True)
            pre = {'state': 'error', 'reason': '오류'}
        finally:
            self.fc_lock.release()
        with self.lock:
            self.pre = pre
        print('logsync: 미리 받기 %s' % pre, file=sys.stderr, flush=True)

    def watch(self, stop, period=1.0):
        while not stop.wait(period):
            try:
                self.tick(time.monotonic())
            except Exception as e:
                print('logsync watch error:', repr(e), file=sys.stderr, flush=True)

    def _run(self, t, c, dry):
        try:
            with self.fc_lock:
                r = self.runner(t, c, self.local_dir, dry=dry, abort=lambda: self.armed() is True,
                                log=lambda m: print('logsync:', m, file=sys.stderr, flush=True), prog=self.prog)
            if not dry:
                self.prog.learn()
            self._set(state='done', uploaded=r['uploaded'], reason='', **({'want': r['want']} if dry else {}))
        except SyncError as e:
            self._set(state='error', reason=str(e))
        except Exception as e:
            print('logsync error:', repr(e), file=sys.stderr)
            self._set(state='error', reason='오류')
