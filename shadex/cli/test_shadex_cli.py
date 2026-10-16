"""shadex CLI 시험 — 가짜 백엔드(임의 포트)만 쓴다. 실제 4500·4590·4400·FC 포트에 붙지 않는다."""
import importlib.util
import json
import os
import socket
import sys
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('shadex_cli', HERE / 'shadex.py')
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)

ITEMS = [
    {'seq': 0, 'cmd': 22, 'frame': 3, 'lat': 35.1811, 'lon': 128.5538, 'alt': 10.0, 'params': [0, None, None, None]},
    {'seq': 1, 'cmd': 19, 'frame': 3, 'lat': 35.1812, 'lon': 128.5539, 'alt': 10.0, 'params': [5, 0, 0, None]},
    {'seq': 2, 'cmd': 21, 'frame': 3, 'lat': 35.1811, 'lon': 128.5538, 'alt': 0.0, 'params': [0, 0, 0, None]},
]
LIVE = {'live': True, 'link': 'USB', 'track': [1], 'messages': ['x'],
        'd': {'armed': False, 'mode': 'HOLD', 'volt': 16.2, 'batt_pct': 85, 'sats': 28, 'fix': 3, 'eph': 0.9,
              'alt': 12.3, 'groundspeed': 5.1, 'airspeed': 4.0, 'wp_total': 3, 'wp_seq': 1, 'mis_state': 3}}
LINK = {'mode': 'USB', 'active': 'ELRS', 'fallback': True,
        'links': {'USB': {'up': False, 'age': 9.0}, 'ELRS': {'up': True, 'age': 0.2}},
        'share': {'on': False, 'targets': []}}


class Fake:
    """경로별 응답을 정해 두고 받은 요청을 기록하는 백엔드."""

    def __init__(self, role='master', port=0):
        self.role = role
        self.reqs = []
        self.routes = {}
        self.state = json.loads(json.dumps(LIVE))
        self.link = json.loads(json.dumps(LINK))
        self.relay = False
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _go(self, method):
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                path = self.path.split('?')[0]
                fake.reqs.append((method, path, body))
                code, out = fake.handle(method, path, body, self.path)
                if isinstance(out, (bytes, str)):
                    data = out.encode() if isinstance(out, str) else out
                else:
                    data = json.dumps(out, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._go('GET')

            def do_POST(self):
                self._go('POST')

        self.srv = ThreadingHTTPServer(('127.0.0.1', port), H)
        self.srv.daemon_threads = True
        self.url = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    def count(self, method, path):
        return sum(1 for m, p, _ in list(self.reqs) if (m, p) == (method, path))

    def handle(self, method, path, body, full):
        if (method, path) in self.routes:
            return self.routes[(method, path)]
        if path == '/api/role':
            return 200, {'role': self.role}
        if self.role != 'master' and (method == 'POST' or path in ('/api/hb', '/api/relay', '/api/share')
                                      or path.startswith('/api/mission')):
            return 403, {'error': 'viewer'}
        if path == '/api/live/state':
            return 200, self.state
        if path == '/api/linkctl':
            if method == 'POST':
                self.link['mode'] = body['mode']
            return 200, self.link if self.role == 'master' else {'mode': 'view', 'active': 'USB', 'links': {}}
        if path == '/api/share':
            if method == 'POST':
                self.link['share']['on'] = body['on']
            return 200, self.link
        if path == '/api/relay':
            if method == 'POST':
                self.relay = body['on']
            return 200, {'on': self.relay}
        if path == '/api/hb':
            return 200, {'sending': True, 'last_alive_age': 0.4, 'sent': 9}
        if path == '/api/alive':
            return 200, {'ok': True}
        if path == '/api/missions':
            return 200, [{'name': '02-hover-test', 'count': 3}]
        if path == '/api/missions/02-hover-test':
            return 200, {'ok': True, 'name': '02-hover-test', 'items': ITEMS}
        if path == '/api/mission/check':
            return 200, {'ok': True, 'errors': [], 'warnings': []}
        if path == '/api/mission/upload':
            return 200, {'ok': True, 'readback_ok': True, 'diffs': [], 'prev_count': 2,
                         'commit': 'abc1234', 'push': 'done'}
        if path == '/api/logs':
            return 200, [{'name': 'a.ulg', 'disp': 'log_1', 'size': 2e6, 'when': '2026-10-13 10:00'}]
        return 404, {'error': 'not found'}


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setenv('SHADEX_URL', f.url)
    yield f
    f.close()


@pytest.fixture
def viewer(monkeypatch):
    f = Fake('viewer')
    monkeypatch.setenv('SHADEX_URL', f.url)
    yield f
    f.close()


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ---------- status ----------

def test_status_master(fake, capsys):
    assert cli.main(['status']) == 0
    out = capsys.readouterr().out
    for s in ('USB · WiFi (폴백)', 'WiFi ●', 'USB ○', '꺼짐', 'HOLD', '16.2 V · 85 %', '28기 · fix 3 · 오차 0.9 m',
              '12.3 m', '대지 5.1 · 대기 4.0 m/s', '2/3 · 진행 중', '송신 중', '공유', '중계'):
        assert s in out, s


def test_status_json_drops_track(fake, capsys):
    assert cli.main(['status', '--json']) == 0
    j = json.loads(capsys.readouterr().out)
    assert j['role'] == 'master' and j['hb']['sending'] and j['relay'] == {'on': False}
    assert 'track' not in j['state'] and 'messages' not in j['state']


def test_status_viewer_asks_only_visible(viewer, capsys):
    assert cli.main(['status']) == 0
    out = capsys.readouterr().out
    assert '보기 · USB' in out and '하트비트' not in out and '공유' not in out
    asked = {p for _, p, _ in viewer.reqs}
    assert not asked & {'/api/hb', '/api/share', '/api/relay'}


def test_status_no_telemetry(fake, capsys):
    fake.state = {'live': False, 'd': {}}
    fake.routes[('GET', '/api/linkctl')] = (503, {'error': 'link service unavailable'})
    assert cli.main(['status']) == 0
    out = capsys.readouterr().out
    assert '텔레메트리  없음' in out and '링크 서비스 없음' in out and '시동' not in out


def test_mission_line_states():
    assert cli.mission_line({}) == '없음'
    assert cli.mission_line({'wp_total': 3, 'mis_state': 5, 'wp_seq': 2}) == '3/3 · 완료'
    assert cli.mission_line({'wp_total': 3, 'mis_state': 4, 'wp_seq': 0}) == '1/3 · 일시정지'
    assert cli.mission_line({'wp_total': 3, 'mis_state': 2}) == '3개 · 시작 전'


# ---------- link · share · relay ----------

def test_link_view_and_set(fake, capsys):
    assert cli.main(['link']) == 0
    assert 'USB · WiFi' in capsys.readouterr().out
    assert cli.main(['link', 'wifi']) == 0
    assert ('POST', '/api/linkctl', {'mode': 'ELRS'}) in fake.reqs
    assert cli.main(['link', 'auto']) == 0
    assert fake.link['mode'] == 'auto'
    assert '자동 ·' in capsys.readouterr().out.splitlines()[-1]


def test_share_relay(fake, capsys):
    assert cli.main(['share']) == 0 and cli.main(['relay']) == 0
    assert capsys.readouterr().out.split('\n')[:2] == ['공유 끔', '중계 끔']
    assert cli.main(['share', 'on']) == 0 and cli.main(['relay', 'on']) == 0
    assert capsys.readouterr().out.split('\n')[:2] == ['공유 켬', '중계 켬']
    assert ('POST', '/api/share', {'on': True}) in fake.reqs and fake.relay is True
    assert cli.main(['relay', 'off', '--json']) == 0
    assert json.loads(capsys.readouterr().out) == {'on': False}


@pytest.mark.parametrize('argv', [['link', 'usb'], ['share', 'on'], ['relay'], ['mission', 'read'],
                                  ['mission', 'upload', '02', '--yes'], ['mission', 'check', '02'], ['check']])
def test_viewer_write_refused(viewer, capsys, argv):
    assert cli.main(argv) == 1
    assert '보기 전용' in capsys.readouterr().err
    assert viewer.count('POST', '/api/mission/upload') == 0


# ---------- mission ----------

def plan_file(tmp_path, items=ITEMS):
    f = tmp_path / 'x.plan'
    f.write_text(json.dumps(cli.items_to_plan(items)))
    return f


def test_plan_roundtrip(tmp_path):
    assert cli.plan_to_items(plan_file(tmp_path)) == ITEMS


def test_mission_read_and_out(fake, tmp_path, capsys):
    fake.routes[('GET', '/api/mission')] = (200, {'ok': True, 'items': ITEMS, 'count': 3, 'link': 'USB'})
    out = tmp_path / 'fc.plan'
    assert cli.main(['mission', 'read', '--out', str(out)]) == 0
    text = capsys.readouterr().out
    assert 'FC 미션 3개 · 링크 USB' in text and '호버' in text and '35.1812000' in text
    assert cli.plan_to_items(out) == ITEMS


def test_mission_list_show_by_number(fake, capsys):
    assert cli.main(['mission', 'list']) == 0
    assert '02-hover-test' in capsys.readouterr().out
    assert cli.main(['mission', 'show', '02']) == 0
    assert '이륙' in capsys.readouterr().out
    assert cli.main(['mission', 'show', 'hover-test']) == 0
    assert cli.main(['mission', 'show', 'nope']) == 1


def test_mission_check_errors_exit1(fake, capsys):
    fake.routes[('POST', '/api/mission/check')] = (200, {'ok': False, 'errors': ['0번 항목: 금지'], 'warnings': []})
    assert cli.main(['mission', 'check', '02']) == 1
    assert '오류  0번 항목: 금지' in capsys.readouterr().out


def test_upload_prompt_no_sends_nothing(fake, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr('builtins.input', lambda p: asked.append(p) or 'n')
    assert cli.main(['mission', 'upload', '02']) == 1
    assert asked and '[y/N]' in asked[0]
    assert fake.count('POST', '/api/mission/check') == 1
    assert fake.count('POST', '/api/mission/upload') == 0
    assert '취소' in capsys.readouterr().out


def test_upload_prompt_eof_is_no(fake, monkeypatch):
    def eof(p):
        raise EOFError
    monkeypatch.setattr('builtins.input', eof)
    assert cli.main(['mission', 'upload', '02']) == 1
    assert fake.count('POST', '/api/mission/upload') == 0


def test_upload_yes_sends_name(fake, monkeypatch, capsys):
    monkeypatch.setattr('builtins.input', lambda p: 'y')
    assert cli.main(['mission', 'upload', '02-hover-test']) == 0
    body = [b for m, p, b in fake.reqs if p == '/api/mission/upload'][0]
    assert body == {'items': ITEMS, 'name': '02-hover-test'}
    out = capsys.readouterr().out
    assert '되읽기 일치' in out and '이전 2 → 이후 3 · 커밋 abc1234 · 푸시 완료' in out


def test_upload_file_without_name_and_flag_yes(fake, tmp_path, monkeypatch):
    monkeypatch.setattr('builtins.input', lambda p: pytest.fail('물으면 안 된다'))
    assert cli.main(['mission', 'upload', str(plan_file(tmp_path)), '--yes']) == 0
    body = [b for m, p, b in fake.reqs if p == '/api/mission/upload'][0]
    assert body['name'] is None


def test_upload_armed_409(fake, capsys):
    fake.routes[('POST', '/api/mission/upload')] = (409, {'ok': False, 'error': 'armed'})
    assert cli.main(['mission', 'upload', '02', '--yes']) == 1
    assert '시동 중 — 업로드 거부' in capsys.readouterr().err


def test_upload_check_fail_never_asks(fake, monkeypatch):
    fake.routes[('POST', '/api/mission/check')] = (200, {'ok': False, 'errors': ['x'], 'warnings': []})
    monkeypatch.setattr('builtins.input', lambda p: pytest.fail('물으면 안 된다'))
    assert cli.main(['mission', 'upload', '02', '--yes']) == 1
    assert fake.count('POST', '/api/mission/upload') == 0


def test_upload_readback_mismatch_exit1(fake, capsys):
    fake.routes[('POST', '/api/mission/upload')] = (200, {'ok': True, 'readback_ok': False, 'diffs': ['1번 alt'],
                                                          'prev_count': 3, 'commit': None, 'push': 'pending'})
    assert cli.main(['mission', 'upload', '02', '--yes']) == 1
    assert '되읽기 불일치 1' in capsys.readouterr().out


def test_mission_save(fake, tmp_path, capsys):
    fake.routes[('POST', '/api/missions/save')] = (200, {'ok': True, 'name': '03-new'})
    assert cli.main(['mission', 'save', 'new', str(plan_file(tmp_path))]) == 0
    assert [b for m, p, b in fake.reqs if p == '/api/missions/save'][0] == {'name': 'new', 'items': ITEMS}
    assert 'missions/03-new.plan' in capsys.readouterr().out


# ---------- check ----------

def ndjson(verdict, code):
    lines = [{'t': 'start', 'groups': [{'name': 'power', 'label': '전원'}]},
             {'t': 'prog', 'progress': {'power': 1.0}},
             {'t': 'group', 'group': {'name': 'power', 'verdict': 'GO' if code == 0 else 'NO GO', 'items': []}},
             {'t': 'done', 'verdict': verdict, 'exit': code,
              'groups': [{'name': 'power', 'items': [{'level': 'blk' if code else 'ok', 'name': '전압',
                                                      'detail': '낮음'}]}]}]
    return ''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in lines)


@pytest.mark.parametrize('verdict,code', [('GO', 0), ('NO-GO', 1), ('확인 후 판단', 2)])
def test_check_exit_codes(fake, capsys, verdict, code):
    fake.routes[('POST', '/api/preflight/stream')] = (200, ndjson(verdict, code))
    assert cli.main(['check', '-t', '3']) == code
    out = capsys.readouterr().out
    assert '전원' in out and '판정  ' + verdict in out
    assert ('✗ 전원 · 전압 — 낮음' in out) == bool(code)
    assert [p for m, p, b in fake.reqs if p == '/api/preflight/stream']


def test_check_busy_and_truncated(fake, capsys):
    fake.routes[('POST', '/api/preflight/stream')] = (409, {'error': 'preflight running'})
    assert cli.main(['check']) == 1
    assert '점검이 이미 도는 중' in capsys.readouterr().err
    fake.routes[('POST', '/api/preflight/stream')] = (200, '{"t":"start","groups":[]}\n')
    assert cli.main(['check']) == 1


def test_logs(fake, capsys):
    assert cli.main(['logs']) == 0
    assert 'log_1' in capsys.readouterr().out


# ---------- run ----------

class FakeProc:
    """spawn_backend 가 돌려주는 Popen 흉내 — 가짜 백엔드를 띄우고 terminate 로 끈다."""

    def __init__(self, role, port, armed=False):
        self.f = Fake(role, port)
        self.f.state['d']['armed'] = armed
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        if self.returncode is None:
            self.f.close()
            self.returncode = -15

    kill = terminate

    def wait(self, timeout=None):
        return self.returncode


def start_runner(monkeypatch, role='master', armed=False):
    port = free_port()
    monkeypatch.setenv('SHADEX_URL', 'http://127.0.0.1:%d' % port)
    procs = []

    def spawn(r):
        procs.append(FakeProc(r, port, armed))
        return procs[-1]
    lines = []
    r = cli.Runner(role, spawn_backend=spawn, spawn_tracker=lambda: FakeProc('viewer', 0),
                   alive_period=0.05, status_period=0.2, out=lines.append)
    res = {}
    t = threading.Thread(target=lambda: res.setdefault('rc', r.run()), daemon=True)
    t.start()
    end = time.time() + 5
    while not procs or procs[0].f.count('POST', '/api/alive') < 1 and role == 'master' or not lines:
        assert time.time() < end, 'runner 가 안 떴다'
        time.sleep(0.02)
    return r, t, procs, lines, res


def test_run_alive_period_and_stop(monkeypatch):
    r, t, procs, lines, res = start_runner(monkeypatch)
    time.sleep(0.5)
    n = procs[0].f.count('POST', '/api/alive')
    assert 6 <= n <= 14, n                      # 0.05 초 주기
    assert any('하트비트 송신 중' in l for l in lines)
    r.request_stop()
    t.join(3)
    assert not t.is_alive() and res['rc'] == 0
    assert procs[0].returncode is not None      # 백엔드가 꺼졌다
    n = r.alive_sent
    time.sleep(0.3)
    assert r.alive_sent == n                    # alive 가 멈췄다


def test_run_alive_not_blocked_by_slow_status(monkeypatch):
    slow = cli.Runner.status_line

    def status_line(self):
        time.sleep(0.6)                         # 트래커가 늦게 답하는 상황
        return slow(self)
    monkeypatch.setattr(cli.Runner, 'status_line', status_line)
    r, t, procs, lines, res = start_runner(monkeypatch)
    n = procs[0].f.count('POST', '/api/alive')
    time.sleep(0.5)
    assert procs[0].f.count('POST', '/api/alive') - n >= 5
    r.request_stop()
    t.join(3)


def test_run_armed_needs_second_stop(monkeypatch):
    r, t, procs, lines, res = start_runner(monkeypatch, armed=True)
    r.request_stop()
    time.sleep(0.4)
    assert t.is_alive()
    assert any('약 10초 뒤 RTL' in l for l in lines)
    n = procs[0].f.count('POST', '/api/alive')
    time.sleep(0.2)
    assert procs[0].f.count('POST', '/api/alive') > n   # 경고 뒤에도 하트비트 유지
    r.request_stop()
    t.join(3)
    assert not t.is_alive() and procs[0].returncode is not None


def test_run_viewer_no_alive_and_tracker(monkeypatch):
    r, t, procs, lines, res = start_runner(monkeypatch, role='viewer')
    time.sleep(0.3)
    assert procs[0].f.count('POST', '/api/alive') == 0
    assert len(r.procs) == 2                    # 보기 트래커 + 백엔드
    r.request_stop()
    t.join(3)
    assert all(p.poll() is not None for p in r.procs)


def test_run_refuses_when_backend_up(fake, capsys):
    called = []
    r = cli.Runner('master', spawn_backend=lambda role: called.append(role))
    with pytest.raises(cli.Fail, match='이미 떠 있다'):
        r.run()
    assert not called and fake.count('POST', '/api/alive') == 0


# ---------- 임시 백엔드 ----------

FAKE_SERVER = textwrap.dedent('''
    import json, os, sys
    from http.server import BaseHTTPRequestHandler, HTTPServer
    port = int(sys.argv[sys.argv.index('--port') + 1])
    open(os.environ['PIDFILE'], 'w').write('%d %s' % (os.getpid(), os.environ.get('SHADEX_ROLE')))
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            body = {'/api/role': {'role': os.environ['SHADEX_ROLE']},
                    '/api/missions': [{'name': '01-a', 'count': 1}]}.get(self.path, {})
            if self.path == '/api/alive':
                open(os.environ['PIDFILE'] + '.alive', 'w').write('x')
            d = json.dumps(body).encode()
            self.send_response(200); self.send_header('Content-Length', str(len(d))); self.end_headers()
            self.wfile.write(d)
        do_POST = do_GET
    HTTPServer(('127.0.0.1', port), H).serve_forever()
''')


def test_temp_backend_started_and_stopped(tmp_path, monkeypatch, capsys):
    script = tmp_path / 'fake_server.py'
    script.write_text(FAKE_SERVER)
    pidfile = tmp_path / 'pid'
    port = free_port()
    monkeypatch.setenv('SHADEX_URL', 'http://127.0.0.1:%d' % port)
    monkeypatch.setenv('PIDFILE', str(pidfile))
    monkeypatch.setenv('SHADEX_ROLE', 'viewer')
    monkeypatch.setattr(cli, 'PYTHON', sys.executable)
    monkeypatch.setattr(cli, 'SERVER', str(script))
    assert cli.main(['mission', 'list']) == 0
    assert '01-a' in capsys.readouterr().out
    pid, role = pidfile.read_text().split()
    assert role == 'viewer'
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid), 0)                    # 명령이 끝나면 꺼져 있다
    assert not (tmp_path / 'pid.alive').exists()  # 임시 백엔드에는 alive 를 안 보낸다
    assert cli.backend_up() is None


def test_temp_backend_fails(tmp_path, monkeypatch, capsys):
    script = tmp_path / 'dead.py'
    script.write_text('import sys; sys.exit(3)\n')
    monkeypatch.setenv('SHADEX_URL', 'http://127.0.0.1:%d' % free_port())
    monkeypatch.setattr(cli, 'PYTHON', sys.executable)
    monkeypatch.setattr(cli, 'SERVER', str(script))
    assert cli.main(['status']) == 1
    assert '백엔드를 못 띄웠다' in capsys.readouterr().err
