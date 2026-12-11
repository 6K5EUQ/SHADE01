import json
import os
import socket
import sys
import threading
import time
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


PINS = []          # 가짜 트래커가 받은 /api/link 요청
TSTATE = {}        # 가짜 트래커 /api/state 응답 — 비어 있으면 404 (트래커가 모른다)


@pytest.fixture
def tracker():
    PINS.clear()
    TSTATE.clear()

    class T(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith('/api/link?'):
                PINS.append(self.path)
                body = {'pin': None, 'link': 'USB'}
            elif self.path.startswith('/api/logs'):
                body = {'logs': [{'name': 'a.ulg'}, {'name': 'b.ulg'}]}
            elif self.path == '/api/live/state':
                body = {'d': {'armed': False}}
            elif self.path.startswith('/api/state') and TSTATE:
                body = dict(TSTATE)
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
                                         'import time;print("{\\"a\\":1}",flush=True);time.sleep(0.5);print("{\\"b\\":2}")'],
                linkctl='http://127.0.0.1:1', web='http://127.0.0.1:9')
    S._web_logs.update(at=None, info={})
    S._tile_miss.clear()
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


APP_HDR = {'Content-Type': 'application/json', 'X-SHADEX': '1'}


def post(url, body=b'{}', headers=APP_HDR):
    req = urllib.request.Request(url, data=body, method='POST', headers=headers)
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
    assert code == 200 and json.loads(body) == [{'name': 'a.ulg', 'num': None, 'title': 'a'},
                                                {'name': 'b.ulg', 'num': None, 'title': 'b'}]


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
                                                        'sent': 0, 'last_sent_age': None,
                                                        'thread_alive': False}
    assert post(env.base + '/api/alive')[0] == 200
    env.ctx.hb.tick()
    d = json.loads(get(env.base + '/api/hb')[1])
    assert d['sending'] is True and d['sent'] == 1 and d['last_alive_age'] == 0 and d['last_sent_age'] == 0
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
    env.ctx.fetch = fetch
    assert get(env.base + '/tiles/16/1/1')[0] == 404 and len(calls) == 1     # 못 받은 타일은 60초 안 묻는다
    assert get(env.base + '/tiles/16/54000/25000')[0] == 200  # 캐시는 오프라인에도
    assert get(env.base + '/tiles/x/1/1')[0] == 404


def test_vworld_kept_on_disk(env):
    calls = []

    def fetch(url):
        calls.append(url)
        return b'B3DM'

    env.ctx.vw_fetch = fetch
    assert get(env.base + '/vw/cdn/TDServer/a/b.b3dm') == (200, b'B3DM')
    assert calls == ['https://cdn.vworld.kr/TDServer/a/b.b3dm']
    assert (env.tmp / 'vworld/cdn/TDServer/a/b.b3dm').read_bytes() == b'B3DM'
    env.ctx.vw_fetch = lambda url: (_ for _ in ()).throw(OSError('offline'))
    assert get(env.base + '/vw/cdn/TDServer/a/b.b3dm') == (200, b'B3DM')   # 오프라인에도
    env.ctx.vw_fetch = fetch
    assert get(env.base + '/vw/cdn/T/$S_1_4_from_tileset.json') == (200, b'B3DM')
    env.ctx.vw_fetch = lambda url: (_ for _ in ()).throw(OSError('offline'))
    assert get(env.base + '/vw/api/req/x.jpeg')[0] == 404
    assert get(env.base + '/vw/cdn/../x')[0] == 404
    assert get(env.base + '/vw/evil/x')[0] == 404


def test_share_with_fake_subprocess(env):
    assert json.loads(get(env.base + '/api/share')[1]) == {'on': False}
    assert json.loads(post(env.base + '/api/share', b'{"on":true}')[1]) == {'on': True}
    assert ['systemctl', '--user', 'start', 'shade-livepush'] in env.runs
    assert json.loads(post(env.base + '/api/share', b'{"on":false}')[1]) == {'on': False}
    assert ['systemctl', '--user', 'stop', 'shade-livepush'] in env.runs
    assert post(env.base + '/api/share', b'{}')[0] == 400


def test_preflight_stream_and_409(env):
    code, body = post(env.base + '/api/preflight/stream?t=3')
    assert code == 200 and body.split() == [b'{"a":1}', b'{"b":2}']
    assert env.ctx.pf_lock.acquire(blocking=False)
    try:
        assert post(env.base + '/api/preflight/stream?t=3')[0] == 409
    finally:
        env.ctx.pf_lock.release()
    assert post(env.base + '/api/preflight/stream?t=abc')[0] == 400


@pytest.fixture
def linksvc():
    """가짜 링크 서비스 — GET /state · POST /select (실제 4590 은 안 건드린다)."""
    st = {'mode': 'auto'}

    def state():
        return {'mode': st['mode'], 'active': 'ELRS' if st['mode'] == 'ELRS' else 'USB',
                'links': {'USB': {'up': True, 'age': 0.1}, 'ELRS': {'up': True, 'age': 0.2}}}

    class L(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _reply(self, code, d):
            b = json.dumps(d).encode()
            self.send_response(code)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == '/state':
                return self._reply(200, state())
            self._reply(404, {})

        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path != '/select' or d.get('mode') not in ('auto', 'USB', 'ELRS'):
                return self._reply(400, {'error': 'bad'})
            st['mode'] = d['mode']
            self._reply(200, state())

    srv = serve(ThreadingHTTPServer(('127.0.0.1', 0), L))
    yield f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()


def test_linkctl_unavailable(env):
    assert get(env.base + '/api/linkctl')[0] == 503
    assert post(env.base + '/api/linkctl', b'{"mode":"USB"}')[0] == 503
    assert PINS == []


def test_linkctl_proxy_and_tracker_pin(env, linksvc):
    env.ctx.linkctl = linksvc
    code, body = get(env.base + '/api/linkctl')
    d = json.loads(body)
    assert code == 200 and d['mode'] == 'auto' and d['active'] == 'USB'
    assert set(d['links']) == {'USB', 'ELRS'}

    code, body = post(env.base + '/api/linkctl', b'{"mode":"ELRS"}')
    assert code == 200 and json.loads(body)['mode'] == 'ELRS'
    assert PINS == ['/api/link?pin=ELRS']
    assert json.loads(get(env.base + '/api/linkctl')[1])['active'] == 'ELRS'

    post(env.base + '/api/linkctl', b'{"mode":"auto"}')
    assert PINS[-1] == '/api/link?pin=auto'

    for bad in (b'{"mode":"usb"}', b'{}', b'nope', b'{"mode":null}'):
        assert post(env.base + '/api/linkctl', bad)[0] == 400
    assert len(PINS) == 2


def test_linkctl_tracker_down_still_selects(env, linksvc):
    env.ctx.linkctl = linksvc
    env.ctx.tracker = 'http://127.0.0.1:1'
    code, body = post(env.base + '/api/linkctl', b'{"mode":"USB"}')
    assert code == 200 and json.loads(body)['mode'] == 'USB'


def test_csrf_guard(env):
    """남의 웹페이지가 보내는 쓰기는 거부한다 — 헤더·Content-Type·Origin·Host 하나라도 어긋나면 403."""
    url = env.base + '/api/alive'
    assert post(url)[0] == 200
    assert post(url, headers={'Content-Type': 'application/json'})[0] == 403          # X-SHADEX 없음
    assert post(url, headers={'Content-Type': 'text/plain', 'X-SHADEX': '1'})[0] == 403
    assert post(url, headers={**APP_HDR, 'Origin': 'https://evil.example'})[0] == 403
    assert post(url, headers={**APP_HDR, 'Origin': env.base})[0] == 200
    assert post(url, headers={**APP_HDR, 'Host': 'evil.example:4500'})[0] == 403     # DNS 재바인딩
    assert get(env.base + '/cockpit')[0] == 200


def test_local_host():
    assert S.local_host('127.0.0.1:4500') and S.local_host('localhost') and S.local_host('[::1]:4500')
    assert not S.local_host('evil.example:4500') and not S.local_host(None)
    assert S.local_origin(None) and S.local_origin('http://127.0.0.1:4500')
    assert not S.local_origin('https://127.0.0.1:4500') and not S.local_origin('http://evil.example')


def test_rtl_burst_repeats():
    sent, naps = [], []
    S.rtl_burst(sent.append, 3, 0.5, naps.append)
    assert sent == [0, 1, 2] and naps == [0.5, 0.5]


def test_rtl_gate():
    """앱 RTL 은 링크가 끊겼을 때만 — ELRS 가 살아 있으면 409, 링크 서비스·보낼 링크가 없으면 503."""
    assert S.rtl_gate(None)[0] == 503
    up = {'links': {'LTE': {'up': True, 'open': True}, 'ELRS': {'up': True, 'open': True}}}
    assert S.rtl_gate(up)[0] == 409
    lost = {'links': {'LTE': {'up': False, 'open': True}, 'ELRS': {'up': False, 'open': True}}}
    assert S.rtl_gate(lost) == (None, '', ['LTE', 'ELRS'])
    elrs_lost = {'links': {'LTE': {'up': True, 'open': True}, 'ELRS': {'up': False, 'open': False}}}
    assert S.rtl_gate(elrs_lost) == (None, '', ['LTE'])
    closed = {'links': {'LTE': {'up': False, 'open': False}, 'ELRS': {'up': False, 'open': False}}}
    assert S.rtl_gate(closed)[0] == 503


def test_rtl_endpoint(env, monkeypatch):
    """RTL — 앱만 (X-SHADEX), 같은 명령을 되풀이해 보낸다. 보낼 길이 없으면 503. 보낸 뒤 FC 모드로 확인한다."""
    monkeypatch.setattr(S, 'RTL_GAP', 0)
    monkeypatch.setattr(S, 'RTL_CONFIRM_S', 0.3)
    url = env.base + '/api/rtl'
    assert post(url)[0] == 503
    sent = []
    env.ctx.rtl_send = sent.append
    code, body = post(url)
    assert code == 503 and '링크 서비스 없음' in json.loads(body)['error']        # 링크 서비스가 없다 — 안 보낸다
    assert sent == []
    monkeypatch.setattr(S, 'rtl_gate', lambda st: (None, '', ['LTE']))
    assert post(url, headers={'Content-Type': 'application/json'})[0] == 403        # 남의 웹페이지
    code, body = post(url)
    assert code == 200 and json.loads(body) == {'ok': True, 'via': ['LTE'], 'confirmed': False}   # 하행 없음 — 확인 못 함
    TSTATE.update(live=True, d={'mode': 'AUTO.RTL'})
    assert json.loads(post(url)[1])['confirmed'] is True
    for _ in range(50):
        if len(sent) == 2 * S.RTL_REPEAT:
            break
        time.sleep(0.02)
    assert sent == list(range(S.RTL_REPEAT)) * 2


def test_udp_rtl_sender_packs_command_long():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(('127.0.0.1', 0))
    rx.settimeout(2)
    try:
        S.udp_rtl_sender('127.0.0.1', rx.getsockname()[1])(2)
        from pymavlink import mavutil
        m = mavutil.mavlink.MAVLink(None).parse_char(rx.recv(512))
        assert m.get_type() == 'COMMAND_LONG' and m.command == mavutil.mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH
        assert (m.target_system, m.target_component, m.confirmation) == (1, 1, 2)
        assert (m.get_srcSystem(), m.get_srcComponent()) == (255, 190)
    finally:
        rx.close()


# ---------- 원격 앱 (ku·gram) ----------

def _peer(env, peers=('127.0.0.1',)):
    env.ctx.peers = set(peers)
    srv = serve(S.make_server(env.ctx, '127.0.0.1', 0, peer=True))
    return srv, f'http://127.0.0.1:{srv.server_address[1]}'


def _get(url, headers):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read(), r.headers.get('Content-Encoding')
    except urllib.error.HTTPError as e:
        return e.code, e.read(), None


def test_peer_entry_guard(env):
    """rim3 의 원격 입구: 허용한 주소 + X-SHADEX + /api 만. alive(하트비트)·브라우저·정적 파일은 거부."""
    srv, pb = _peer(env)
    try:
        h = {'X-SHADEX': '1'}
        assert _get(pb + '/api/hb', h)[0] == 200
        assert _get(pb + '/api/hb', {})[0] == 403                                   # 헤더 없음
        assert _get(pb + '/api/hb', {**h, 'Origin': 'http://evil.example'})[0] == 403  # 브라우저
        assert _get(pb + '/cockpit', h)[0] == 403                                   # 정적 파일 안 준다
        assert post(pb + '/api/alive', headers={**APP_HDR})[0] == 403               # 🔴 하트비트는 rim3 창만
        assert env.ctx.hb.age() is None
        code, body, enc = _get(pb + '/api/logs', {**h, 'Accept-Encoding': 'gzip'})
        assert code == 200
    finally:
        srv.shutdown()
    srv, pb = _peer(env, peers=('100.99.120.110',))                                  # 이 주소는 목록에 없다
    try:
        assert _get(pb + '/api/hb', {'X-SHADEX': '1'})[0] == 403
    finally:
        srv.shutdown()


def test_rim3_peer_entry_refuses_fc_writes(env):
    """rim3(fc_control) 의 원격 입구: 미션·파라미터·피토·링크 선택·링크 고정은 403 — FC 쓰기는 rim3 창만."""
    assert env.ctx.fc_control
    srv, pb = _peer(env)
    try:
        h = {'X-SHADEX': '1'}
        for path in ('/api/mission', '/api/mission/params', '/api/pitot', '/api/link?pin=USB'):
            code, body = _get(pb + path, h)[:2]
            assert code == 403 and json.loads(body)['error'] == 'rim3 앱에서만', path
        for path in ('/api/mission/upload', '/api/mission/params', '/api/pitot', '/api/linkctl', '/api/rtl'):
            code, body = post(pb + path, b'{"items":[], "mode":"USB"}')
            assert code == 403 and json.loads(body)['error'] == 'rim3 앱에서만', path
        assert _get(pb + '/api/hb', h)[0] == 200                                    # 보기는 그대로
    finally:
        srv.shutdown()


def test_peer_gzip_big_json(env, monkeypatch):
    """원격 입구는 큰 JSON 을 gzip 으로 보낸다 (rim3 업링크 절약)."""
    import gzip
    env.ctx.peers = {'127.0.0.1'}
    big = {'logs': [{'name': 'log_%d_2026-8-25-18-11-28.ulg' % i} for i in range(200)]}
    H = S.make_handler(env.ctx, peer=True)
    monkeypatch.setattr(H, '_tracker', lambda self, pathq: (200, json.dumps(big).encode(), 'application/json'))
    srv = serve(ThreadingHTTPServer(('127.0.0.1', 0), H))
    try:
        code, body, enc = _get(f'http://127.0.0.1:{srv.server_address[1]}/api/logs',
                               {'X-SHADEX': '1', 'Accept-Encoding': 'gzip'})
        assert code == 200 and enc == 'gzip'
        assert len(json.loads(gzip.decompress(body))) == 200
    finally:
        srv.shutdown()


def test_remote_role_forwards_to_master(env, tmp_path):
    """ku·gram·sw 앱 백엔드: /api 는 master(Pi5)로, alive 는 어디로도, 로그 목록은 웹에서."""
    psrv, pb = _peer(env)

    class Web(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            b = json.dumps([{'name': 'log_98_2026-8-25-18-11-28.ulg'}]).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    web = serve(ThreadingHTTPServer(('127.0.0.1', 0), Web))
    static = tmp_path / 'rpub'
    static.mkdir()
    (static / 'cockpit.html').write_text('<html>remote</html>')
    rctx = S.Ctx(static=static, role='remote', master=pb, web=f'http://127.0.0.1:{web.server_address[1]}',
                 cache=tmp_path / 'rtiles', fetch=lambda url: b'')
    assert rctx.mission is False and rctx.logsync is False                      # FC 와 말하지 않는다
    rsrv = serve(S.make_server(rctx, '127.0.0.1', 0))
    rb = f'http://127.0.0.1:{rsrv.server_address[1]}'
    try:
        assert json.loads(get(rb + '/api/role')[1])['role'] == 'remote'
        assert get(rb + '/cockpit') == (200, b'<html>remote</html>')              # 화면은 이 PC 것
        assert post(rb + '/api/alive')[0] == 200 and env.ctx.hb.age() is None     # rim3 하트비트를 안 살린다
        env.ctx.hb.alive()
        assert json.loads(get(rb + '/api/hb')[1])['sending'] is True              # rim3 하트비트 상태를 보여 준다
        code, body = post(rb + '/api/share', b'{"on": true}')
        assert code == 200 and json.loads(body)['on'] is True and env.state['on']  # 쓰기도 rim3 에서 실행
        sent = []
        env.ctx.rtl_send = sent.append
        env.ctx.fc_control = False                                                  # 원격 앱의 master 는 Pi5
        code, body = post(rb + '/api/rtl')
        assert code == 403 and json.loads(body)['error'] == 'rim3 앱에서만' and sent == []   # 🔴 RTL 은 rim3 앱만
        rows = json.loads(get(rb + '/api/logs')[1])
        assert rows[0]['title'].startswith('log_98 · 2026-08-25 18:11')            # 로그 목록은 웹에서
        assert post(rb + '/api/share', b'{"on": true}', headers={'Content-Type': 'application/json'})[0] == 403  # 이 PC 의 CSRF 막기는 그대로
    finally:
        rsrv.shutdown(); psrv.shutdown(); web.shutdown()


def test_remote_role_master_down(tmp_path):
    rctx = S.Ctx(static=tmp_path, role='remote', master='http://127.0.0.1:9', cache=tmp_path / 't', fetch=lambda u: b'')
    rsrv = serve(S.make_server(rctx, '127.0.0.1', 0))
    try:
        assert get(f'http://127.0.0.1:{rsrv.server_address[1]}/api/live/state')[0] == 503
    finally:
        rsrv.shutdown()


def test_logs_filled_from_web(env):
    """트래커 목록에 없는 판정·시간·고도를 웹 목록에서 이름으로 채운다."""
    S._web_logs.update(at=__import__('time').monotonic(), info={'a.ulg': {'badge': 'flight', 'duration': 61.0, 'alt_max': 12.3}})
    rows = {r['name']: r for r in json.loads(get(env.base + '/api/logs')[1])}
    assert rows['a.ulg']['badge'] == 'flight' and rows['a.ulg']['alt_max'] == 12.3
    assert 'badge' not in rows['b.ulg']


def test_link_bars():
    st = {'links': {'USB': {'up': False}, 'LTE': {'up': True}, 'ELRS': {'up': True, 'dbm': -85}}}
    lte = {'ok': True, 'rtt': 180, 'rsrp': -95}
    assert S.link_bars(st, lte) == [{'kind': 'LTE', 'q': 3}, {'kind': 'ELRS', 'q': 3}]
    st['links']['USB']['up'] = True
    assert S.link_bars(st, {'ok': True, 'rtt': 2500, 'rsrp': -70}) == [{'kind': 'USB', 'q': 5}]   # USB 면 USB 하나만
    assert S.link_bars(None, {'ok': True, 'rtt': 100, 'rsrp': None}) == [{'kind': 'LTE', 'q': 5}]   # 원격 앱
    assert S.link_bars(None, {'ok': False}) == []
    # FC 가 Pi5 에 USB 로 꽂힘 — LTE 가 살아 있을 때만 USB 표시
    pi = {'ok': True, 'rtt': 100, 'rsrp': None, 'fc_usb': True}
    assert S.link_bars(None, pi) == [{'kind': 'USB', 'q': 5}]
    assert S.link_bars(None, dict(pi, ok=False)) == []
    assert S.link_bars(None, dict(pi, fc_usb=False)) == [{'kind': 'LTE', 'q': 5}]
    st2 = {'links': {'USB': {'up': False}, 'LTE': {'up': False}, 'ELRS': {'up': True, 'dbm': -60}}}
    assert S.link_bars(st2, pi) == [{'kind': 'ELRS', 'q': 5}]
    st2['links']['LTE']['up'] = True
    assert [b['kind'] for b in S.link_bars(st2, pi)] == ['USB']
    assert (S.q_dbm(-60), S.q_dbm(-75), S.q_dbm(-105), S.q_dbm(None)) == (5, 4, 1, None)


def test_logsync_forwarded_without_local_fc(env, tmp_path):
    """rim3 에 FC USB 가 없으면 로그 올리기 GET·POST 를 Pi5 백엔드로 넘기고 응답 모양을 그대로 돌려준다."""
    seen = []

    class Pi(S.BaseHTTPRequestHandler):
        def _r(self):
            n = int(self.headers.get('Content-Length') or 0)
            seen.append((self.command, self.path, self.headers.get('X-SHADEX'), self.rfile.read(n)))
            b = json.dumps({'state': 'idle', 'uploaded': 2, 'reason': '', 'want': 0}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        do_GET = do_POST = _r

        def log_message(self, *a):
            pass

    pi = serve(S.ThreadingHTTPServer(('127.0.0.1', 0), Pi))
    try:
        class Local:
            present = False
            def fc_present(self): return self.present
            def status(self): return {'state': 'local'}
            def start(self, dry=False): return {'state': 'local-start'}

        env.ctx.logsync = Local()
        env.ctx.logsync_via = f'http://127.0.0.1:{pi.server_address[1]}'
        url = env.base + '/api/logs/sync'
        assert json.loads(get(url)[1])['uploaded'] == 2
        assert json.loads(post(url, b'{"dry":true}')[1])['state'] == 'idle'
        assert seen[0][:3] == ('GET', '/api/logs/sync', '1')
        assert seen[1][:3] == ('POST', '/api/logs/sync', '1') and json.loads(seen[1][3]) == {'dry': True}
        env.ctx.logsync.present = True                      # 로컬 FC 가 있으면 직접
        assert json.loads(get(url)[1]) == {'state': 'local'}
        assert json.loads(post(url)[1]) == {'state': 'local-start'}
        env.ctx.logsync_force = True                        # SHADEX_LOGSYNC_VIA — 늘 넘긴다
        assert json.loads(get(url)[1])['state'] == 'idle'
        assert len(seen) == 3
    finally:
        pi.shutdown()


def test_web_log_info_concurrent_callers_get_data(env):
    """앱 시작 직후 /api/logs 가 동시에 두 번 와도(하단 칸·로그 탭) 둘 다 웹 판정을 받는다."""
    class Web(BaseHTTPRequestHandler):
        def do_GET(self):
            time.sleep(0.5)
            b = json.dumps([{'name': 'a.ulg', 'badge': 'flight', 'duration': 61.0}]).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass

    web = serve(ThreadingHTTPServer(('127.0.0.1', 0), Web))
    try:
        env.ctx.web = f'http://127.0.0.1:{web.server_address[1]}'
        out = []
        th = [threading.Thread(target=lambda: out.append(S.web_log_info(env.ctx))) for _ in range(2)]
        for t in th:
            t.start()
            time.sleep(0.05)
        for t in th:
            t.join()
        assert [o.get('a.ulg', {}).get('badge') for o in out] == ['flight', 'flight']
    finally:
        web.shutdown()


def test_logs_delete_local_then_pi_copy(env):
    """rim3 은 랩서버·자기 사본을 지우고, Pi5 에는 사본만(local) 지우라고 넘긴다."""
    got, seen = [], []

    class Pi(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(200)
            self.send_header('Content-Length', '2')
            self.end_headers()
            self.wfile.write(b'{}')

        def log_message(self, *a):
            pass

    pi = serve(ThreadingHTTPServer(('127.0.0.1', 0), Pi))
    try:
        class LS:
            def delete(self, name, flight, lab=True):
                got.append((name, flight, lab))
                return 200, {'ok': True, 'local': 1}
        env.ctx.logsync = LS()
        env.ctx.logsync_via = f'http://127.0.0.1:{pi.server_address[1]}'
        body = json.dumps({'name': 'log_1_2026-1-1-1-1-1.ulg', 'flight': '/fs/microsd/log/2026-01-01/01_01_01.ulg'}).encode()
        code, out = post(env.base + '/api/logs/delete', body)
        assert code == 200 and json.loads(out)['ok']
        assert got == [('log_1_2026-1-1-1-1-1.ulg', '/fs/microsd/log/2026-01-01/01_01_01.ulg', True)]
        assert seen == [{'name': 'log_1_2026-1-1-1-1-1.ulg', 'flight': '/fs/microsd/log/2026-01-01/01_01_01.ulg', 'local': True}]
    finally:
        pi.shutdown()


def test_cam_live_streams_and_forwards(env):
    """캠 실시간: 로컬 캠을 그대로 흘리고, share_via 가 있으면(rim3) Pi5 백엔드로 넘긴다. 캠이 없으면 503."""
    seen = []

    class C(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append((self.path, self.headers.get('X-SHADEX')))
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=f')
            self.end_headers()
            self.wfile.write(b'--f\r\nContent-Type: image/jpeg\r\n\r\nJPG\r\n')

    cam = serve(ThreadingHTTPServer(('127.0.0.1', 0), C))
    try:
        env.ctx.cam = f'http://127.0.0.1:{cam.server_address[1]}'
        with urllib.request.urlopen(env.base + '/api/cam/live') as r:
            assert r.headers['Content-Type'].startswith('multipart/x-mixed-replace') and b'JPG' in r.read()
        assert seen[-1] == ('/live', None)
        env.ctx.share_via = env.ctx.cam                     # rim3: Pi5 백엔드로
        assert b'JPG' in get(env.base + '/api/cam/live')[1]
        assert seen[-1] == ('/api/cam/live', '1')
        env.ctx.share_via, env.ctx.cam = None, 'http://127.0.0.1:9'
        assert get(env.base + '/api/cam/live')[0] == 503
    finally:
        cam.shutdown()


def test_heartbeat_thread_survives_broken_stderr(monkeypatch):
    """보내기 오류 + stderr 쓰기 오류(끊긴 터미널)에도 하트비트 스레드는 산다."""
    n = {'calls': 0}

    def send():
        n['calls'] += 1
        if n['calls'] == 2:
            raise OSError(101, 'Network is unreachable')

    class BadErr:
        def write(self, s):
            raise OSError(5, 'Input/output error')

        def flush(self):
            pass

    hb = S.Heartbeat(send)
    stop = threading.Event()
    monkeypatch.setattr(sys, 'stderr', BadErr())
    t = threading.Thread(target=hb.run, args=(stop, 0.05), daemon=True)
    t.start()
    try:
        for _ in range(10):
            hb.alive()
            time.sleep(0.05)
        assert t.is_alive() and hb.running() and n['calls'] >= 4 and hb.sent_age() is not None
    finally:
        stop.set()
        t.join(2)


def test_tile_miss_expires():
    clock = Clock()
    calls = []

    def fetch(url):
        calls.append(url)
        raise OSError('offline')
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        assert S.get_tile(d, 3, 1, 1, fetch, clock) is None
        assert S.get_tile(d, 3, 1, 1, fetch, clock) is None and len(calls) == 1
        clock.t += S.TILE_MISS_S + 1
        assert S.get_tile(d, 3, 1, 1, lambda u: b'J', clock) == b'J'


def test_peer_entry_retries_until_tailscale_up(env, monkeypatch):
    """Tailscale 주소가 없어도(Pi5 재부팅 직후) 죽지 않고 다시 시도해 입구를 연다."""
    ips = iter([None, None, '127.0.0.1'])
    monkeypatch.setattr(S, 'tailscale_ip', lambda: next(ips))
    env.ctx.peers = {'127.0.0.1'}
    stop = threading.Event()
    out = []
    t = threading.Thread(target=lambda: out.append(S.peer_entry(env.ctx, 0, stop, period=0.02)), daemon=True)
    t.start()
    t.join(5)
    psrv = out[0]
    try:
        assert _get(f'http://127.0.0.1:{psrv.server_address[1]}/api/hb', {'X-SHADEX': '1'})[0] == 200
    finally:
        psrv.shutdown()


def test_peer_entry_bind_fail_not_fatal(env, monkeypatch):
    """주소는 있는데 포트를 못 열어도 예외 없이 다시 시도하고, stop 이면 내린다."""
    busy = socket.socket()
    busy.bind(('127.0.0.1', 0))
    busy.listen()
    monkeypatch.setattr(S, 'tailscale_ip', lambda: '127.0.0.1')
    stop = threading.Event()
    out = []
    t = threading.Thread(target=lambda: out.append(S.peer_entry(env.ctx, busy.getsockname()[1], stop, period=0.02)),
                         daemon=True)
    t.start()
    time.sleep(0.2)
    assert t.is_alive()
    stop.set()
    t.join(2)
    busy.close()
    assert out == [None]


def test_action_gets_refuse_other_sites(env):
    """항적 지우기·링크 고정·캠 — <img>·fetch 로도 부르는 GET 이라 Sec-Fetch-Site 로 남의 사이트를 막는다."""
    for path in ('/api/reset', '/api/link?pin=USB', '/api/cam/live'):
        for site in ('cross-site', 'same-site'):
            assert _get(env.base + path, {'Sec-Fetch-Site': site})[0] == 403, (path, site)
    assert PINS == []
    assert _get(env.base + '/api/link?pin=USB', {'Sec-Fetch-Site': 'same-origin'})[0] == 200
    assert _get(env.base + '/api/link?pin=auto', {'Sec-Fetch-Site': 'none'})[0] == 200
    assert _get(env.base + '/api/link?pin=ELRS', {})[0] == 200
    assert len(PINS) == 3
    assert _get(env.base + '/api/reset', {'Host': 'evil.example:4500'})[0] == 403
    assert _get(env.base + '/api/hb', {'Sec-Fetch-Site': 'cross-site'})[0] == 200    # 읽기만 하는 GET 은 그대로


def test_fc_control_off_refuses_fc_routes(env):
    """SHADEX_FC_CONTROL=0 (Pi5): FC 미션·파라미터는 403, 저장된 .plan 목록은 된다."""
    env.ctx.fc_control = False
    for path in ('/api/mission', '/api/mission/params'):
        code, body = _get(env.base + path, {'X-SHADEX': '1'})[:2]
        assert code == 403 and json.loads(body)['error'] == 'rim3 에서만'
    for path in ('/api/mission/upload', '/api/mission/params'):
        code, body = post(env.base + path, b'{"items":[], "values":{"X":1}}')
        assert code == 403 and json.loads(body)['error'] == 'rim3 에서만'
    assert get(env.base + '/api/missions')[0] == 200


def test_fc_control_off_reaches_remote_app(env, tmp_path):
    """ku·gram 앱은 Pi5 로 넘기므로 같은 403 을 받는다."""
    env.ctx.fc_control = False
    psrv, pb = _peer(env)
    rctx = S.Ctx(static=tmp_path, role='remote', master=pb, cache=tmp_path / 'rt', fetch=lambda u: b'')
    rsrv = serve(S.make_server(rctx, '127.0.0.1', 0))
    try:
        code, body = post(f'http://127.0.0.1:{rsrv.server_address[1]}/api/mission/upload', b'{"items":[]}')
        assert code == 403 and json.loads(body)['error'] == 'rim3 에서만'
    finally:
        rsrv.shutdown(); psrv.shutdown()


def test_armed_honors_live(env):
    assert env.ctx.armed() is None                                   # 트래커가 모른다
    TSTATE.update(live=True, d={'armed': True})
    assert env.ctx.armed() is True
    TSTATE.update(live=False)
    assert env.ctx.armed() is None                                   # 링크 끊김 — 마지막 값은 믿지 않는다
    TSTATE.update(live=True, d={'armed': False})
    assert env.ctx.armed() is False


def test_logs_delete_refused_while_armed(env):
    got = []

    class LS:
        def delete(self, name, flight, lab=True):
            got.append(name)
            return 200, {'ok': True}
    env.ctx.logsync = LS()
    TSTATE.update(live=True, d={'armed': True})
    code, body = post(env.base + '/api/logs/delete', b'{"name":"log_1_2026-1-1-1-1-1.ulg"}')
    assert code == 409 and json.loads(body)['error'] == '비행 중' and got == []
    TSTATE.update(live=True, d={'armed': False})
    assert post(env.base + '/api/logs/delete', b'{"name":"log_1_2026-1-1-1-1-1.ulg"}')[0] == 200 and got


def test_web_logs_first_call_fetches(env, monkeypatch):
    """프로세스가 막 떠서 monotonic 이 TTL 보다 작아도 첫 호출은 웹에 묻는다."""
    hits = []

    class Web(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            b = json.dumps([{'name': 'a.ulg', 'badge': 'flight'}]).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    web = serve(ThreadingHTTPServer(('127.0.0.1', 0), Web))
    try:
        env.ctx.web = f'http://127.0.0.1:{web.server_address[1]}'
        monkeypatch.setattr(S.time, 'monotonic', lambda: 5.0)
        assert S.web_log_info(env.ctx) == {'a.ulg': {'badge': 'flight'}} and len(hits) == 1
        assert S.web_log_info(env.ctx) and len(hits) == 1                # 그 뒤는 묵혀 쓴다
        assert S.web_log_info(env.ctx, ['a.ulg']) and len(hits) == 1      # 다 있으면 묵혀 쓴다
        assert S.web_log_info(env.ctx, ['new.ulg']) and len(hits) == 1    # 없는 것 — 30초 안이면 그대로
        monkeypatch.setattr(S.time, 'monotonic', lambda: 40.0)
        assert S.web_log_info(env.ctx, ['a.ulg']) and len(hits) == 1
        assert S.web_log_info(env.ctx, ['new.ulg']) and len(hits) == 2    # 방금 올린 로그 — 다시 받는다
    finally:
        web.shutdown()


@pytest.fixture
def camsvc():
    """가짜 캠 — 쉬지 않고 흘린다. busy=True 면 409."""
    st = {'open': 0, 'closed': 0, 'busy': False}

    class C(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if st['busy']:
                b = b'{"error":"busy"}'
                self.send_response(409)
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            st['open'] += 1
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=f')
            self.end_headers()
            try:
                while True:
                    self.wfile.write(b'--f\r\n' + b'a' * 30000 + b'\r\n')
                    self.wfile.flush()
                    time.sleep(0.01)
            except OSError:
                st['closed'] += 1

    srv = ThreadingHTTPServer(('127.0.0.1', 0), C)
    srv.daemon_threads = True
    serve(srv)
    st['url'] = f'http://127.0.0.1:{srv.server_address[1]}'
    yield st
    srv.shutdown()


def test_cam_live_busy_and_head(env, camsvc):
    env.ctx.cam = camsvc['url']
    camsvc['busy'] = True
    code, body = get(env.base + '/api/cam/live')
    assert code == 409 and json.loads(body) == {'error': 'busy'}
    camsvc['busy'] = False
    req = urllib.request.Request(env.base + '/api/cam/live', method='HEAD')
    try:
        urllib.request.urlopen(req, timeout=3)
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    assert code == 405 and camsvc['open'] == 0                         # HEAD 는 캠을 안 연다


def test_cam_live_stalled_client_closes_upstream(env, camsvc, monkeypatch):
    """앱이 안 받아 가는(멈춘·반쯤 끊긴) 연결은 PIPE_WRITE_TIMEOUT 뒤 끊고 캠 쪽도 닫는다."""
    monkeypatch.setattr(S, 'PIPE_WRITE_TIMEOUT', 0.3)
    env.ctx.cam = camsvc['url']
    c = socket.socket()
    c.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    c.connect(('127.0.0.1', int(env.base.rsplit(':', 1)[1])))
    c.sendall(b'GET /api/cam/live HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
    try:
        for _ in range(200):
            if camsvc['closed']:
                break
            time.sleep(0.05)
        assert camsvc['open'] == 1 and camsvc['closed'] == 1
    finally:
        c.close()


def test_wifi_off_needs_dongle_usb(tmp_path, monkeypatch):
    """동글이 USB 로 안 붙었으면 와이파이를 끄지 않는다 — Pi5 가 그 와이파이로 붙어 있다."""
    net = tmp_path / 'net'
    (net / 'wlan0').mkdir(parents=True)
    (net / 'wlan0' / 'operstate').write_text('up\n')
    assert S.pi_wifi_on(net) is True
    assert S.lte_usb(net) is False
    (net / 'enx0').mkdir()
    (net / 'enx0' / 'operstate').write_text('unknown\n')   # RNDIS 실기값
    (net / 'enx0' / 'carrier').write_text('0\n')
    assert S.lte_usb(net) is False
    (net / 'enx0' / 'carrier').write_text('1\n')
    assert S.lte_usb(net) is True
    monkeypatch.setattr(S, 'lte_usb', lambda net=None: False)
    with pytest.raises(ValueError):
        S.wifi_off('pi', run=lambda a, timeout=10: (0, ''))
    ran = []
    monkeypatch.setattr(S, 'lte_usb', lambda net=None: True)
    monkeypatch.setattr(S, 'wifi_state', lambda *a, **k: {'pi': False})
    assert S.wifi_off('pi', run=lambda a, timeout=10: ran.append(a) or (0, '')) == {'pi': False}
    assert ['sudo', '-n', 'ip', 'link', 'set', 'wlan0', 'down'] in ran


def test_wifi_post_refused_without_usb(env, monkeypatch):
    monkeypatch.setattr(S, 'lte_usb', lambda net=None: False)
    code, body = post(env.base + '/api/wifi', b'{"off":"dongle"}')
    assert code == 409 and json.loads(body)['error'] == '동글 USB 없음'


# ---------- 기내 녹화 (로그 재생 중 캠, 2026-11-08) ----------

REC = '20261108_120000.mp4'
REC_BODY = bytes(range(256)) * 64            # 16 KB


@pytest.fixture
def pisvc():
    """가짜 Pi5 — 캠 서비스(/recs·/rec/) 와 백엔드(/api/cam/recs·/api/cam/rec/) 둘 다. gate 가 열려야 파일 본문을 보낸다."""
    st = {'gets': [], 'gate': threading.Event(), 'ranges': []}
    st['gate'].set()

    class P(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            st['gets'].append((self.path, self.headers.get('X-SHADEX')))
            if self.path in ('/recs', '/api/cam/recs'):
                b = json.dumps([{'name': REC, 't0': 10.0, 't1': 20.0, 'size': len(REC_BODY)}]).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                return self.wfile.write(b)
            name = self.path.rsplit('/', 1)[-1]
            if name != REC:
                self.send_response(404)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            st['ranges'].append(self.headers.get('Range'))
            rg = S.parse_range(self.headers.get('Range'), len(REC_BODY))
            a, z = rg or (0, len(REC_BODY) - 1)
            self.send_response(206 if rg else 200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Content-Length', str(z - a + 1))
            if rg:
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, z, len(REC_BODY)))
            self.end_headers()
            self.wfile.write(REC_BODY[a:a + 100])
            self.wfile.flush()
            st['gate'].wait(10)
            self.wfile.write(REC_BODY[a + 100:z + 1])
    srv = serve(ThreadingHTTPServer(('127.0.0.1', 0), P))
    st['url'] = f'http://127.0.0.1:{srv.server_address[1]}'
    yield st
    st['gate'].set()
    srv.shutdown()


def _rget(url, rng=None, extra=None):
    h = dict(extra or {})
    if rng:
        h['Range'] = rng
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=10) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_camrec_pi5_streams_from_cam_service(env, pisvc):
    """Pi5 백엔드(share_via 없음): 목록·파일을 캠 서비스에서 그대로 — Range 도 그대로 넘긴다."""
    env.ctx.cam = pisvc['url']
    code, body, _ = _rget(env.base + '/api/cam/recs')
    assert code == 200 and json.loads(body)[0]['name'] == REC
    code, body, h = _rget(env.base + '/api/cam/rec/' + REC, 'bytes=200-299')
    assert code == 206 and body == REC_BODY[200:300] and h['Content-Range'] == 'bytes 200-299/16384'
    assert pisvc['ranges'][-1] == 'bytes=200-299'
    code, body, _ = _rget(env.base + '/api/cam/rec/' + REC)
    assert code == 200 and body == REC_BODY
    assert not (env.tmp / 'camrec' / REC).exists()                   # Pi5 는 캐시하지 않는다
    env.ctx.cam = 'http://127.0.0.1:9'
    assert _rget(env.base + '/api/cam/rec/' + REC)[0] == 503


def test_camrec_viewer_fetches_once_then_serves_range(env, pisvc):
    """보는 PC(rim3, share_via): 처음엔 202 로 진행만, 다 받으면 이 PC 캐시에서 Range 로. Pi5 에서 한 번만 받는다."""
    env.ctx.share_via = pisvc['url']
    code, body, _ = _rget(env.base + '/api/cam/recs')
    assert code == 200 and json.loads(body)[0]['t0'] == 10.0
    pisvc['gate'].clear()
    code, body, h = _rget(env.base + '/api/cam/rec/' + REC, 'bytes=0-0')         # 받는 중에도 바로 Range 로 나간다
    assert code == 206 and body == REC_BODY[:1] and h['Content-Range'] == 'bytes 0-0/16384'
    assert wait_until(lambda: (env.tmp / 'camrec' / (REC + '.part')).exists() and
                      env.ctx.reccache.job(REC)['got'] == 100)
    code, body, _ = _rget(env.base + '/api/cam/rec/' + REC, 'bytes=0-99')         # 받아 둔 앞부분
    assert code == 206 and body == REC_BODY[:100]
    assert (env.tmp / 'camrec' / (REC + '.part')).exists() and not (env.tmp / 'camrec' / REC).exists()
    got = {}
    t = threading.Thread(target=lambda: got.update(r=_rget(env.base + '/api/cam/rec/' + REC, 'bytes=50-')), daemon=True)
    t.start()                                                      # 못 받은 곳까지 읽는 요청은 받아질 때까지 기다린다
    time.sleep(0.3)
    assert 'r' not in got
    pisvc['gate'].set()
    t.join(10)
    assert got['r'][0] == 206 and got['r'][1] == REC_BODY[50:]
    assert wait_until(lambda: (env.tmp / 'camrec' / REC).exists())
    code, body, h = _rget(env.base + '/api/cam/rec/' + REC, 'bytes=1000-1009')
    assert code == 206 and body == REC_BODY[1000:1010] and h['Content-Range'] == 'bytes 1000-1009/16384'
    assert h['Content-Type'] == 'video/mp4' and h['Accept-Ranges'] == 'bytes'
    code, body, _ = _rget(env.base + '/api/cam/rec/' + REC)
    assert code == 200 and body == REC_BODY
    assert _rget(env.base + '/api/cam/rec/' + REC, 'bytes=99999-')[0] == 416
    downloads = [p for p, _ in pisvc['gets'] if p.startswith('/api/cam/rec/')]
    assert downloads == ['/api/cam/rec/' + REC]                    # 한 번만 받았다
    assert all(x == '1' for _, x in pisvc['gets'])                  # Pi5 입구는 X-SHADEX 를 본다
    assert not (env.tmp / 'camrec' / (REC + '.part')).exists()


def test_camrec_viewer_missing_and_retry(env, pisvc):
    env.ctx.share_via = pisvc['url']
    other = '20261108_130000.mp4'
    assert wait_until(lambda: _rget(env.base + '/api/cam/rec/' + other)[0] in (202, 404))
    assert wait_until(lambda: _rget(env.base + '/api/cam/rec/' + other)[0] == 404)    # Pi5 에 없다 — 그대로 404
    n = len(pisvc['gets'])
    assert _rget(env.base + '/api/cam/rec/' + other)[0] == 404 and len(pisvc['gets']) == n   # 10초 안엔 다시 안 묻는다
    assert not list((env.tmp / 'camrec').glob('*.part'))


def test_camrec_name_and_site_guard(env, pisvc):
    env.ctx.share_via = pisvc['url']
    for bad in ('..%2F..%2Fsecret.txt', 'x.mp4', REC + '.part', '20261108_120000.json'):
        assert _rget(env.base + '/api/cam/rec/' + bad)[0] == 404, bad
    assert _rget(env.base + '/api/cam/rec/' + REC, extra={'Sec-Fetch-Site': 'cross-site'})[0] == 403
    assert pisvc['gets'] == []                                       # 하나도 Pi5 로 안 갔다


def test_camrec_remote_app_goes_to_master(env, pisvc, tmp_path):
    """ku·gram(remote): 목록은 master(Pi5) 로, 파일은 master 에서 받아 이 PC 에 둔다."""
    rctx = S.Ctx(static=tmp_path, role='remote', master=pisvc['url'], cache=tmp_path / 'r' / 'tiles', fetch=lambda u: b'')
    rsrv = serve(S.make_server(rctx, '127.0.0.1', 0))
    rb = f'http://127.0.0.1:{rsrv.server_address[1]}'
    try:
        assert json.loads(_rget(rb + '/api/cam/recs')[1])[0]['name'] == REC
        assert wait_until(lambda: _rget(rb + '/api/cam/rec/' + REC, 'bytes=0-0')[0] == 206)
        assert (tmp_path / 'r' / 'camrec' / REC).read_bytes() == REC_BODY
        assert _rget(rb + '/api/cam/rec/x.mp4')[0] == 404
    finally:
        rsrv.shutdown()


def test_reccache_trim_oldest(tmp_path):
    c = S.RecCache(tmp_path, cap=25)
    for i, n in enumerate(('20261101_000000.mp4', '20261102_000000.mp4', '20261103_000000.mp4')):
        (tmp_path / n).write_bytes(b'x' * 10)
        os.utime(tmp_path / n, (1000 + i,) * 2)
    os.utime(tmp_path / '20261101_000000.mp4', (2000,) * 2)          # 가장 최근에 봤다
    c.trim(keep='20261103_000000.mp4')
    assert sorted(p.name for p in tmp_path.iterdir()) == ['20261101_000000.mp4', '20261103_000000.mp4']


def wait_until(cond, s=5.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < s:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_reccache_keeps_all_by_default(tmp_path):
    """영상 제작용 — 기본은 지우지 않는다 (2026-11-18)."""
    c = S.RecCache(tmp_path)
    assert c.cap is None
    (tmp_path / '20261117_164753.mp4').write_bytes(b'x' * 100)
    c.trim()
    assert (tmp_path / '20261117_164753.mp4').exists()


def test_move_old_recs(tmp_path):
    old, new = tmp_path / 'old', tmp_path / 'new'
    old.mkdir()
    (old / '20261110_155305.mp4').write_bytes(b'a')
    (old / '20261117_164753.mp4').write_bytes(b'bb')
    (old / 'note.txt').write_text('x')
    new.mkdir()
    (new / '20261117_164753.mp4').write_bytes(b'bb')                  # 이미 있다 — 옛것만 지운다
    assert S.move_old_recs(old, new) == 1
    assert (new / '20261110_155305.mp4').read_bytes() == b'a'
    assert not (old / '20261117_164753.mp4').exists() and (old / 'note.txt').exists()


def test_static_snapshot_ignores_later_disk_changes(tmp_path):
    """앱 백엔드는 켜질 때의 화면 파일을 낸다 — 비행 중 git pull·편집이 다시 뜬 화면에 섞이지 않게 (2026-11-18)."""
    (tmp_path / 'cockpit.html').write_text('<html>v1</html>')
    (tmp_path / 'cockpit.js').write_text('ok(1)')
    ctx = S.Ctx(static=tmp_path, cache=tmp_path / 't', static_snapshot=True)
    (tmp_path / 'cockpit.js').write_text('broken(')
    (tmp_path / 'new.js').write_text('x')
    srv = serve(S.make_server(ctx, '127.0.0.1', 0))
    base = f'http://127.0.0.1:{srv.server_address[1]}'
    try:
        assert get(base + '/cockpit.js') == (200, b'ok(1)')
        assert get(base + '/cockpit') == (200, b'<html>v1</html>')
        assert get(base + '/new.js')[0] == 200                     # 처음 보는 파일은 디스크에서
    finally:
        srv.shutdown()


def test_pi_battery_from_voltage(tmp_path):
    """UPS 잔량은 칩 pct(마지막 30초 평균) — 충전 중 4.20 V 고정이어도 칩 값대로 (2026-11-30)."""
    f = tmp_path / '2026-11-18.csv'
    rows = ['time,volt,pct,ext,state,cpu_c,cpu_pct,ram_pct,ext5v']
    rows += ['12:00:%02d,%.3f,%.1f,1,chg,50,10,30,5.0' % (i, 4.20 if i % 2 else 4.10, 60 if i % 2 else 50) for i in range(40)]
    f.write_text('\n'.join(rows) + '\n')
    b = S.pi_battery(tmp_path)
    assert b['pct'] == 55 and b['chg'] is True and b['volt'] == 4.15      # 4.20 V 라도 100% 가 아니라 칩 값


def test_lte_health_endpoint(env, monkeypatch):
    """/api/lte?health=1 — 점검 도구가 읽는 Pi5 상태. 함수가 빠지면 500 이 난다 (2026-11-18 회귀)."""
    monkeypatch.setattr(S, 'pi_health', lambda: {'dongle_usb': True})
    monkeypatch.setattr(S, 'dongle_status', lambda: {'rsrp': -70})
    code, body = get(env.base + '/api/lte?health=1')[:2]
    assert code == 200 and json.loads(body)['health'] == {'dongle_usb': True}
    assert S.pi_health.__name__ == '<lambda>' and callable(S.pi_battery)
