#!/usr/bin/env python3
"""SHADEX CLI — 앱의 기능을 터미널에서.

🔴 모든 일은 백엔드 HTTP(기본 127.0.0.1:4500, 환경변수 SHADEX_URL)로만 한다 — FC·링크 포트에 직접 붙지 않는다.
   백엔드가 떠 있으면(앱 실행 중) 그것을 쓰고, 없으면 그 명령 하나 동안만 임시 백엔드를 띄웠다 끈다.
   임시 백엔드에는 alive 를 보내지 않는다 — 지상국 하트비트가 나가지 않는다.
   `shadex run` 만 alive 를 보낸다 (창 없는 앱).
"""
import argparse
import contextlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON = str(ROOT / '.venv' / 'bin' / 'python') if (ROOT / '.venv' / 'bin' / 'python').exists() else sys.executable
SERVER = str(ROOT / 'shadex' / 'backend' / 'server.py')
TRACKER = str(ROOT / 'web' / 'live' / 'mav_live.py')
PREFETCH = str(ROOT / 'shadex' / 'tools' / 'prefetch_tiles.py')
RIM3 = os.environ.get('SHADEX_MASTER_IP', '100.117.47.105')
VIEW_HTTP = 4420                      # 보기 트래커 — main.js 와 같다
WAIT_BACKEND = 15.0
ALIVE_PERIOD = 1.0
STATUS_PERIOD = 5.0

LINK_ARG = {'auto': 'auto', 'usb': 'USB', 'wifi': 'ELRS', 'elrs': 'ELRS'}
LINK_NAME = {'auto': '자동', 'USB': 'USB', 'ELRS': 'WiFi', 'view': '보기'}
MIS_STATE = {2: '시작 전', 3: '진행 중', 4: '일시정지', 5: '완료'}
CMD_NAME = {16: '경유', 19: '호버', 21: '착륙', 22: '이륙', 84: 'VTOL 이륙', 85: 'VTOL 착륙'}
ERRORS = {
    'viewer': '보기 전용 — 이 PC 에서는 할 수 없다',
    'tracker unavailable': '트래커 없음',
    'link service unavailable': '링크 서비스 없음',
    'no heartbeat': 'FC 하트비트 없음',
    'armed': '시동 중 — 거부',
    'busy': '다른 미션 작업 중',
    'preflight running': '점검이 이미 도는 중',
}


class Fail(Exception):
    """사용자에게 보여 줄 한 줄 + 종료코드."""

    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


class Down(Exception):
    pass


def base():
    return os.environ.get('SHADEX_URL', 'http://127.0.0.1:4500').rstrip('/')


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # localhost 에 프록시를 타지 않는다


def _parse(raw):
    try:
        return json.loads(raw or b'null')
    except ValueError:
        return None


def call(method, path, body=None, timeout=10):
    """(status, json). 백엔드에 못 붙으면 Down."""
    data = json.dumps(body).encode() if body is not None else (b'' if method == 'POST' else None)
    req = urllib.request.Request(base() + path, data=data, method=method,
                                 headers={'Content-Type': 'application/json', 'X-SHADEX': '1'})
    try:
        with _opener.open(req, timeout=timeout) as r:
            return r.status, _parse(r.read())
    except urllib.error.HTTPError as e:
        return e.code, _parse(e.read())
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        raise Down(str(e))


def err_text(code, j):
    e = (j or {}).get('error') if isinstance(j, dict) else None
    if code == 403:
        return ERRORS['viewer']
    return ERRORS.get(e, e or 'HTTP %d' % code)


def need(code, j, ok=(200,)):
    """성공 응답의 JSON. 아니면 Fail."""
    if code not in ok:
        raise Fail(err_text(code, j))
    return j


def backend_up():
    try:
        code, j = call('GET', '/api/role', timeout=2)
    except Down:
        return None
    return j.get('role') if code == 200 and isinstance(j, dict) else None


def env_role():
    return 'viewer' if os.environ.get('SHADEX_ROLE') == 'viewer' else 'master'


def port():
    return urllib.parse.urlparse(base()).port or 4500


def backend_env(role):
    env = dict(os.environ, SHADEX_ROLE=role)
    if role == 'viewer':
        env['SHADEX_TRACKER'] = 'http://127.0.0.1:%d' % VIEW_HTTP
    return env


def spawn_backend(role):
    return subprocess.Popen([PYTHON, SERVER, '--port', str(port())], cwd=str(ROOT),
                            env=backend_env(role), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_backend(proc, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc.poll() is not None:
            return False
        if backend_up():
            return True
        time.sleep(0.2)
    return False


def stop_proc(p):
    if p is None or p.poll() is not None:
        return
    p.terminate()
    try:
        p.wait(5)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


@contextlib.contextmanager
def backend():
    """떠 있는 백엔드의 role. 없으면 임시 백엔드를 이 블록 동안만 띄운다 (alive 없음 = 하트비트 없음)."""
    role = backend_up()
    if role:
        yield role
        return
    role = env_role()
    p = spawn_backend(role)
    try:
        if not wait_backend(p, WAIT_BACKEND):
            raise Fail('백엔드를 못 띄웠다 (%s)' % base())
        yield role
    finally:
        stop_proc(p)


def out_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


# ---------- status ----------

def _f(v, fmt='%.1f'):
    return '—' if v is None else fmt % v


def link_line(lk):
    if not isinstance(lk, dict) or 'mode' not in lk:
        return '링크 서비스 없음'
    act = lk.get('active')
    s = '%s · %s' % (LINK_NAME.get(lk['mode'], lk['mode']), LINK_NAME.get(act, act) if act else '없음')
    if lk.get('fallback'):
        s += ' (폴백)'
    ups = '  '.join('%s %s' % (LINK_NAME[k], '●' if (lk.get('links') or {}).get(k, {}).get('up') else '○')
                    for k in ('USB', 'ELRS'))
    return '%s   %s' % (s, ups)


def mission_line(d):
    total, ms, cur = d.get('wp_total'), d.get('mis_state'), d.get('wp_seq')
    if not total:
        return '없음'
    if ms == 5:
        return '%d/%d · 완료' % (total, total)
    if ms == 2:
        return '%d개 · 시작 전' % total
    return '%d/%d · %s' % ((cur or 0) + 1, total, MIS_STATE.get(ms, '—'))


def status_rows(s):
    rows = [('역할', s['role'])]
    rows.append(('링크', link_line(s.get('link'))))
    st = s.get('state')
    if not isinstance(st, dict) or not st.get('live'):
        rows.append(('텔레메트리', '없음' if isinstance(st, dict) else '트래커 없음'))
    else:
        d = st.get('d') or {}
        rows += [
            ('시동', '켜짐' if d.get('armed') else '꺼짐'),
            ('비행모드', d.get('mode') or '—'),
            ('배터리', '%s V · %s %%' % (_f(d.get('volt')), _f(d.get('batt_pct'), '%d'))),
            ('GPS', '%s기 · fix %s · 오차 %s m' % (_f(d.get('sats'), '%d'), _f(d.get('fix'), '%d'),
                                                 _f(d.get('eph')))),
            ('고도', '%s m' % _f(d.get('alt'))),
            ('속도', '대지 %s · 대기 %s m/s' % (_f(d.get('groundspeed')), _f(d.get('airspeed')))),
            ('미션', mission_line(d)),
        ]
    if s['role'] == 'master':
        hb, share, relay = s.get('hb'), s.get('share'), s.get('relay')
        rows.append(('하트비트', '—' if not isinstance(hb, dict) else ('송신 중' if hb.get('sending') else '멈춤')))
        sh = (share or {}).get('share') if isinstance(share, dict) else None
        rows.append(('공유', '—' if not isinstance(sh, dict) else ('켬' if sh.get('on') else '끔')))
        rows.append(('중계', '—' if not isinstance(relay, dict) or 'on' not in relay
                     else ('켬' if relay['on'] else '끔')))
    return rows


def gather_status(role):
    def get(path):
        try:
            code, j = call('GET', path, timeout=5)
        except Down:
            return None
        return j if code == 200 else None
    st = get('/api/live/state?track=0')
    if isinstance(st, dict):
        st = {k: v for k, v in st.items() if k not in ('track', 'messages')}
    s = {'role': role, 'state': st, 'link': get('/api/linkctl')}
    if role == 'master':       # viewer 는 백엔드가 403 — 묻지도 않는다
        s.update(hb=get('/api/hb'), share=get('/api/share'), relay=get('/api/relay'))
    return s


def _width(s):
    return sum(2 if ord(c) >= 0x1100 else 1 for c in s)


def print_rows(rows):
    w = max(_width(k) for k, _ in rows)
    for k, v in rows:
        print('%s  %s' % (k + ' ' * (w - _width(k)), v))


def cmd_status(a, role):
    while True:
        s = gather_status(role)
        if a.json:
            out_json(s)
        else:
            if a.watch and sys.stdout.isatty():
                sys.stdout.write('\033[H\033[J')
            print_rows(status_rows(s))
        if not a.watch:
            return 0
        sys.stdout.flush()
        time.sleep(a.watch)


# ---------- link · share · relay ----------

def cmd_link(a, role):
    if a.mode is None:
        code, j = call('GET', '/api/linkctl')
    else:
        code, j = call('POST', '/api/linkctl', {'mode': LINK_ARG[a.mode]})
    j = need(code, j)
    if a.json:
        out_json(j)
    else:
        print(link_line(j))
    return 0


def cmd_toggle(a, role, path, label):
    if a.on is None:
        code, j = call('GET', path)
    else:
        code, j = call('POST', path, {'on': a.on == 'on'})
    j = need(code, j)
    on = (j.get('share') or {}).get('on') if path == '/api/share' else j.get('on')
    if a.json:
        out_json(j)
    else:
        print('%s %s' % (label, '켬' if on else '끔'))
    return 0


# ---------- mission ----------

def plan_to_items(path):
    """QGC .plan → 백엔드 api 항목 (missionlib.plan_items_to_api 와 같은 모양)."""
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise Fail('%s: 못 읽었다 (%s)' % (path, e))
    if not isinstance(d, dict) or d.get('fileType') != 'Plan':
        raise Fail('%s: QGC .plan 이 아니다' % path)
    out = []
    for i, it in enumerate(d.get('mission', {}).get('items', [])):
        if it.get('type', 'SimpleItem') != 'SimpleItem' or len(it.get('params') or []) != 7:
            raise Fail('%s: %d번 항목은 단순 항목이 아니다' % (path, i))
        p = it['params']
        out.append({'seq': i, 'cmd': it['command'], 'frame': it.get('frame', 3),
                    'lat': p[4], 'lon': p[5], 'alt': p[6], 'params': p[:4]})
    return out


def items_to_plan(items):
    """api 항목 → .plan (missionlib.to_plan 과 같은 모양)."""
    out = [{'autoContinue': True, 'command': it['cmd'], 'doJumpId': i + 1, 'frame': it['frame'],
            'params': (list(it.get('params') or []) + [None] * 4)[:4] + [it['lat'], it['lon'], it['alt']],
            'type': 'SimpleItem'} for i, it in enumerate(items)]
    home = out[0]['params'][4:7] if out else [0, 0, 0]
    return {'fileType': 'Plan',
            'geoFence': {'circles': [], 'polygons': [], 'version': 2},
            'groundStation': 'QGroundControl',
            'mission': {'cruiseSpeed': 15, 'firmwareType': 12, 'globalPlanAltitudeMode': 1,
                        'hoverSpeed': 5, 'items': out, 'plannedHomePosition': home,
                        'vehicleType': 20, 'version': 2},
            'rallyPoints': {'points': [], 'version': 2}, 'version': 1}


def print_items(items):
    print('%3s  %-6s %7s  %11s  %12s  %5s' % ('번호', '명령', '고도', '위도', '경도', '호버초'))
    for it in items:
        p = it.get('params') or []
        hover = p[0] if it['cmd'] == 19 and p and p[0] is not None else None
        print('%4d  %-6s %7s  %11s  %12s  %6s' % (
            it.get('seq', 0), CMD_NAME.get(it['cmd'], str(it['cmd'])), _f(it.get('alt')),
            _f(it.get('lat'), '%.7f'), _f(it.get('lon'), '%.7f'), _f(hover, '%g')))


def resolve(arg):
    """(items, name). name 은 저장소 missions/ 의 것일 때만 — 업로드 기록·파일 갱신에 쓴다."""
    if arg.endswith('.plan') or os.sep in arg:
        if Path(arg).is_file():
            return plan_to_items(arg), None
        if os.sep in arg:
            raise Fail('%s: 파일이 없다' % arg)
    names = [m['name'] for m in need(*call('GET', '/api/missions'))]
    stem = arg[:-5] if arg.endswith('.plan') else arg
    # 정확한 이름, 아니면 번호(02)나 번호 뺀 이름(hover-test)
    hits = [n for n in names if n == stem] or [n for n in names if stem in n.split('-', 1)]
    if len(hits) != 1:
        raise Fail('미션 「%s」 %s' % (arg, '을 못 찾았다' if not hits else '이 여럿이다: ' + ', '.join(hits)))
    code, j = call('GET', '/api/missions/' + urllib.parse.quote(hits[0]))
    return need(code, j)['items'], hits[0]


def check_items(items):
    code, j = call('POST', '/api/mission/check', {'items': items})
    return need(code, j)


def print_check(c):
    for e in c.get('errors') or []:
        print('오류  ' + e)
    for w in c.get('warnings') or []:
        print('경고  ' + w)
    print('검사 통과' if c.get('ok') else '검사 실패')


def cmd_mission(a, role):
    sub = a.msub
    if sub == 'read':
        code, j = call('GET', '/api/mission', timeout=90)
        j = need(code, j)
        if a.out:
            Path(a.out).write_text(json.dumps(items_to_plan(j['items']), indent=4) + '\n', encoding='utf-8')
        if a.json:
            out_json(j)
        else:
            print('FC 미션 %d개 · 링크 %s' % (j.get('count', len(j['items'])), j.get('link') or '—'))
            print_items(j['items'])
            if a.out:
                print('저장 ' + a.out)
        return 0
    if sub == 'list':
        code, j = call('GET', '/api/missions')
        j = need(code, j)
        if a.json:
            out_json(j)
        else:
            for m in j:
                print('%-32s %s개' % (m['name'], '?' if m.get('count') is None else m['count']))
        return 0
    if sub == 'show':
        items, name = resolve(a.target)
        if a.json:
            out_json({'name': name, 'items': items})
        else:
            print_items(items)
        return 0
    if sub == 'check':
        items, _ = resolve(a.target)
        c = check_items(items)
        if a.json:
            out_json(c)
        else:
            print_check(c)
        return 0 if c.get('ok') else 1
    if sub == 'save':
        items = plan_to_items(a.file)
        code, j = call('POST', '/api/missions/save', {'name': a.name, 'items': items})
        j = need(code, j)
        if a.json:
            out_json(j)
        else:
            print('저장 missions/%s.plan' % j['name'])
        return 0
    if sub == 'upload':
        return mission_upload(a, role)
    raise Fail('미션 명령: read · list · show · check · upload · save')


def mission_upload(a, role):
    items, name = resolve(a.target)
    c = check_items(items)
    if not a.json:
        print_items(items)
        print_check(c)
    if not c.get('ok'):
        if a.json:
            out_json(c)
        return 1
    if not a.yes:
        try:
            ans = input('%s %d개를 FC 에 올릴까요? [y/N] ' % (name or a.target, len(items)))
        except EOFError:
            ans = ''
        if ans.strip().lower() not in ('y', 'yes'):
            print('취소')
            return 1
    code, j = call('POST', '/api/mission/upload', {'items': items, 'name': name}, timeout=180)
    if code == 409 and (j or {}).get('error') == 'armed':
        raise Fail('시동 중 — 업로드 거부')
    if code != 200 or not (j or {}).get('ok'):
        for e in (j or {}).get('errors') or []:
            print('오류  ' + e)
        raise Fail(err_text(code, j) if code != 200 else (j.get('error') or '업로드 실패'))
    if a.json:
        out_json(j)
        return 0 if j.get('readback_ok') else 1
    diffs = j.get('diffs') or []
    print('되읽기 일치' if j.get('readback_ok') else '되읽기 불일치 %d' % len(diffs))
    for d in diffs:
        print('  ' + (d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)))
    push = {'pending': '푸시 대기', 'done': '푸시 완료', 'failed': '푸시 실패'}.get(j.get('push'), '')
    print('이전 %s → 이후 %d%s%s' % (j.get('prev_count', '—'), len(items),
                                  ' · 커밋 ' + j['commit'] if j.get('commit') else '',
                                  ' · ' + push if push else ''))
    if j.get('record_error'):
        print('기록 실패  ' + j['record_error'])
    return 0 if j.get('readback_ok') else 1


# ---------- check ----------

V_CODE = {'GO': 0, 'NO-GO': 1}


def cmd_check(a, role):
    req = urllib.request.Request('%s/api/preflight/stream?t=%g' % (base(), a.t), data=b'{}', method='POST',
                                 headers={'Content-Type': 'application/json', 'X-SHADEX': '1'})
    try:
        r = _opener.open(req, timeout=a.t + 60)
    except urllib.error.HTTPError as e:
        raise Fail(err_text(e.code, _parse(e.read())))
    except (urllib.error.URLError, OSError) as e:
        raise Down(str(e))
    labels, done = {}, None
    with r:
        for raw in r:
            ev = _parse(raw)
            if not isinstance(ev, dict):
                continue
            t = ev.get('t')
            if t == 'start':
                labels = {g['name']: g.get('label', g['name']) for g in ev.get('groups', [])}
            elif t == 'group' and not a.json:
                g = ev['group']
                print('%-6s %s' % (g.get('verdict', '—'), labels.get(g['name'], g['name'])), flush=True)
            elif t == 'done':
                done = ev
    if done is None:
        raise Fail('점검 결과를 못 받았다')
    if a.json:
        out_json(done)
    else:
        if done.get('error'):
            print(done['error'])
        for g in done.get('groups', []):
            for it in g.get('items', []):
                if it.get('level') in ('blk', 'warn'):
                    print('  %s %s · %s — %s' % ('✗' if it['level'] == 'blk' else '!',
                                                labels.get(g['name'], g['name']), it.get('name'),
                                                it.get('detail') or ''))
        print('판정  ' + str(done.get('verdict')))
    return done.get('exit', V_CODE.get(done.get('verdict'), 2))


# ---------- logs · tiles ----------

def cmd_logs(a, role):
    code, j = call('GET', '/api/logs', timeout=30)
    j = need(code, j)
    if a.json:
        out_json(j)
        return 0
    for it in j:
        print('%-16s  %-40s %6.1f MB' % (it.get('when') or '—', it.get('disp') or it.get('name'),
                                         (it.get('size') or 0) / 1e6))
    return 0


def cmd_tiles(a, role):
    args = [sys.executable, PREFETCH, '--lat', str(a.lat), '--lon', str(a.lon),
            '--radius-km', str(a.radius_km), '--zoom', a.zoom]
    return subprocess.call(args, cwd=str(ROOT))


# ---------- run (창 없는 앱) ----------

def tailscale_ip():
    try:
        return subprocess.run(['tailscale', 'ip', '-4'], capture_output=True, text=True,
                              timeout=5).stdout.split()[0]
    except (OSError, IndexError, subprocess.SubprocessError):
        return None


def spawn_tracker():
    """보기 전용 트래커 — main.js startTracker 와 같은 인자·환경."""
    ip = tailscale_ip()
    if not ip:
        raise Fail('Tailscale 주소를 못 찾았다 — rim3 공유를 받을 수 없다')
    env = dict(os.environ, LIVE_ALLOW_SRC=RIM3, LIVE_BACKPACK_AUTOBIND='0', LIVE_ELRS_PORTS='14552')
    return subprocess.Popen([PYTHON, TRACKER, '--http', str(VIEW_HTTP), '--listen', '%s:14551' % ip,
                             '--listen', '%s:14552' % ip], cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL)


def spawn_run_backend(role):
    """main.js startBackend 와 같은 인자·환경. 출력은 그대로 터미널로."""
    return subprocess.Popen([PYTHON, SERVER, '--port', str(port())], cwd=str(ROOT),
                            env=backend_env(role), stdin=subprocess.DEVNULL)


class Runner:
    """백엔드(+viewer 면 보기 트래커)를 띄우고, master 면 ALIVE_PERIOD 마다 alive 를 보낸다.

    🔴 stop 요청이 와도 master 가 시동 중이면 한 번은 경고만 하고 계속한다 — 두 번째에 끝낸다.
       끝나면 alive 가 멈추고 백엔드가 꺼져 지상국 하트비트가 끊긴다 (FC 는 약 10초 뒤 RTL).
    """

    def __init__(self, role, spawn_backend=spawn_run_backend, spawn_tracker=spawn_tracker,
                 alive_period=None, status_period=None, wait=None, out=print):
        self.role = role
        self.spawn_backend = spawn_backend
        self.spawn_tracker = spawn_tracker
        self.alive_period = alive_period or ALIVE_PERIOD
        self.status_period = status_period or STATUS_PERIOD
        self.wait = wait or WAIT_BACKEND
        self.out = out
        self.wake = threading.Event()
        self.alive_stop = threading.Event()
        self.stops = 0
        self.warned = False
        self.alive_sent = 0
        self.procs = []

    def request_stop(self, *_):
        self.stops += 1
        self.wake.set()

    def armed(self):
        try:
            code, j = call('GET', '/api/live/state?track=0', timeout=2)
        except Down:
            return False
        return bool(code == 200 and isinstance(j, dict) and (j.get('d') or {}).get('armed'))

    def _should_stop(self):
        if not self.stops:
            return False
        if self.role != 'master' or self.warned and self.stops >= 2:
            return True
        if not self.armed():
            return True
        if not self.warned:
            self.warned = True
            self.stops = 1
            self.out('🔴 시동 중 — 끝내면 지상국 하트비트가 멈춰 약 10초 뒤 RTL. 끝내려면 한 번 더 Ctrl-C')
        return False

    def _alive_loop(self):
        # 🔴 따로 돈다 — 상태 조회가 트래커를 몇 초 기다려도 alive 가 3초 끊겨 하트비트가 멈추면 안 된다.
        while True:
            try:
                call('POST', '/api/alive', timeout=2)
                self.alive_sent += 1
            except Down:
                pass
            if self.alive_stop.wait(self.alive_period):
                return

    def status_line(self):
        s = gather_status(self.role)
        st = s.get('state') or {}
        d = st.get('d') or {}
        lk = s.get('link') or {}
        act = lk.get('active')
        parts = [time.strftime('%H:%M:%S'),
                 '링크 ' + (LINK_NAME.get(act, act) if act else '없음'),
                 '시동 ' + ('—' if not st.get('live') else ('켜짐' if d.get('armed') else '꺼짐'))]
        if self.role == 'master':
            parts.append('하트비트 ' + ('송신 중' if (s.get('hb') or {}).get('sending') else '멈춤'))
        return ' · '.join(parts), s

    def run(self, json_out=False):
        if backend_up():
            raise Fail('백엔드가 이미 떠 있다 (앱 실행 중?) — %s' % base())
        alive = None
        try:
            if self.role == 'viewer':
                self.procs.append(self.spawn_tracker())
            be = self.spawn_backend(self.role)
            self.procs.append(be)
            if not wait_backend(be, self.wait):
                raise Fail('백엔드가 %g초 안에 뜨지 않았다' % self.wait)
            self.out('SHADEX %s · %s' % (self.role, base()))
            if self.role == 'master':
                alive = threading.Thread(target=self._alive_loop, daemon=True)
                alive.start()
            next_status = 0.0
            while True:
                if self._should_stop():
                    break
                if be.poll() is not None:
                    raise Fail('백엔드가 종료됐다 (code %s)' % be.returncode)
                now = time.monotonic()
                if now >= next_status:
                    next_status = now + self.status_period
                    line, s = self.status_line()
                    self.out(json.dumps(s, ensure_ascii=False) if json_out else line)
                self.wake.wait(min(self.alive_period, self.status_period))
                self.wake.clear()
        finally:
            self.alive_stop.set()
            if alive is not None:
                alive.join(5)
            for p in reversed(self.procs):
                stop_proc(p)
        return 0


def cmd_run(a):
    role = 'viewer' if a.viewer else env_role()
    r = Runner(role)
    old = {s: signal.signal(s, r.request_stop) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        return r.run(a.json)
    finally:
        for s, h in old.items():
            signal.signal(s, h)


# ---------- main ----------

def parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='JSON 출력')
    ap = argparse.ArgumentParser(prog='shadex', description='SHADEX CLI — 백엔드(127.0.0.1:4500)를 거친다',
                                 parents=[common])
    sp = ap.add_subparsers(dest='cmd', required=True)

    p = sp.add_parser('status', parents=[common], help='링크·시동·모드·배터리·GPS·미션·하트비트')
    p.add_argument('-w', '--watch', nargs='?', type=float, const=2.0, default=None, metavar='초')
    p = sp.add_parser('link', parents=[common], help='링크 보기·선택')
    p.add_argument('mode', nargs='?', choices=sorted(LINK_ARG))
    for n in ('share', 'relay'):
        p = sp.add_parser(n, parents=[common], help={'share': '외부 공유', 'relay': '웹 중계'}[n])
        p.add_argument('on', nargs='?', choices=('on', 'off'))

    p = sp.add_parser('mission', parents=[common], help='미션')
    ms = p.add_subparsers(dest='msub', required=True)
    q = ms.add_parser('read', parents=[common], help='FC 미션 읽기')
    q.add_argument('--out', metavar='파일.plan')
    ms.add_parser('list', parents=[common], help='missions/ 목록')
    for n, h in (('show', '보기'), ('check', '검사')):
        q = ms.add_parser(n, parents=[common], help=h)
        q.add_argument('target', metavar='파일.plan|이름')
    q = ms.add_parser('upload', parents=[common], help='FC 에 올리기 (확인 후)')
    q.add_argument('target', metavar='파일.plan|이름')
    q.add_argument('--yes', action='store_true', help='묻지 않고 올린다')
    q = ms.add_parser('save', parents=[common], help='missions/ 에 번호 붙여 저장')
    q.add_argument('name')
    q.add_argument('file', metavar='파일.plan')

    p = sp.add_parser('check', parents=[common], help='비행 전 점검 (0 GO · 1 NO-GO · 2 확인 필요)')
    p.add_argument('-t', type=float, default=6.0, metavar='초')
    sp.add_parser('logs', parents=[common], help='로그 목록')
    p = sp.add_parser('tiles', parents=[common], help='지도 타일')
    ts = p.add_subparsers(dest='tsub', required=True)
    q = ts.add_parser('prefetch', parents=[common], help='비행장 타일 미리 저장')
    q.add_argument('--lat', type=float, default=35.1811)
    q.add_argument('--lon', type=float, default=128.5538)
    q.add_argument('--radius-km', type=float, default=2.0)
    q.add_argument('--zoom', default='14-19')
    p = sp.add_parser('run', parents=[common], help='창 없이 앱 실행 (master 면 지상국 하트비트)')
    p.add_argument('--viewer', action='store_true')
    return ap


CMDS = {
    'status': cmd_status, 'link': cmd_link, 'mission': cmd_mission, 'check': cmd_check, 'logs': cmd_logs,
    'share': lambda a, r: cmd_toggle(a, r, '/api/share', '공유'),
    'relay': lambda a, r: cmd_toggle(a, r, '/api/relay', '중계'),
}


def main(argv=None):
    a = parser().parse_args(argv)
    a.json = getattr(a, 'json', False)
    try:
        if a.cmd == 'run':
            return cmd_run(a)
        if a.cmd == 'tiles':
            return cmd_tiles(a, None)
        with backend() as role:
            return CMDS[a.cmd](a, role)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return e.code
    except Down as e:
        print('백엔드 연결 끊김 (%s)' % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
