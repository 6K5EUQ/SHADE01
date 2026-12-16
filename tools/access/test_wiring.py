"""The callers — every request to the web host carries the token, requests to anything else do not."""
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, os.path.join(ROOT, 'shadex', 'backend'), os.path.join(ROOT, 'web', 'live')):
    sys.path.insert(0, p)
import cf_access as A  # noqa: E402
import livepush as P  # noqa: E402
import logsync as L  # noqa: E402
import server as S  # noqa: E402

WEB = 'https://shade01.shade-signals.com'
TOKEN = {'Cf-access-client-id': 'abc123.access', 'Cf-access-client-secret': 'deadbeef'}


@pytest.fixture
def seen(tmp_path, monkeypatch):
    """A token is configured; urlopen records every request and lets only loopback ones through."""
    for k in ('CF_ACCESS_CLIENT_ID', 'CF_ACCESS_CLIENT_SECRET', 'CF_ACCESS_HOSTS'):
        monkeypatch.delenv(k, raising=False)
    f = tmp_path / 'access-token'
    f.write_text('abc123.access\ndeadbeef\n')
    f.chmod(0o600)
    monkeypatch.setenv('CF_ACCESS_TOKEN_FILE', str(f))
    monkeypatch.setitem(A._cache, 'at', None)
    reqs = []
    real = urllib.request.urlopen

    def fake(req, *a, **k):
        if isinstance(req, str):
            req = urllib.request.Request(req)
        reqs.append(req)
        if req.host.startswith('127.0.0.1'):
            return real(req, *a, **k)
        raise urllib.error.URLError('no network in tests')
    monkeypatch.setattr(urllib.request, 'urlopen', fake)
    yield reqs
    A._cache['at'] = None


def token_of(req):
    return {k: v for k, v in req.header_items() if k.lower().startswith('cf-access')}


def test_logsync_catalog_and_health(seen):
    t = L.Transport({'PUBLIC_URL': WEB + '/'})
    assert t.catalog() is None and t.health() is False
    assert [r.full_url for r in seen] == [WEB + '/api/logs?all=1', WEB + '/api/health']
    assert all(token_of(r) == TOKEN for r in seen)
    del seen[:]
    L.Transport({'PUBLIC_URL': 'http://127.0.0.1:9'}).health()
    L.tracker_live('http://127.0.0.1:9')
    assert len(seen) == 2 and all(token_of(r) == {} for r in seen)


def test_backend_web_gets_the_token_and_master_does_not(seen, tmp_path):
    class Master(BaseHTTPRequestHandler):
        got = []

        def do_GET(self):
            Master.got.append(dict(self.headers))
            b = b'{"ok": true}'
            self.send_response(200)
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass
    master = ThreadingHTTPServer(('127.0.0.1', 0), Master)
    threading.Thread(target=master.serve_forever, daemon=True).start()
    (tmp_path / 'pub').mkdir()
    ctx = S.Ctx(static=tmp_path / 'pub', role='remote', master='http://127.0.0.1:%d' % master.server_address[1],
                web=WEB, cache=tmp_path / 'tiles', fetch=lambda url: b'')
    srv = S.make_server(ctx, '127.0.0.1', 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d' % srv.server_address[1]
    try:
        for path in ('/api/logs', '/api/playback/frames?name=x.ulg', '/api/hb'):
            try:
                urllib.request.urlopen(urllib.request.Request(base + path), timeout=10).read()
            except urllib.error.HTTPError:
                pass
        S._web_logs.update(at=None, info={})
        S._web_logs.pop('fail_until', None)
        S.web_log_info(ctx)
    finally:
        srv.shutdown()
        master.shutdown()
        S._web_logs.update(at=None, info={})
        S._web_logs.pop('fail_until', None)
    web = [r for r in seen if r.host == 'shade01.shade-signals.com']
    assert sorted(r.selector for r in web) == ['/api/logs', '/api/logs', '/api/playback/frames?name=x.ulg']
    assert all(token_of(r) == TOKEN for r in web)
    other = [r for r in seen if r.host != 'shade01.shade-signals.com']
    assert other and all(token_of(r) == {} for r in other)
    assert Master.got and not any(k.lower().startswith('cf-access') for h in Master.got for k in h)


def test_livepush(seen, monkeypatch):
    sent = []

    class Conn:
        def request(self, method, path, body=None, headers=None):
            sent.append(headers)

        def getresponse(self):
            return type('R', (), {'status': 200, 'reason': 'OK', 'headers': {}, 'read': lambda s: b'{"ok":true}'})()
    monkeypatch.setattr(P, '_conn_get', lambda to: Conn())
    for to in (WEB, 'shade01.shade-signals.com', 'https://staging.example', 'https://shade01.shade-signals.com.evil.example'):
        assert P._push(to, 'k', {'a': 1}) == {'ok': True}
    with_token = [{k: v for k, v in h.items() if k.startswith('CF-')} for h in sent]
    assert with_token == [{'CF-Access-Client-Id': 'abc123.access', 'CF-Access-Client-Secret': 'deadbeef'}] * 2 + [{}, {}]
    assert all(h['X-Live-Key'] == 'k' for h in sent)
    A._cache['at'] = None
    os.remove(os.environ['CF_ACCESS_TOKEN_FILE'])                        # no token: exactly the old headers
    P._push(WEB, 'k', {'a': 1})
    assert sorted(sent[-1]) == ['Content-Encoding', 'Content-Type', 'User-Agent', 'X-Live-Key']
