#!/usr/bin/env python3
"""SHADEX 로컬 백엔드 — 127.0.0.1:4500 만 바인딩.

정적 파일(web/public)·트래커 프록시·GCS 하트비트·점검 스트림·중계 버튼·타일 캐시·미션(mission.py)·
링크 선택(/api/linkctl → 링크 서비스 127.0.0.1:4590).
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STATIC = ROOT / 'web' / 'public'
DEFAULT_CACHE = Path.home() / '.cache' / 'shadex' / 'tiles'
PREFLIGHT = ROOT / 'tools' / 'preflight' / 'preflight.py'
TILE_URL = ('https://services.arcgisonline.com/ArcGIS/rest/services/'
            'World_Imagery/MapServer/tile/{z}/{y}/{x}')
RELAY_UNIT = 'shade-livepush'
ALIVE_TIMEOUT = 3.0

PROXY_EXACT = ('/api/live/state', '/api/state', '/api/link', '/api/recordings')
PROXY_PREFIX = ('/api/playback/', '/api/play')

MIME = {
    '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml',
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.ico': 'image/x-icon',
    '.glb': 'model/gltf-binary', '.gltf': 'model/gltf+json', '.woff2': 'font/woff2',
    '.map': 'application/json', '.txt': 'text/plain; charset=utf-8',
}


# ---------- GCS 하트비트 ----------

class Heartbeat:
    """alive 가 3초 안에 와 있을 때만 tick() 이 하트비트를 보낸다."""

    def __init__(self, send, clock=time.monotonic):
        self._send = send
        self._clock = clock
        self._last_alive = None
        self.sent = 0
        self._lock = threading.Lock()

    def alive(self):
        with self._lock:
            self._last_alive = self._clock()

    def age(self):
        with self._lock:
            return None if self._last_alive is None else self._clock() - self._last_alive

    def sending(self):
        age = self.age()
        return age is not None and age <= ALIVE_TIMEOUT

    def tick(self):
        if not self.sending():
            return False
        self._send()
        self.sent += 1
        return True

    def run(self, stop, period=1.0):
        while not stop.wait(period):
            try:
                self.tick()
            except Exception as e:  # 소켓 오류가 스레드를 죽이면 안 된다
                print('heartbeat error:', e, file=sys.stderr)


def udp_gcs_sender(host='127.0.0.1', port=14561):
    """MAV_TYPE_GCS 하트비트를 sysid 255 / comp 190 으로 UDP 전송하는 함수를 만든다."""
    import socket
    from pymavlink import mavutil
    mav = mavutil.mavlink.MAVLink(None, srcSystem=255, srcComponent=190)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send():
        msg = mav.heartbeat_encode(
            mavutil.mavlink.MAV_TYPE_GCS, mavutil.mavlink.MAV_AUTOPILOT_INVALID,
            0, 0, mavutil.mavlink.MAV_STATE_ACTIVE)
        sock.sendto(msg.pack(mav), (host, port))
    return send


# ---------- 중계 (systemd user) ----------

def _run(args, timeout=10):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout.strip()


def relay_status(run=_run):
    rc, _ = run(['systemctl', '--user', 'is-active', RELAY_UNIT])
    return rc == 0


def relay_set(on, run=_run):
    rc, out = run(['systemctl', '--user', 'start' if on else 'stop', RELAY_UNIT])
    if rc != 0:
        raise RuntimeError(out or f'systemctl rc={rc}')
    return relay_status(run)


# ---------- 타일 ----------

def http_fetch(url, timeout=8):
    req = urllib.request.Request(url, headers={'User-Agent': 'SHADEX/1'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def get_tile(cache, z, x, y, fetch=http_fetch):
    """캐시 → 없으면 받아 저장. 못 받으면 None."""
    f = Path(cache) / str(z) / str(x) / f'{y}.jpg'
    if f.is_file():
        return f.read_bytes()
    try:
        data = fetch(TILE_URL.format(z=z, x=x, y=y))
    except Exception:
        return None
    if not data:
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + f'.{os.getpid()}.{threading.get_ident()}.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, f)
    return data


# ---------- 서버 ----------

class Ctx:
    def __init__(self, static=DEFAULT_STATIC, tracker='http://127.0.0.1:4400',
                 hb_send=None, clock=time.monotonic, cache=DEFAULT_CACHE,
                 fetch=http_fetch, run=_run, preflight_cmd=None, mission=None,
                 linkctl='http://127.0.0.1:4590', role='master'):
        # role: master = rim3 (FC 와 양방향) · viewer = ku·gram (rim3 가 보내 주는 것을 보기만).
        # 🔴 viewer 는 하트비트·미션 쓰기·FC 읽기·링크 변경·공유·중계·점검을 전부 막는다 — 기체로 가는 길이 없다.
        self.role = role
        self.static = Path(static).resolve()
        self.tracker = tracker.rstrip('/')
        self.linkctl = linkctl.rstrip('/')
        self.hb = Heartbeat(hb_send or (lambda: None), clock)
        self.cache = Path(cache)
        self.fetch = fetch
        self.run = run
        self.preflight_cmd = preflight_cmd or (
            lambda t: [sys.executable, str(PREFLIGHT), '--stream', '--no-color', '-t', str(t)])
        self.pf_lock = threading.Lock()
        if mission is None and role == 'master':
            from mission import MissionService, publish_fc_mission
            mission = MissionService(tracker=self.tracker, publish=publish_fc_mission)
        self.mission = mission


def make_handler(ctx):
    class H(BaseHTTPRequestHandler):
        server_version = 'SHADEX'

        def log_message(self, *a):
            pass

        def _send(self, code, body=b'', ctype='application/json', extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(body)

        def _body(self):
            n = int(self.headers.get('Content-Length') or 0)
            return self.rfile.read(n) if n else b''

        def _json(self):
            """본문 JSON 객체. 아니면 None."""
            try:
                d = json.loads(self._body() or b'{}')
            except ValueError:
                return None
            return d if isinstance(d, dict) else None

        # --- 프록시 ---
        def _tracker(self, pathq):
            try:
                with urllib.request.urlopen(ctx.tracker + pathq, timeout=5) as r:
                    return r.status, r.read(), r.headers.get('Content-Type', 'application/json')
            except urllib.error.HTTPError as e:
                return e.code, e.read(), e.headers.get('Content-Type', 'application/json')
            except Exception:
                return None

        def _proxy(self, pathq):
            r = self._tracker(pathq)
            if r is None:
                return self._send(503, {'error': 'tracker unavailable'})
            self._send(r[0], r[1], r[2])

        def _linkctl(self, body=None, post_path='/select'):
            """링크 서비스 GET /state · POST /select·/share 를 그대로 전한다. 없으면 503."""
            req = urllib.request.Request(
                ctx.linkctl + ('/state' if body is None else post_path), data=body,
                method='GET' if body is None else 'POST',
                headers={'Content-Type': 'application/json', 'X-SHADEX': '1'})
            try:
                with urllib.request.urlopen(req, timeout=3) as r:
                    code, data = r.status, r.read()
            except urllib.error.HTTPError as e:
                code, data = e.code, e.read()
            except Exception:
                return self._send(503, {'error': 'link service unavailable'})
            if body is not None and code == 200 and post_path == '/select':
                # 트래커 화면 경로도 같은 값으로 — 보이는 링크와 명령이 나가는 링크를 맞춘다
                try:
                    mode = json.loads(data)['mode']
                    if self._tracker('/api/link?pin=' + urllib.parse.quote(mode)) is None:
                        print('linkctl: tracker pin failed', file=sys.stderr)
                except (ValueError, KeyError, TypeError):
                    pass
            self._send(code, data)

        def _viewer_link(self):
            """viewer: rim3 가 보내 준 원본을 트래커가 받은 포트로 USB/ELRS 를 가른다 — 읽기만."""
            r = self._tracker('/api/state?track=0')
            try:
                d = json.loads(r[1]) if r and r[0] == 200 else {}
            except ValueError:
                d = {}
            links = {k: {'up': (d.get('links') or {}).get(k) is not None and (d.get('links') or {}).get(k) < 3,
                         'age': (d.get('links') or {}).get(k)} for k in ('USB', 'ELRS')}
            return self._send(200, {'mode': 'view', 'active': d.get('link') if d.get('live') else None,
                                    'links': links})

        def _logs(self, query):
            r = self._tracker('/api/logs' + (('?' + query) if query else ''))
            if r is None:
                return self._send(503, {'error': 'tracker unavailable'})
            if r[0] != 200:
                return self._send(r[0], r[1], r[2])
            try:
                d = json.loads(r[1])
            except ValueError:
                return self._send(502, {'error': 'bad tracker response'})
            if isinstance(d, dict):
                d = d.get('logs', [])
            self._send(200, d if isinstance(d, list) else [])

        # --- 정적 ---
        def _static(self, path):
            if path in ('/', '/cockpit'):
                path = '/cockpit.html'
            rel = urllib.parse.unquote(path).lstrip('/')
            f = (ctx.static / rel).resolve()
            if f != ctx.static and ctx.static not in f.parents:
                return self._send(403, {'error': 'forbidden'})
            if not f.is_file():
                return self._send(404, {'error': 'not found'})
            self._send(200, f.read_bytes(), MIME.get(f.suffix.lower(), 'application/octet-stream'))

        def _tile(self, path):
            parts = path[len('/tiles/'):].split('/')
            try:
                if len(parts) != 3:
                    raise ValueError
                z, x, y = (int(p.split('.')[0]) for p in parts)
                if min(z, x, y) < 0 or z > 23:
                    raise ValueError
            except ValueError:
                return self._send(404, {'error': 'bad tile'})
            data = get_tile(ctx.cache, z, x, y, ctx.fetch)
            if data is None:
                return self._send(404, {'error': 'tile unavailable'})
            self._send(200, data, 'image/jpeg', {'Cache-Control': 'max-age=86400'})

        def _preflight(self, query):
            try:
                t = float(urllib.parse.parse_qs(query).get('t', ['6'])[0])
                if not 0 < t <= 120:
                    raise ValueError
            except ValueError:
                return self._send(400, {'error': 'bad t'})
            if not ctx.pf_lock.acquire(blocking=False):
                return self._send(409, {'error': 'preflight running'})
            try:
                p = subprocess.Popen(ctx.preflight_cmd(t), stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, cwd=str(ROOT))
                self.send_response(200)
                self.send_header('Content-Type', 'application/x-ndjson')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Connection', 'close')
                self.end_headers()
                self.close_connection = True
                try:
                    for line in iter(p.stdout.readline, b''):
                        self.wfile.write(line)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    p.kill()
                finally:
                    p.stdout.close()
                    p.wait()
            finally:
                ctx.pf_lock.release()

        def _guard(self, write):
            """이 창(127.0.0.1:4500)에서 온 요청만 받는다. 거부했으면 True.

            🔴 rim3 브라우저에 열린 남의 페이지가 이 포트로 요청을 보낼 수 있다(CSRF). 미션 업로드는
               기체까지 간다. Host 로 DNS 재바인딩을, Origin·Content-Type·X-SHADEX 로 남의 페이지를 막는다
               — X-SHADEX 같은 비표준 헤더는 사전 확인(OPTIONS)을 거쳐야 하는데 이 서버는 OPTIONS 를 안 받는다.
            """
            if not local_host(self.headers.get('Host')):
                bad = 'host'
            elif write and not local_origin(self.headers.get('Origin')):
                bad = 'origin'
            elif write and self.headers.get('X-SHADEX') != '1':
                bad = 'header'
            elif (write and self.command == 'POST'
                  and (self.headers.get('Content-Type') or '').split(';')[0].strip() != 'application/json'):
                bad = 'content-type'
            else:
                return False
            if self.command == 'POST':
                self._body()
            self._send(403, {'error': 'forbidden (%s)' % bad})
            return True

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            p = u.path
            # FC 와 말을 주고받는 GET(미션 읽기)은 쓰기와 같이 지킨다
            if self._guard(write=p == '/api/mission'):
                return
            if p == '/api/role':
                return self._send(200, {'role': ctx.role})
            if ctx.role != 'master':
                if p == '/api/linkctl':
                    return self._viewer_link()
                if p in VIEWER_BLOCK_GET or p.startswith('/api/mission'):
                    return self._send(403, {'error': 'viewer'})
            if p == '/api/share':
                return self._linkctl()
            if p == '/api/hb':
                age = ctx.hb.age()
                return self._send(200, {'sending': ctx.hb.sending(),
                                        'last_alive_age': None if age is None else round(age, 2),
                                        'sent': ctx.hb.sent})
            if p == '/api/logs':
                return self._logs(u.query)
            if p == '/api/relay':
                try:
                    return self._send(200, {'on': relay_status(ctx.run)})
                except Exception as e:
                    return self._send(500, {'error': str(e)})
            if p == '/api/mission':
                return self._send(*ctx.mission.get_mission())
            if p == '/api/missions':
                return self._send(*ctx.mission.list_missions())
            if p.startswith('/api/missions/'):
                name = urllib.parse.unquote(p[len('/api/missions/'):])
                return self._send(*ctx.mission.load_mission(name))
            if p == '/api/linkctl':
                return self._linkctl()
            if p == '/api/push':
                return self._send(200, {'pending': ctx.mission.push.pending})
            if p in PROXY_EXACT or p.startswith(PROXY_PREFIX):
                return self._proxy(self.path)
            if p.startswith('/tiles/'):
                return self._tile(p)
            if p.startswith('/api/'):
                return self._send(404, {'error': 'not found'})
            self._static(p)

        do_HEAD = do_GET

        def do_POST(self):
            u = urllib.parse.urlparse(self.path)
            if self._guard(write=True):
                return
            if ctx.role != 'master':
                self._body()
                return self._send(403, {'error': 'viewer'})   # 보기 전용 — 어떤 쓰기도 받지 않는다
            if u.path == '/api/share':
                d = self._json()
                if d is None or not isinstance(d.get('on'), bool):
                    return self._send(400, {'error': 'need {"on":bool}'})
                return self._linkctl(json.dumps({'on': d['on']}).encode(), '/share')
            if u.path == '/api/alive':
                self._body()
                ctx.hb.alive()
                return self._send(200, {'ok': True})
            if u.path == '/api/preflight/stream':
                self._body()
                return self._preflight(u.query)
            if u.path in ('/api/mission/check', '/api/mission/upload', '/api/missions/save'):
                d = self._json()
                if d is None or not isinstance(d.get('items'), list):
                    return self._send(400, {'ok': False, 'error': 'need {"items":[...]}'})
                if u.path == '/api/mission/check':
                    return self._send(*ctx.mission.check(d['items']))
                if u.path == '/api/mission/upload':
                    return self._send(*ctx.mission.upload(d['items'], d.get('name')))
                return self._send(*ctx.mission.save_mission(d.get('name'), d['items']))
            if u.path == '/api/linkctl':
                d = self._json()
                if d is None or d.get('mode') not in ('auto', 'USB', 'ELRS'):
                    return self._send(400, {'error': 'need {"mode":"auto|USB|ELRS"}'})
                return self._linkctl(json.dumps({'mode': d['mode']}).encode())
            if u.path == '/api/relay':
                try:
                    on = bool(json.loads(self._body() or b'{}')['on'])
                except (ValueError, KeyError, TypeError):
                    return self._send(400, {'error': 'need {"on":bool}'})
                try:
                    return self._send(200, {'on': relay_set(on, ctx.run)})
                except Exception as e:
                    return self._send(500, {'error': str(e)})
            self._send(404, {'error': 'not found'})

    return H


LOCAL_NAMES = ('127.0.0.1', 'localhost', '[::1]')


def local_host(host):
    """Host 헤더가 루프백 이름인가 (포트는 상관없다)."""
    h = (host or '').strip().lower()
    h = h[:h.find(']') + 1] if h.startswith('[') else h.rsplit(':', 1)[0]
    return h in LOCAL_NAMES


def local_origin(origin):
    """Origin 이 없거나(같은 출처의 GET·앱 내부) 루프백이면 True."""
    if not origin:
        return True
    u = urllib.parse.urlparse(origin)
    return u.scheme == 'http' and local_host(u.netloc)


VIEWER_BLOCK_GET = {'/api/hb', '/api/relay', '/api/share', '/api/push'}


def make_server(ctx, host='127.0.0.1', port=4500):
    srv = ThreadingHTTPServer((host, port), make_handler(ctx))
    srv.daemon_threads = True
    return srv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=4500)
    ap.add_argument('--cache', default=str(DEFAULT_CACHE))
    ap.add_argument('--tracker', default=os.environ.get('SHADEX_TRACKER', 'http://127.0.0.1:4400'))
    ap.add_argument('--hb-port', type=int, default=14561)
    ap.add_argument('--linkctl', default='http://127.0.0.1:4590')
    ap.add_argument('--role', choices=('master', 'viewer'), default=os.environ.get('SHADEX_ROLE', 'master'))
    a = ap.parse_args()
    viewer = a.role == 'viewer'
    ctx = Ctx(tracker=a.tracker, cache=a.cache, linkctl=a.linkctl, role=a.role,
              hb_send=None if viewer else udp_gcs_sender('127.0.0.1', a.hb_port))
    stop = threading.Event()
    if not viewer:                       # 🔴 viewer 는 지상국 하트비트 스레드 자체가 없다
        threading.Thread(target=ctx.hb.run, args=(stop,), daemon=True).start()
    srv = make_server(ctx, '127.0.0.1', a.port)
    print(f'SHADEX backend http://127.0.0.1:{a.port} ({a.role})', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


if __name__ == '__main__':
    main()
