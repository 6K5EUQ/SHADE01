#!/usr/bin/env python3
"""FC 로그 → 랩서버. SHADE01 `tools/flightsync/flightsync` 의 규칙을 그대로 옮긴 것이다.

    FC 목록 ↔ 랩서버 대조(집합 차이) → 없는 것만 받기(1MB 미만 제외) → 온전성 검사 →
    랩서버 업로드 → 랩서버에서 야외 판정(지상시험·즉시 disarm·실내·읽기 실패는 지운다) → 번호 부여

근거·실측은 SHADE01 의 FLIGHT-SYNC.md 와 flightsync 주석이 정본이다. 다른 점만 적는다:

- FC 는 이 PC(rim3) 에 USB 로 붙어 있다 — FC 도구(fcfetch·fclist)를 ssh 없이 여기서 돌린다.
- 🔴 FC 에는 **읽기만** 한다 (MAVFTP ls·get, LOG_REQUEST_LIST). 쓰기·재부팅 없음.
- 🔴 시리얼 포트는 브리지가 쥐고 있다. 멈췄으면 **어떻게 끝나든** 되살린다 (finally).
- 🔴 서버 주소는 코드에 없다 — 런타임에 `$SHADE01_ROOT/web/tools/hosts.conf` 를 읽는다.
- `.tlog` 업로드·`--verify` 다수결·`--all` 은 옮기지 않았다.
"""
import contextlib
import datetime as dt
import glob
import io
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
CONF = ROOT / 'web' / 'tools' / 'hosts.conf'
QGCLOG = ROOT / 'tools' / 'qgclog'
BRIDGE_UNIT = 'shade-bridge.service'
FC_DEV = '/dev/serial/by-id/usb-Auterion*v6C*-if00'   # fcfetch 기본값과 같은 이 기체 FC
# FC 에 붙는 경로, 우선순위 "경로@보레이트,…" ("usb" = 위 by-id). 기체 Pi5 는 "/dev/ttyAMA0@921600,usb" —
# GPS2 UART 로 받고, UART 로 FC 가 안 보일 때만 USB (2026-11-06 사용자 결정).
FC_DEVICES = os.environ.get('SHADEX_FC_DEVICES', 'usb')
# 브리지 서비스를 다루는 명령. rim3 는 user 서비스, Pi5 는 system 서비스라 "sudo -n systemctl".
BRIDGE_CTL = os.environ.get('SHADEX_BRIDGE_CTL', 'systemctl --user').split()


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
CONF_KEYS = ('SERVER', 'SERVER_LOGS', 'SERVER_VENV', 'SERVER_REPO', 'PUBLIC_URL', 'FC_VENV',
             'PRUNED_FILE', 'JUDGED_FILE', 'KEEP_FILE', 'SERVER_UNIT')
_DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_SRV_DAY = re.compile(r'log_\d+_(\d{4})-(\d{1,2})-(\d{1,2})-')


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

    @staticmethod
    def _run(args, input=None, timeout=120):
        try:
            p = subprocess.run(args, input=input, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, ''
        return p.returncode, p.stdout + p.stderr

    # FC — 읽기만
    def fc_present(self):
        return any(os.path.exists(p) if p else glob.glob(FC_DEV) for p, _ in self.devs)

    def fc(self, *args, timeout=900):
        """fcfetch·fclist 를 우선 경로로 돌린다. FC 에 아예 못 붙었으면(「err=」 없이 실패) 다음 경로로."""
        order = [self.dev] + [i for i in range(len(self.devs)) if i != self.dev]
        for i in order:
            path, baud = self.devs[i]
            dev = ['--device', path, '--baud', str(baud)] if path else []
            rc, out = self._run([self.py, str(QGCLOG / args[0])] + list(args[1:]) + dev, timeout=timeout)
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

    def put(self, paths, remote_dir):
        dest = '%s:%s/' % (self.c['SERVER'], remote_dir)
        # --ignore-existing 은 안전장치다 — 다시 받은 사본이 정본을 덮으면 안 된다
        rc, _ = self._run(['rsync', '-a', '--ignore-existing'] + [str(p) for p in paths] + [dest], timeout=1800)
        if rc == 127:
            rc, _ = self._run(['scp', '-q', '-o', 'BatchMode=yes'] + [str(p) for p in paths] + [dest], timeout=1800)
        return rc == 0

    def health(self):
        url = self.c.get('PUBLIC_URL')
        if not url:
            return True
        try:
            with urllib.request.urlopen(url.rstrip('/') + '/api/health', timeout=20) as r:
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


def run_sync(t, c, local_dir, dry=False, min_mb=MIN_MB, log=print, sleep=time.sleep, clock=time.monotonic):
    """한 번 돈다. 반환 {'uploaded': n, 'want': [...]}. 실패는 SyncError(짧은 사유)."""
    logs, srv = rq(c['SERVER_LOGS']), c['SERVER']
    local_dir = Path(local_dir)
    stopped = False
    scratch = tempfile.mkdtemp(prefix='shadex-sync.')
    try:
        # 1 FC 준비 — 브리지가 포트를 놓을 때까지 (상한 15초)
        if t.bridge('is-active'):
            if not t.bridge('stop'):
                raise SyncError('링크 점유')
            stopped = True
            log('브리지 정지')
        t0 = clock()
        while t.port_holder():
            if clock() - t0 >= 15:
                raise SyncError('링크 점유')
            sleep(1)

        # 2 FC 목록 ↔ 랩서버 대조
        root, ok = _retry(lambda: t.fc('fcfetch.py', 'ls', timeout=120), lambda r: 'err=0' in r[1], sleep=sleep)
        if not ok:
            raise SyncError('FC 없음')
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
        lines, failed = [], 0
        for d in dirs:
            r, ok = _retry(lambda: t.fc('fcfetch.py', 'ls', '/fs/microsd/log/' + d, timeout=120),
                           lambda r: 'err=' in r[1], sleep=sleep)
            if not ok:
                failed += 1
                log('%s 목록 조회 실패' % d)
                continue
            lines += parse_files(r[1], d)
        if failed and not lines:          # 조회 실패를 「로그 없음」으로 바꾸지 않는다
            raise SyncError('FC 목록 실패')
        rc, pruned = t.srv('cat %s 2>/dev/null | cut -f1' % rq(c['PRUNED_FILE']), timeout=60)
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
        for l in want:
            name, mb, d = l.split('\t')
            dest = local_dir / ('%s_%s' % (d, name))
            if dest.exists():
                fetched.append(dest)
                continue
            r, ok = _retry(lambda: t.fc('fcfetch.py', 'get', '/fs/microsd/log/%s/%s' % (d, name), str(dest)),
                           lambda r: r[0] == 0, sleep=sleep)
            if ok:
                fetched.append(dest)
                suspect.append(dest)
                log('받음 %s %sMB' % (dest.name, mb))
            else:
                log('받기 실패 %s' % dest.name)
        entries = os.path.join(scratch, 'entries.json')
        if fetched or need_num:
            if t.fc('fclist.py', '--save', entries, timeout=300)[0] != 0 or not os.path.exists(entries):
                entries = None
                log('엔트리 번호 못 받음')
        else:
            entries = None

        # 4 온전성 — flightsync 처럼 알리기만 한다
        for p in suspect:
            if not t.logcheck(p):
                log('깨진 로그 %s' % p.name)
    finally:
        if stopped:
            ok = t.bridge('start')
            log('브리지 복구' if ok else '브리지 복구 실패')
        if dry:
            shutil.rmtree(scratch, ignore_errors=True)

    try:
        # 5 랩서버로 업로드
        up = [p for p in fetched if p.exists()]
        if up:
            if t.srv('mkdir -p %s' % logs, timeout=60)[0] != 0 or not t.put(up, c['SERVER_LOGS']):
                raise SyncError('업로드 실패')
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
        return {'uploaded': len(uploaded - deleted), 'want': want}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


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
        self.st = {'state': 'idle', 'uploaded': 0, 'reason': ''}
        self.thread = None

    def status(self):
        with self.lock:
            return dict(self.st)

    def _set(self, **kw):
        with self.lock:
            self.st.update(kw)

    def start(self, dry=False, wait=False):
        with self.lock:
            if self.st['state'] == 'running':
                return dict(self.st)
            self.st = {'state': 'running', 'uploaded': 0, 'reason': ''}
        try:
            a = self.armed()
            if a is None:
                raise SyncError('상태 불명')
            if a:
                raise SyncError('시동 중')
            c = self.conf or read_conf()
            t = self.transport or Transport(c)
            if not t.fc_present():
                raise SyncError('FC 없음')
        except SyncError as e:
            self._set(state='error', reason=str(e))
            return self.status()
        self.thread = threading.Thread(target=self._run, args=(t, c, dry), daemon=True)
        self.thread.start()
        if wait:
            self.thread.join()
        return self.status()

    def _run(self, t, c, dry):
        try:
            r = self.runner(t, c, self.local_dir, dry=dry, log=lambda m: print('logsync:', m, file=sys.stderr, flush=True))
            self._set(state='done', uploaded=r['uploaded'], reason='', **({'want': r['want']} if dry else {}))
        except SyncError as e:
            self._set(state='error', reason=str(e))
        except Exception as e:
            print('logsync error:', repr(e), file=sys.stderr)
            self._set(state='error', reason='오류')
