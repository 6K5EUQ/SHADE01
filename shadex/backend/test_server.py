import json
import socket
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
import server as S  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def serve(srv):
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture
def tracker():
    class T(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith('/api/logs'):
                body = {'logs': [{'name': 'a.ulg'}, {'name': 'b.ulg'}]}
            elif self.path == '/api/live/state':
                body = {'d': {'armed': False}}
            else:
                self.send_response(404)
                self.end_headers()
                return
            b = json.dumps(body).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = serve(ThreadingHTTPServer(('127.0.0.1', 0), T))
    yield f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()


@pytest.fixture
def env(tmp_path, tracker):
    static = tmp_path / 'pub'
    static.mkdir()
    (static / 'cockpit.html').write_text('<html>cockpit</html>')
    (static / 'app.css').write_text('body{}')
    (tmp_path / 'secret.txt').write_text('nope')
    clock = Clock()
    sent = []
    runs = []

    def run(args, timeout=10):
        runs.append(args)
        if args[2] == 'is-active':
            return (0, 'active') if state['on'] else (3, 'inactive')
        state['on'] = args[2] == 'start'
        return 0, ''

    state = {'on': False}
    ctx = S.Ctx(static=static, tracker=tracker, hb_send=lambda: sent.append(1), clock=clock,
                cache=tmp_path / 'tiles', fetch=lambda url: b'', run=run,
                preflight_cmd=lambda t: [sys.executable, '-c',
                                         'import time;print("{\\"a\\":1}",flush=True);time.sleep(0.5);print("{\\"b\\":2}")'])
    srv = serve(S.make_server(ctx, '127.0.0.1', 0))
    base = f'http://127.0.0.1:{srv.server_address[1]}'
    yield type('E', (), dict(base=base, ctx=ctx, clock=clock, sent=sent, runs=runs, state=state,
                             tmp=tmp_path))
    srv.shutdown()


def get(url):
    try:
        with urllib.request.urlopen(url) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def post(url, body=b'{}'):
    req = urllib.request.Request(url, data=body, method='POST')
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_static(env):
    assert get(env.base + '/cockpit') == (200, b'<html>cockpit</html>')
    assert get(env.base + '/app.css')[0] == 200
    assert get(env.base + '/nope.js')[0] == 404


def test_static_traversal(env):
    for p in ('/../secret.txt', '/%2e%2e/secret.txt', '/..%2fsecret.txt'):
        assert get(env.base + p)[0] in (403, 404)
    s = socket.create_connection(('127.0.0.1', int(env.base.rsplit(':', 1)[1])))
    s.sendall(b'GET /../secret.txt HTTP/1.0\r\n\r\n')
    assert b'nope' not in s.recv(4096)
    s.close()


def test_logs_normalized_to_array(env):
    code, body = get(env.base + '/api/logs')
    assert code == 200 and json.loads(body) == [{'name': 'a.ulg'}, {'name': 'b.ulg'}]


def test_proxy_and_tracker_down(env):
    assert json.loads(get(env.base + '/api/live/state')[1]) == {'d': {'armed': False}}
    env.ctx.tracker = 'http://127.0.0.1:1'
    assert get(env.base + '/api/live/state')[0] == 503
    assert get(env.base + '/api/logs')[0] == 503


def test_heartbeat_watchdog():
    clock, sent = Clock(), []
    hb = S.Heartbeat(lambda: sent.append(1), clock)
    assert not hb.tick() and sent == []          # alive 없음
    hb.alive()
    assert hb.tick() and hb.tick()                # 알리브 직후
    clock.t += 3.0
    assert hb.tick()                              # 정확히 3초는 아직
    clock.t += 0.1
    assert not hb.tick() and len(sent) == 3       # 3초 넘으면 멈춤
    hb.alive()
    assert hb.tick() and len(sent) == 4           # 다시 살아남


def test_alive_and_hb_endpoint(env):
    assert json.loads(get(env.base + '/api/hb')[1]) == {'sending': False, 'last_alive_age': None,
                                                        'sent': 0}
    assert post(env.base + '/api/alive')[0] == 200
    env.ctx.hb.tick()
    d = json.loads(get(env.base + '/api/hb')[1])
    assert d['sending'] is True and d['sent'] == 1 and d['last_alive_age'] == 0
    env.clock.t += 5
    assert json.loads(get(env.base + '/api/hb')[1])['sending'] is False


def test_gcs_heartbeat_packet():
    from pymavlink import mavutil
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(('127.0.0.1', 0))
    rx.settimeout(2)
    S.udp_gcs_sender('127.0.0.1', rx.getsockname()[1])()
    data, _ = rx.recvfrom(512)
    m = mavutil.mavlink.MAVLink(None).parse_char(data)
    assert (m.get_srcSystem(), m.get_srcComponent()) == (255, 190)
    assert m.type == mavutil.mavlink.MAV_TYPE_GCS
    assert m.autopilot == mavutil.mavlink.MAV_AUTOPILOT_INVALID
    assert m.base_mode == 0 and m.system_status == mavutil.mavlink.MAV_STATE_ACTIVE
    rx.close()


def test_tiles_cache_hit_and_offline(env):
    calls = []

    def fetch(url):
        calls.append(url)
        return b'JPEGDATA'

    env.ctx.fetch = fetch
    assert get(env.base + '/tiles/16/54000/25000') == (200, b'JPEGDATA')
    assert (env.tmp / 'tiles/16/54000/25000.jpg').read_bytes() == b'JPEGDATA'
    assert get(env.base + '/tiles/16/54000/25000') == (200, b'JPEGDATA')
    assert len(calls) == 1 and calls[0].endswith('/tile/16/25000/54000')  # {z}/{y}/{x}

    def offline(url):
        raise OSError('offline')

    env.ctx.fetch = offline
    assert get(env.base + '/tiles/16/1/1')[0] == 404
    assert get(env.base + '/tiles/16/54000/25000')[0] == 200  # 캐시는 오프라인에도
    assert get(env.base + '/tiles/x/1/1')[0] == 404


def test_relay_with_fake_subprocess(env):
    assert json.loads(get(env.base + '/api/relay')[1]) == {'on': False}
    assert json.loads(post(env.base + '/api/relay', b'{"on":true}')[1]) == {'on': True}
    assert ['systemctl', '--user', 'start', 'shade-livepush'] in env.runs
    assert json.loads(post(env.base + '/api/relay', b'{"on":false}')[1]) == {'on': False}
    assert ['systemctl', '--user', 'stop', 'shade-livepush'] in env.runs
    assert post(env.base + '/api/relay', b'{}')[0] == 400


def test_preflight_stream_and_409(env):
    code, body = post(env.base + '/api/preflight/stream?t=3')
    assert code == 200 and body.split() == [b'{"a":1}', b'{"b":2}']
    assert env.ctx.pf_lock.acquire(blocking=False)
    try:
        assert post(env.base + '/api/preflight/stream?t=3')[0] == 409
    finally:
        env.ctx.pf_lock.release()
    assert post(env.base + '/api/preflight/stream?t=abc')[0] == 400
