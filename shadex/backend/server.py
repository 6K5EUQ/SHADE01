#!/usr/bin/env python3
"""SHADEX 로컬 백엔드 — 127.0.0.1:4500 만 바인딩.

정적 파일(web/public)·트래커 프록시·GCS 하트비트·점검 스트림·공유 버튼·타일 캐시·미션(mission.py)·
링크 선택(/api/linkctl → 링크 서비스 127.0.0.1:4590).
"""
import argparse
import datetime as dt
import gzip
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(os.environ.get('SHADE01_ROOT') or Path(__file__).resolve().parents[2]).expanduser()   # SHADE01 저장소
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools' / 'access'))
import cf_access  # noqa: E402 — 웹(랩서버)으로 가는 요청에만 Cloudflare Access 서비스 토큰 헤더를 붙인다 (토큰이 없으면 그대로)
DEFAULT_STATIC = ROOT / 'web' / 'public'   # 웹과 같은 콕핏 — ?app=1 이면 앱 기능이 켜진다
DEFAULT_CACHE = Path.home() / '.cache' / 'shadex' / 'tiles'
# 공간 탭 — 브이월드 위성(api)·3D 건물(cdn). 받은 것은 Path(cache).parent / 'vworld' 에 두고 계속 쓴다 (오프라인)
VW_HOSTS = {'api': 'https://api.vworld.kr', 'cdn': 'https://cdn.vworld.kr'}
VW_TIMEOUT = 15.0           # 3D 건물 조각은 지도 타일보다 크다
PREFLIGHT = ROOT / 'tools' / 'preflight' / 'preflight.py'
TILE_URL = ('https://services.arcgisonline.com/ArcGIS/rest/services/'
            'World_Imagery/MapServer/tile/{z}/{y}/{x}')
SHARE_UNIT = 'shade-livepush'
ALIVE_TIMEOUT = 3.0
TILE_TIMEOUT = 3.0          # 타일 하나를 기다리는 시간 — 인터넷이 나쁠 때 요청이 쌓이지 않게
TILE_MISS_S = 60.0          # 못 받은 타일은 이만큼 다시 안 묻는다
PIPE_WRITE_TIMEOUT = 5.0    # 캠 실시간 — 앱이 이만큼 안 받아 가면 끊고 위(카메라)도 끊는다
PIPE_BUF = 64 * 1024        # 캠 실시간 소켓 버퍼
PEER_RETRY_S = 5.0          # Tailscale 입구를 못 열면 이 간격으로 다시
# 기내 녹화 — 로그 재생 중 캠 버튼. 보는 PC 가 Pi5 에서 받아 여기 둔다 (한 번 받으면 다시 안 받는다)
# 🔴 Pi5 녹화를 받아 두는 곳 — 영상 제작에 쓰므로 사람이 찾는 자리에 두고 지우지 않는다 (2026-11-18).
#    예전 자리(~/.cache/shadex/camrec, 20 GB 넘으면 오래 안 본 것부터 지웠다)는 시작할 때 옮긴다.
DEFAULT_RECCACHE = Path(os.environ.get('SHADEX_RECCACHE') or Path.home() / 'Videos' / 'shade01').expanduser()
OLD_RECCACHE = Path.home() / '.cache' / 'shadex' / 'camrec'
REC_CACHE_CAP = None             # None = 지우지 않는다. 숫자(바이트)면 넘을 때 오래 안 본 것부터 지운다
REC_NAME = re.compile(r'^\d{8}_\d{6}(_\d+)?\.mp4$')   # pi/cam/shadex_cam.py 와 같은 이름꼴
REC_RETRY_S = 10.0          # 받기에 실패한 녹화는 이만큼 뒤에 다시
REC_CHUNK = 256 * 1024

# ── 원격 앱 (ku·gram·sw) ──
# rim3(master)가 기체와 붙는다 (FC 직결·ELRS·LTE 링크, 하트비트). ku·gram·sw(remote)의 앱은 같은 화면을 띄우고,
# 화면이 부르는 /api/* 를 기체 Pi5 백엔드(DEFAULT_MASTER, master 역할)로 넘긴다 — 켜져 있는 동안에만 그 PC 가
# Pi5 에 묻는다(끄면 Pi5 LTE 업링크에서 나가는 것이 0). FC 미션·값 쓰기는 Pi5 가 403 이다 (rim3 앱만).
# 지도 타일·3D 모델은 그 PC 가, 로그 목록·재생은 웹(랩서버)이 준다 — Pi5 LTE 업링크를 쓰지 않는다.
MASTER_HOST = 'rim3'
DEFAULT_MASTER = 'http://100.113.82.108:4500'                 # 기체 Pi5(shade01) Tailscale — ku 앱이 붙는다
DEFAULT_PEERS = ('100.99.120.110', '100.117.47.105', '100.99.245.29', '100.118.253.39')   # ku-dgs1, rim3, gram, sw (2026-11-08 다시 넣었다 — 앱 PC 는 제어도 한다. sw 2026-11-10)
DEFAULT_LTE = 'http://100.113.82.108:4500'                    # rim3 가 LTE 링크 품질을 묻는 곳 (Pi5 백엔드)
DEFAULT_WEB = 'https://shade01.shade-signals.com'
DEFAULT_CAM = 'http://127.0.0.1:8092'                         # 기체 Pi5 의 shadex-cam (pi/cam/)
PEER_CACHE_S = 2.0                                            # 상태 칸(hb·share·push·link) 은 2초 묵혀 묻는다
PEER_CACHED = ('/api/hb', '/api/share', '/api/push', '/api/linkctl', '/api/logs/sync')

PROXY_EXACT = ('/api/live/state', '/api/state', '/api/link', '/api/recordings', '/api/reset')   # reset: 앱 Del 키로 항적 지우기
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
        self._last_sent = None
        self.sent = 0
        self.thread = None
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

    def sent_age(self):
        """마지막으로 보낸 지 몇 초. 한 번도 못 보냈으면 None."""
        with self._lock:
            return None if self._last_sent is None else self._clock() - self._last_sent

    def running(self):
        return bool(self.thread and self.thread.is_alive())

    def tick(self):
        if not self.sending():
            return False
        self._send()
        self.sent += 1
        with self._lock:
            self._last_sent = self._clock()
        return True

    def run(self, stop, period=1.0):
        self.thread = threading.current_thread()
        while not stop.wait(period):
            try:
                self.tick()
            except Exception as e:  # 소켓 오류가 스레드를 죽이면 안 된다
                try:                # stderr 가 닫혀 있어도 (끊긴 터미널·파이프) 스레드는 산다
                    print('heartbeat error:', e, file=sys.stderr)
                except Exception:
                    pass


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


RTL_REPEAT, RTL_GAP = 6, 0.5   # 하행이 끊기면 FC 응답을 못 보니 같은 명령을 3초 동안 되풀이한다

RTL_CONFIRM_S = 3.0            # 보낸 뒤 FC 모드가 RTL 로 바뀌는지 트래커로 이만큼 본다


def rtl_gate(st):
    """링크 서비스 상태로 RTL 버튼을 받을지. (거절 코드, 이유, 보낼 링크들) — 받으면 코드 None.

    🔴 앱 RTL 버튼은 링크가 끊겼을 때만이다 (2026-11-18) — 화면이 LINK LOST·ELRS LOST 일 때만 버튼을 내고,
       ELRS 가 살아 있으면 RTL 은 조종기 모드 스위치로 건다. 하행이 끊겨도 상행은 살아 있을 수 있어
       「보낼 수 있는 링크(open)」가 하나라도 있으면 보낸다."""
    if st is None:
        return 503, '링크 서비스 없음', []
    links = st.get('links') or {}
    if (links.get('ELRS') or {}).get('up'):
        return 409, 'ELRS 정상', []
    via = [k for k, v in links.items() if v.get('open')]
    if not via:
        return 503, '보낼 링크 없음', []
    return None, '', via


def udp_rtl_sender(host='127.0.0.1', port=14561):
    """MAV_CMD_NAV_RETURN_TO_LAUNCH 를 하트비트와 같은 길(sysid 255 / comp 190)로 보내는 함수를 만든다."""
    import socket
    from pymavlink import mavutil
    mav = mavutil.mavlink.MAVLink(None, srcSystem=255, srcComponent=190)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(conf=0):
        msg = mav.command_long_encode(1, 1, mavutil.mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH, conf, 0, 0, 0, 0, 0, 0, 0)
        sock.sendto(msg.pack(mav), (host, port))
    return send


def sim_params(root=None):
    """연습 탭 — 저장소의 최신 FC 파라미터 스냅샷. `-pre-` 는 쓰기 직전 값이라 뺀다. 이름순 = 시각순."""
    files = sorted(p for p in (Path(root or ROOT) / 'params').glob('px4_params_*.params') if '-pre-' not in p.name)
    if not files:
        return {'file': None, 'params': {}}
    out = {}
    for line in files[-1].read_text(errors='replace').splitlines():
        f = line.split()
        if len(f) >= 4 and not line.startswith('#'):
            try:
                out[f[2]] = float(f[3])
            except ValueError:
                pass
    return {'file': files[-1].name, 'params': out}


def rtl_burst(send, repeat=RTL_REPEAT, gap=RTL_GAP, sleep=time.sleep):
    for i in range(repeat):
        try:
            send(min(i, 255))
        except OSError as e:
            print('rtl send error:', e, file=sys.stderr)
        if i < repeat - 1:
            sleep(gap)


# ---------- 공유 (systemd user) ----------

def _run(args, timeout=10):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout.strip()


def share_status(run=_run):
    rc, _ = run(['systemctl', '--user', 'is-active', SHARE_UNIT])
    return rc == 0


def share_set(on, run=_run):
    rc, out = run(['systemctl', '--user', 'start' if on else 'stop', SHARE_UNIT])
    if rc != 0:
        raise RuntimeError(out or f'systemctl rc={rc}')
    return share_status(run)


# ---------- 타일 ----------

def http_fetch(url, timeout=TILE_TIMEOUT):
    req = urllib.request.Request(url, headers={'User-Agent': 'SHADEX/1'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


_tile_miss = {}             # 파일 경로 → 못 받은 시각 (monotonic)


def cache_fetch(f, url, fetch=http_fetch, clock=time.monotonic):
    """파일 f 가 있으면 그것 → 없으면 url 을 받아 f 에 저장. 못 받으면 None — TILE_MISS_S 동안 다시 안 묻는다."""
    if f.is_file():
        return f.read_bytes()
    miss = _tile_miss.get(f)
    if miss is not None and clock() - miss < TILE_MISS_S:
        return None
    try:
        data = fetch(url)
    except Exception:
        data = None
    if not data:
        if len(_tile_miss) > 10000:
            _tile_miss.clear()
        _tile_miss[f] = clock()
        return None
    _tile_miss.pop(f, None)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + f'.{os.getpid()}.{threading.get_ident()}.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, f)
    return data


def get_tile(cache, z, x, y, fetch=http_fetch, clock=time.monotonic):
    """캐시 → 없으면 받아 저장. 못 받으면 None — 그 타일은 TILE_MISS_S 동안 다시 안 묻는다."""
    return cache_fetch(Path(cache) / str(z) / str(x) / f'{y}.jpg', TILE_URL.format(z=z, x=x, y=y), fetch, clock)


def vw_fetch(url, timeout=VW_TIMEOUT):
    """브이월드는 서비스 밖·키 오류도 200 + XML 로 준다 — 그런 답은 저장하지 않게 None."""
    req = urllib.request.Request(url, headers={'User-Agent': 'SHADEX/1'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ct = r.headers.get('Content-Type', '')
        return None if 'xml' in ct or 'html' in ct else r.read()


_VW_PART = re.compile(r'^[A-Za-z0-9._~$%+=,@-]+$')   # 3D 건물 하위 묶음은 `$S_1_4_from_tileset.json` 처럼 $ 로 시작한다


def get_vworld(cache, path, fetch=vw_fetch, clock=time.monotonic):
    """/vw/{api|cdn}/<경로> → 브이월드 같은 경로. 받은 것은 cache/{api|cdn}/<경로> 에 계속 둔다."""
    parts = path.split('/')
    if len(parts) < 2 or parts[0] not in VW_HOSTS or not all(_VW_PART.match(x) and x not in ('.', '..') for x in parts[1:]):
        return None
    return cache_fetch(Path(cache).joinpath(*parts), VW_HOSTS[parts[0]] + '/' + '/'.join(parts[1:]), fetch, clock)


# ---------- 로그 목록 ----------

_LOGN = re.compile(r'^log_(\d+)_(\d{4})-(\d{1,2})-(\d{1,2})-(\d{1,2})-(\d{1,2})-(\d{1,2})\.ulg$')   # KST
_FCN = re.compile(r'^(\d{4})-(\d{2})-(\d{2})_(\d{2})_(\d{2})_(\d{2})\.ulg$')                         # UTC


def log_when(name):
    """파일명 → (번호, KST datetime). 못 읽으면 None 자리."""
    m = _LOGN.match(name or '')
    try:
        if m:
            return int(m.group(1)), dt.datetime(*(int(x) for x in m.groups()[1:]))
        m = _FCN.match(name or '')
        if m:
            return None, dt.datetime(*(int(x) for x in m.groups())) + dt.timedelta(hours=9)
    except ValueError:
        pass
    return None, None


def normalize_logs(items):
    """트래커·웹 어느 쪽 목록이든 같은 모양으로: title `log_98 · 2026-08-25 18:11`, utc(KST), 일시 내림차순."""
    rows = []
    for x in items:
        if not isinstance(x, dict) or not x.get('name'):
            continue
        shown = x.get('disp') or x['name']
        num, t = log_when(shown)
        if t is None:
            for k, f in (('utc', '%Y-%m-%dT%H:%M:%S'), ('utc', '%Y-%m-%dT%H:%M'), ('when', '%Y-%m-%d %H:%M')):
                try:
                    t = dt.datetime.strptime(str(x.get(k) or '')[:len(f) + 2], f)
                    break
                except ValueError:
                    pass
        if num is None and isinstance(x.get('num'), int):
            num = x['num']
        stem = 'log_%d' % num if num is not None else re.sub(r'\.ulg$', '', shown)
        y = dict(x, num=num, title=stem + (' · ' + t.strftime('%Y-%m-%d %H:%M') if t else ''))
        if t:
            y['utc'] = t.strftime('%Y-%m-%dT%H:%M:%S')
        rows.append((t or dt.datetime.min, -1 if num is None else num, y))
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return [r[2] for r in rows]


# ---------- 링크 막대 ----------
# 막대 5칸. 기준은 대략 — 막대는 「좋다/나빠진다」만 전하면 된다.
def q_dbm(dbm, steps=(-70, -80, -90, -100)):
    """수신 세기(dBm) → 1~5. ELRS remrssi 와 LTE RSRP 둘 다."""
    if dbm is None:
        return None
    return 5 - sum(dbm < t for t in steps)


def q_rtt(ms, steps=(250, 500, 1000, 2000)):
    """왕복 지연(ms) → 1~5. LTE 는 도쿄 중계라 평소 120~250 ms."""
    return None if ms is None else 5 - sum(ms >= t for t in steps)


def fc_usb_present(pattern='/dev/serial/by-id/usb-Auterion*v6C*-if00'):
    """이 PC 에 FC 가 USB 로 꽂혀 있나 — by-id 링크만 본다 (부트로더 `_BL_` 이름 제외, 포트는 안 연다)."""
    import glob
    return any('_BL_' not in h for h in glob.glob(pattern))


def link_bars(linkctl_state, lte):
    """[{kind, q}] — FC 가 무엇과 붙어 있나. USB 가 꽂혀 있으면(rim3·Pi5) USB 하나만, 아니면 살아 있는 LTE·ELRS.
    lte = LteProbe.state()."""
    links = (linkctl_state or {}).get('links') or {}
    out = []
    for kind in ('USB', 'LTE', 'ELRS'):
        st = links.get(kind)
        if kind == 'LTE' and st is None and lte is not None:
            st = {'up': lte.get('ok')}             # 링크 서비스가 없는 원격 앱 — 백엔드 왕복만 본다
        if kind == 'USB' and not (st and st.get('up')) and (lte or {}).get('fc_usb'):
            lt = links.get('LTE')                  # FC 가 Pi5 에 USB 로 꽂힘 — LTE 가 살아 있을 때만 USB 로 친다
            if (lt or {}).get('up') if lt is not None else lte.get('ok'):
                st = {'up': True}
        if not st or not st.get('up'):
            continue
        if kind == 'USB':
            return [{'kind': 'USB', 'q': 5}]
        if kind == 'ELRS':
            q = q_dbm(st.get('dbm')) or 3
        else:
            qs = [x for x in (q_rtt((lte or {}).get('rtt')), q_dbm((lte or {}).get('rsrp'), (-80, -90, -100, -110)))
                  if x is not None]
            q = min(qs) if qs else 1
        out.append({'kind': kind, 'q': q})
    return out


class LteProbe:
    """Pi5 백엔드에 2초마다 /api/lte 를 묻는다 — 왕복 시간(ms)과 동글 신호(RSRP)."""

    def __init__(self, url, period=2.0, timeout=3.0):
        self.url = url.rstrip('/')
        self.period, self.timeout = period, timeout
        self._st = {'ok': False, 'rtt': None, 'rsrp': None, 'fc_usb': False, 'pi_bat': None, 'at': None}

    def once(self):
        t0 = time.monotonic()
        try:
            req = urllib.request.Request(self.url + '/api/lte', headers={'X-SHADEX': '1'})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                d = json.loads(r.read())
            self._st = {'ok': True, 'rtt': round((time.monotonic() - t0) * 1000), 'rsrp': d.get('rsrp'),
                        'fc_usb': bool(d.get('fc_usb')), 'pi_bat': d.get('pi_bat'), 'at': time.time()}
        except Exception:
            self._st = {'ok': False, 'rtt': None, 'rsrp': None, 'fc_usb': False, 'pi_bat': None, 'at': time.time()}

    def state(self):
        return dict(self._st)

    def run(self, stop):
        while not stop.is_set():
            self.once()
            stop.wait(self.period)


UPS_LOG = os.environ.get('SHADEX_UPS_LOG', '/var/log/shade-ups')


# Pi5 UPS 잔량은 ups-log CSV 의 칩(MAX17040) 잔량 pct 를 쓴다 (2026-11-30). 11-18~11-30 은 전압으로 계산했지만
# 충전 중엔 충전기가 셀을 4.20 V 에 붙잡아 늘 100% 로 보였다 — 그 동안 칩은 23→87% 로 고르게 올랐다. 마지막 30초 평균.
UPS_AVG_N = 30


def pi_battery(d=UPS_LOG, fresh=10.0):
    """Pi5 UPS {'pct', 'chg', 'volt'} — pi/ups-log.py 가 1초마다 쓰는 오늘 CSV 의 마지막 30줄 잔량·전압 평균. 없거나 낡으면 None."""
    try:
        f = max(Path(d).glob('*.csv'), key=lambda x: x.stat().st_mtime)
        if time.time() - f.stat().st_mtime > fresh:
            return None
        with open(f, 'rb') as fh:
            fh.seek(max(0, f.stat().st_size - 120 * UPS_AVG_N))
            lines = fh.read().decode(errors='replace').strip().splitlines()[1:]
        rows = [ln.split(',') for ln in lines[-UPS_AVG_N:]]
        rows = [r for r in rows if len(r) > 4 and r[1] and r[2]]
        v = sum(float(r[1]) for r in rows) / len(rows)
        p = sum(float(r[2]) for r in rows) / len(rows)
        return {'pct': max(0, min(100, round(p))), 'chg': rows[-1][4] == 'chg', 'volt': round(v, 2)}
    except Exception:
        return None


PI_TRACKER = 'http://127.0.0.1:4400'


def pi_health(ups_dir=UPS_LOG, run=subprocess.run, sysfs='/sys'):
    """기체 Pi5 상태 — 비행 전 점검(preflight 「기체 Pi5」)이 /api/lte 로 읽는다 (2026-11-18).

    dongle_usb: LTE 동글(ZTE 19d2)이 USB 에 붙어 있나 — 11/17 17:17 저전압에 빠지고 안 돌아왔다
    undervolt_now / undervolt_boot: 지금 저전압인가 / 이번 부팅 저전압 횟수 (커널 로그, adm 그룹)
    ups_ext: UPS 에 외부 전원이 들어오나 (ups-log CSV 의 ext) — 0 이면 UPS 배터리로만 돈다
    bridge_port: 브리지가 지금 FC 를 잡은 포트 (마지막 「serial opened」) — UART 가 메인
    fc_usb_unplug: 이 Pi5 에서 FC USB 가 빠진 시각들 (fcport.fc_usb_unplugs)"""
    out = {'dongle_usb': None, 'undervolt_now': None, 'undervolt_boot': None, 'ups_ext': None,
           'bridge_port': None, 'fc_usb_unplug': [], 'fc_live': None}
    # 🔴 FC 데이터가 실제로 들어오나 — 브리지가 포트를 열었어도 선이 빠지면 0바이트다 (2026-11-18 실측: FC 는 24 KB/s
    #    보내는데 Pi5 UART 수신 1바이트). Pi5 트래커의 live 로 본다.
    try:
        with urllib.request.urlopen(PI_TRACKER + '/api/state?track=0', timeout=2) as r:
            out['fc_live'] = bool(json.loads(r.read()).get('live'))
    except Exception:
        pass
    try:
        out['dongle_usb'] = any(Path(v).read_text().strip() == '19d2'
                                for v in Path(sysfs, 'bus/usb/devices').glob('*/idVendor'))
    except Exception:
        pass
    try:
        for h in Path(sysfs, 'class/hwmon').glob('hwmon*'):
            if (h / 'name').read_text().strip() == 'rpi_volt':
                out['undervolt_now'] = (h / 'in0_lcrit_alarm').read_text().strip() == '1'
    except Exception:
        pass
    try:
        k = run(['journalctl', '-k', '-b', '-o', 'short-unix', '--no-pager'],
                capture_output=True, text=True, timeout=5).stdout.splitlines()
        out['undervolt_boot'] = sum('Undervoltage detected' in ln for ln in k)
        sys.path.insert(1, str(ROOT / 'tools' / 'fc'))
        import fcport
        out['fc_usb_unplug'] = fcport.fc_usb_unplugs(k)
    except Exception:
        pass
    try:
        b = run(['journalctl', '-u', 'shade-bridge', '-b', '-o', 'cat', '--no-pager', '-n', '400'],
                capture_output=True, text=True, timeout=5).stdout.splitlines()
        opened = [ln.split('serial opened:', 1)[1].strip() for ln in b if 'serial opened:' in ln]
        out['bridge_port'] = opened[-1].split(' @')[0] if opened else None
    except Exception:
        pass
    try:
        f = max(Path(ups_dir).glob('*.csv'), key=lambda x: x.stat().st_mtime)
        if time.time() - f.stat().st_mtime <= 10:
            with open(f, 'rb') as fh:
                fh.seek(max(0, f.stat().st_size - 512))
                row = fh.read().decode(errors='replace').strip().splitlines()[-1].split(',')
            out['ups_ext'] = row[3] == '1'
    except Exception:
        pass
    return out


DONGLE = os.environ.get('SHADEX_DONGLE', 'http://192.168.0.1')
_dongle = {'at': 0.0, 'v': {'rsrp': None}, 'busy': False, 'op': None, 'jar': None}


def _dongle_opener():
    """동글용 opener 하나를 계속 쓴다 — 실패할 때마다 새로 만들면 버린 opener 가 SSL 컨텍스트(~0.5 MB)를 품은
    순환참조로 남아 동글이 없을 때 메모리가 쌓였다 (2026-11-20). 세션을 버릴 땐 _dongle_reset() 으로 쿠키만 비운다."""
    import http.cookiejar
    if _dongle['op'] is None:
        _dongle['jar'] = http.cookiejar.CookieJar()
        _dongle['op'] = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_dongle['jar']))
    return _dongle['op']


def _dongle_reset():
    if _dongle['jar'] is not None:
        _dongle['jar'].clear()


def _dongle_refresh(base, pw):
    """동글 관리 화면에서 신호를 읽는다. 로그인이 5초 넘게 걸려 세션을 들고 있다가 풀렸을 때만 다시 한다."""
    import base64
    hdr = {'Referer': base + '/index.html'}
    q = base + '/goform/goform_get_cmd_process?multi_data=1&isTest=false&cmd=lte_rsrp,network_type,loginfo'
    v = {'rsrp': None}
    try:
        for attempt in (0, 1):
            op = _dongle_opener()
            with op.open(urllib.request.Request(q, headers=hdr), timeout=10) as r:
                d = json.loads(r.read())
            if d.get('loginfo') == 'ok' or attempt:
                break
            op.open(urllib.request.Request(
                base + '/goform/goform_set_cmd_process', headers=hdr,
                data=('isTest=false&goformId=LOGIN&password=' + base64.b64encode(pw.encode()).decode()).encode()),
                timeout=15).read()
        rsrp = str(d.get('lte_rsrp', ''))
        v = {'rsrp': int(rsrp) if rsrp.lstrip('-').isdigit() else None, 'net': d.get('network_type') or None}
    except Exception:
        _dongle_reset()
    _dongle.update(at=time.monotonic(), v=v, busy=False)


def dongle_status(base=DONGLE, pw=None, ttl=5.0):
    """LTE 동글(LDW931-K, ZTE goform) 신호 {'rsrp': dBm 또는 None}. 마지막 값을 바로 돌려주고,
    ttl 초가 지났으면 뒤에서 새로 읽는다 (관리 화면 로그인이 5초 넘게 걸린다).
    비밀번호는 SHADEX_DONGLE_PW (기본 admin)."""
    if not _dongle['busy'] and time.monotonic() - _dongle['at'] >= ttl:
        _dongle['busy'] = True
        threading.Thread(target=_dongle_refresh,
                         args=(base, pw or os.environ.get('SHADEX_DONGLE_PW', 'admin')), daemon=True).start()
    return _dongle['v']


# ---------- 와이파이 (비행 전 끈다) ----------
# 🔴 동글 와이파이·Pi5 와이파이는 ELRS 와 같은 2.4 GHz 다 — 비행 전에 끈다 (2026-11-08).
#    동글이 Pi5 에 USB 로 붙어 LTE 가 될 때만 끈다. 아니면 Pi5 가 그 와이파이로 붙어 있어 끄는 순간 끊긴다.
WIFI_IF = 'wlan0'
_wifi_lock = threading.Lock()


def _dongle_req(base, pw, cmd=None, data=None):
    """동글 goform — 세션이 풀렸으면 한 번 로그인하고 다시. cmd 는 읽을 칸, data 는 설정 본문."""
    import base64
    hdr = {'Referer': base + '/index.html'}
    for attempt in (0, 1):
        op = _dongle_opener()
        q = base + '/goform/goform_get_cmd_process?multi_data=1&isTest=false&cmd=loginfo' + (',' + cmd if cmd else '')
        with op.open(urllib.request.Request(q, headers=hdr), timeout=10) as r:
            d = json.loads(r.read())
        if d.get('loginfo') == 'ok':
            if data is None:
                return d
            with op.open(urllib.request.Request(base + '/goform/goform_set_cmd_process', headers=hdr,
                                                data=data.encode()), timeout=15) as r:
                return json.loads(r.read() or b'{}')
        if attempt:
            raise OSError('동글 로그인 실패')
        op.open(urllib.request.Request(
            base + '/goform/goform_set_cmd_process', headers=hdr,
            data=('isTest=false&goformId=LOGIN&password=' + base64.b64encode(pw.encode()).decode()).encode()),
            timeout=15).read()


def lte_usb(net=Path('/sys/class/net')):
    """동글이 USB(enx*)로 붙어 링크가 올라와 있나. RNDIS 는 operstate 가 'unknown' 이라 carrier 로 본다."""
    try:
        for p in net.glob('enx*'):
            if (p / 'carrier').read_text().strip() == '1':
                return True
    except OSError:
        pass
    return False


def pi_wifi_on(net=Path('/sys/class/net')):
    try:
        return (net / WIFI_IF / 'operstate').read_text().strip() == 'up'
    except OSError:
        return None


def wifi_state(base=DONGLE, pw=None):
    """{dongle: 켜짐 True·꺼짐 False·모름 None, pi: 같음, usb: 동글 USB 로 LTE}"""
    pw = pw or os.environ.get('SHADEX_DONGLE_PW', 'admin')
    try:
        with _wifi_lock:
            dongle = str(_dongle_req(base, pw, 'wifi_cur_state').get('wifi_cur_state')) == '1'
    except Exception:
        _dongle_reset()
        dongle = None
    return {'dongle': dongle, 'pi': pi_wifi_on(), 'usb': lte_usb()}


def wifi_off(target, base=DONGLE, pw=None, run=_run):
    """target 'dongle'|'pi' 를 끈다. 동글 USB 가 없으면 거절 (ValueError)."""
    if not lte_usb():
        raise ValueError('동글 USB 없음')
    pw = pw or os.environ.get('SHADEX_DONGLE_PW', 'admin')
    if target == 'dongle':
        with _wifi_lock:
            _dongle_req(base, pw, data='isTest=false&goformId=SET_WIFI_INFO&wifiEnabled=0')
    elif target == 'pi':          # lte-failover 와 같은 방법 — LTE 가 5초 넘게 끊기면 그쪽이 다시 켠다
        run(['sudo', '-n', 'systemctl', 'stop', 'netplan-wpa-wlan0.service'])
        run(['sudo', '-n', 'ip', 'link', 'set', WIFI_IF, 'down'])
    else:
        raise ValueError('target')
    return wifi_state(base, pw)


# ---------- 기내 녹화 캐시 ----------

def parse_range(h, size):
    """Range 머리 → (시작, 끝) 끝 포함. 없으면 None, 못 맞추면 ValueError. bytes=a-b · a- · -n 한 구간만."""
    if not h:
        return None
    m = re.fullmatch(r'\s*bytes=(\d*)-(\d*)\s*', h)
    if not m or (not m.group(1) and not m.group(2)):
        raise ValueError(h)
    if not m.group(1):
        n = int(m.group(2))
        if n == 0:
            raise ValueError(h)
        return max(0, size - n), size - 1
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else size - 1
    if a >= size or b < a:
        raise ValueError(h)
    return a, min(b, size - 1)


SNAP_SUFFIX = ('.html', '.js', '.css', '.svg', '.json', '.map', '.txt')


def snapshot_static(root, limit=5 * 1024 * 1024):
    """화면 코드(.html·.js·.css …)를 {상대경로: 바이트} 로 읽어 둔다. 모델·타일 같은 큰 파일은 디스크 그대로."""
    snap = {}
    for f in Path(root).rglob('*'):
        try:
            if f.is_file() and f.suffix.lower() in SNAP_SUFFIX and f.stat().st_size <= limit:
                snap[f.relative_to(root).as_posix()] = f.read_bytes()
        except OSError:
            pass
    return snap


def move_old_recs(old=OLD_RECCACHE, new=DEFAULT_RECCACHE):
    """예전 캐시 자리의 녹화를 새 자리로 옮긴다. 새 자리에 같은 이름이 있으면 옛것만 지운다. 옮긴 개수."""
    n = 0
    try:
        olds = [f for f in Path(old).glob('*.mp4') if REC_NAME.match(f.name)]
    except OSError:
        return 0
    if not olds:
        return 0
    Path(new).mkdir(parents=True, exist_ok=True)
    for f in olds:
        try:
            dst = Path(new) / f.name
            if dst.exists() and dst.stat().st_size == f.stat().st_size:
                f.unlink()
            elif not dst.exists():
                shutil.move(str(f), str(dst))
                n += 1
        except OSError:
            pass
    return n


# ---------- 본 로그 — 재생 데이터를 이 PC 에 둔다 (2026-11-23) ----------
# 로그를 한 번 재생하면 그 비행 전체(/api/playback/frames)를 여기에 남긴다. 다음부터는 웹·트래커에 안 묻고 바로 연다.
# 로그 목록은 여기 있는 것에 seen 을 붙인다 — 콕핏이 그 줄을 파란 글씨로 보인다. 지우지 않는다.
PB_CACHE = Path(os.environ.get('SHADEX_PBCACHE') or Path.home() / '.local' / 'share' / 'shadex' / 'playback').expanduser()


# ---------- 전파 (ESM 방탐) — 같은 Pi5 의 ESM 에서 방탐 결과를 받아, 지도에 필요한 것만 (2026-11-27 목업) ----------
# 앱이 전파 버튼을 켰을 때만 불린다 (기본 꺼짐). ESM 응답의 항적·기록 수는 버리고 추정 범위(중심·95 % 타원)만.
ESM_URL = os.environ.get('SHADEX_ESM', 'http://127.0.0.1:8765')


def esm_df():
    try:
        with urllib.request.urlopen(ESM_URL + '/api/df', timeout=2) as r:
            d = json.load(r)
    except Exception:
        return 503, {'error': 'ESM unavailable'}
    out = []
    for row in d.get('rows') or []:
        for f in (row.get('fixes') or []) if row.get('on') else []:   # 한 행(채널)에 송신기마다 fix 하나씩
            out.append({'name': row.get('name'), 'f': row.get('f'), 'lat': f['lat'], 'lon': f['lon'],
                        'a95': f['a95'], 'b95': f['b95'], 'ang': f['ang']})
    return 200, {'fixes': out}


class PbCache:
    def __init__(self, d=PB_CACHE):
        self.d = Path(d)

    def _f(self, name):
        return self.d / (re.sub(r'[^A-Za-z0-9._-]', '_', name)[:200] + '.json')

    def has(self, name):
        return bool(name) and self._f(name).is_file()

    def get(self, name):
        """(frames 바이트, info) — 없거나 깨졌으면 None."""
        try:
            data = self._f(name).read_bytes()
            j = json.loads(data)
        except (OSError, ValueError):
            return None
        info = {'state': 'ready', 'name': j.get('name', name), 'dur': j.get('dur'), 't0_utc': j.get('t0_utc'),
                'hz': j.get('hz'), 'home': j.get('home'), 'cached': True}
        return data, info

    def put(self, name, data):
        try:
            if not isinstance(json.loads(data), dict):
                return
            self.d.mkdir(parents=True, exist_ok=True)
            tmp = self._f(name).with_suffix('.part')
            tmp.write_bytes(data)
            tmp.replace(self._f(name))
        except (OSError, ValueError) as e:
            print('pbcache: %s 저장 실패 (%s)' % (name, e), file=sys.stderr, flush=True)

    def mark(self, rows):
        return [dict(x, seen=True) if isinstance(x, dict) and self.has(x.get('name')) else x for x in rows]


class RecCache:
    """Pi5 녹화를 이 PC 에 받아 둔다. 이름마다 한 번에 하나만 받고(.part → 이름 바꾸기), 받는 동안은 진행을 알려 준다."""

    def __init__(self, d=DEFAULT_RECCACHE, cap=REC_CACHE_CAP, clock=time.monotonic):
        self.d = Path(d)
        self.cap = cap
        self.clock = clock
        self.lock = threading.Lock()
        self.jobs = {}              # 이름 → {'state': 'fetching'|'error', 'got', 'size', 'code', 'at'}

    def file(self, name):
        f = self.d / name
        return f if f.is_file() else None

    def want(self, name, url):
        """(파일 경로, None) — 있다. (None, 진행 dict) — 받는 중이거나 실패 (없으면 받기를 시작한다)."""
        with self.lock:
            f = self.file(name)
            if f:
                return f, None
            j = self.jobs.get(name)
            if j and j['state'] == 'error' and self.clock() - j['at'] >= REC_RETRY_S:
                j = None
            if j is None:
                j = self.jobs[name] = {'state': 'fetching', 'got': 0, 'size': None}
                threading.Thread(target=self._get, args=(name, url, j), daemon=True).start()
            return None, dict(j)

    def job(self, name):
        """받는 중인 일 (공유 dict) — 없으면 None. 복사본이 아니라 진행이 계속 갱신된다."""
        with self.lock:
            return self.jobs.get(name)

    def _get(self, name, url, j):
        part = self.d / (name + '.part')
        try:
            self.d.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(url, headers={'X-SHADEX': '1'})
            with urllib.request.urlopen(req, timeout=30) as r, open(part, 'wb') as fh:
                n = r.headers.get('Content-Length')
                j['size'] = int(n) if n and n.isdigit() else None
                while True:
                    b = r.read1(REC_CHUNK)   # 온 만큼 — 진행(got)이 바로 보이게
                    if not b:
                        break
                    fh.write(b)
                    fh.flush()               # 받는 중 재생이 읽을 수 있게
                    j['got'] += len(b)
            if j['size'] is not None and j['got'] != j['size']:
                raise OSError('short read %d/%d' % (j['got'], j['size']))
            os.replace(part, self.d / name)
            with self.lock:
                j['state'] = 'done'
                self.jobs.pop(name, None)
            self.trim(keep=name)
        except Exception as e:
            try:
                part.unlink()
            except OSError:
                pass
            code = e.code if isinstance(e, urllib.error.HTTPError) else 502
            print('camrec: %s 못 받음 (%s)' % (name, e), file=sys.stderr, flush=True)
            with self.lock:
                j.update(state='error', code=code, at=self.clock())

    def trim(self, keep=None):
        """합이 cap 을 넘으면 오래 안 본(mtime) 것부터 지운다. keep 은 남긴다. cap 이 None 이면 안 지운다."""
        if self.cap is None:
            return
        try:
            fs = [(f.stat().st_mtime, f.stat().st_size, f) for f in self.d.glob('*.mp4') if REC_NAME.match(f.name)]
        except OSError:
            return
        total = sum(x[1] for x in fs)
        for _, size, f in sorted(fs):
            if total <= self.cap:
                break
            if f.name == keep:
                continue
            try:
                f.unlink()
                total -= size
            except OSError:
                pass


# ---------- 서버 ----------

class Ctx:
    def __init__(self, static=DEFAULT_STATIC, tracker='http://127.0.0.1:4400',
                 hb_send=None, rtl_send=None, clock=time.monotonic, cache=DEFAULT_CACHE,
                 fetch=http_fetch, vw_fetch=vw_fetch, run=_run, preflight_cmd=None, mission=None,
                 linkctl='http://127.0.0.1:4590', logsync=None, role='master',
                 master=DEFAULT_MASTER, peers=DEFAULT_PEERS, web=DEFAULT_WEB, lte=None, fc_control=True,
                 reccache=None, static_snapshot=False):
        # role: master = rim3·Pi5 (FC 와 붙는다) · remote = ku·gram·sw (화면은 같고 /api 는 master(Pi5)로 넘긴다)
        self.role = role
        # 🔴 FC 미션·파라미터는 rim3 에서만 (SHADEX_FC_CONTROL=0 — Pi5 백엔드). ku·gram·sw 는 Pi5 로 넘기므로 같이 막힌다
        self.fc_control = fc_control
        self.lte = lte                 # LteProbe — 링크 막대의 LTE 품질
        self.share_via = None          # 웹 중계(공유)를 켜고 끄는 곳 — rim3 는 Pi5 백엔드
        self.cam = os.environ.get('SHADEX_CAM', DEFAULT_CAM).rstrip('/')   # 캠 실시간 — share_via 가 있으면 그쪽으로 넘긴다
        self.pbcache = PbCache()
        self.reccache = RecCache(Path(reccache) if reccache else Path(cache).parent / 'camrec')   # main 은 DEFAULT_RECCACHE
        self.logsync_via = None        # 로그 올리기를 넘길 곳 — rim3 에 FC USB 가 없을 때 Pi5 백엔드
        self.logsync_force = False     # True 면 USB 유무와 상관없이 늘 넘긴다
        self.master = master.rstrip('/')
        self.peers = set(peers)
        self.web = web.rstrip('/')
        self.peer_cache = {}
        self.peer_lock = threading.Lock()
        self.static = Path(static).resolve()
        # 🔴 앱이 켜질 때의 화면 파일을 메모리에 담아 그것만 낸다 (2026-11-18) — 비행 중 화면이 다시 떠도(멈춤 복구)
        #    `git pull`·고치던 파일이 섞이지 않는다. 새 화면은 앱을 다시 켜야 반영된다.
        self.static_snap = snapshot_static(self.static) if static_snapshot else None
        self.tracker = tracker.rstrip('/')
        self.linkctl = linkctl.rstrip('/')
        self.hb = Heartbeat(hb_send or (lambda: None), clock)
        self.rtl_send = rtl_send
        self.pad = None
        self.cache = Path(cache)
        self.fetch = fetch
        self.vw_cache = self.cache.parent / 'vworld'
        self.vw_fetch = vw_fetch
        self.run = run
        self.preflight_cmd = preflight_cmd or (
            lambda t: [sys.executable, str(PREFLIGHT), '--stream', '--no-color', '-t', str(t)])
        self.pf_lock = threading.Lock()
        if role == 'remote':          # 원격은 FC 와 말하지 않는다 — 미션·로그 올리기는 master 가 한다
            mission = mission or False
            logsync = logsync or False
        if mission is None:
            from mission import MissionService, publish_fc_mission
            mission = MissionService(tracker=self.tracker, publish=publish_fc_mission)
        self.mission = mission
        if logsync is None:
            from logsync import LogSync
            logsync = LogSync(armed=self.armed)
        self.logsync = logsync

    def logsync_base(self):
        """로그 올리기를 넘길 백엔드 주소 — 이 PC 에 FC 가 있으면 None (직접 한다)."""
        if not self.logsync_via:
            return None
        if self.logsync_force or not (self.logsync and self.logsync.fc_present()):
            return self.logsync_via
        return None

    def armed(self):
        """트래커가 보는 시동 상태. 트래커가 없거나 링크가 끊겼으면(live=false) None (모른다)."""
        try:
            with urllib.request.urlopen(self.tracker + '/api/state?track=0', timeout=2) as r:
                d = json.loads(r.read())
            if not d.get('live'):
                return None
            return bool((d.get('d') or {}).get('armed'))
        except Exception:
            return None


def make_handler(ctx, peer=False):
    """peer=True 는 master 백엔드(Pi5·rim3)가 Tailscale 주소로 여는 두 번째 입구 — ku·gram·sw 의 앱 백엔드만 받는다."""
    class H(BaseHTTPRequestHandler):
        server_version = 'SHADEX'

        def log_message(self, *a):
            pass

        def _send(self, code, body=b'', ctype='application/json', extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode()
            extra = dict(extra or {})
            if (peer and len(body) > 1024 and 'gzip' in (self.headers.get('Accept-Encoding') or '')
                    and not ctype.startswith('image/')):
                body = gzip.compress(body, 6)          # 상태 JSON 5 KB → 1 KB (Pi5 LTE 업링크)
                extra['Content-Encoding'] = 'gzip'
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

        def _linkctl_state(self):
            try:
                req = urllib.request.Request(ctx.linkctl + '/state', headers={'X-SHADEX': '1'})
                with urllib.request.urlopen(req, timeout=2) as r:
                    return json.loads(r.read())
            except Exception:
                return None

        def _wait_rtl(self, secs):
            end = time.monotonic() + secs
            while True:
                r = self._tracker('/api/state?track=0')
                try:
                    j = json.loads(r[1]) if r and r[0] == 200 else {}
                except ValueError:
                    j = {}
                if j.get('live') and (j.get('d') or {}).get('mode') == 'AUTO.RTL':
                    return True
                if time.monotonic() >= end:
                    return False
                time.sleep(0.25)

        def _proxy(self, pathq):
            r = self._tracker(pathq)
            if r is None:
                return self._send(503, {'error': 'tracker unavailable'})
            self._send(r[0], r[1], r[2])

        def _linkctl(self, body=None):
            """링크 서비스 GET /state · POST /select 를 그대로 전한다. 없으면 503."""
            req = urllib.request.Request(
                ctx.linkctl + ('/state' if body is None else '/select'), data=body,
                method='GET' if body is None else 'POST',
                headers={'Content-Type': 'application/json', 'X-SHADEX': '1'})
            try:
                with urllib.request.urlopen(req, timeout=3) as r:
                    code, data = r.status, r.read()
            except urllib.error.HTTPError as e:
                code, data = e.code, e.read()
            except Exception:
                return self._send(503, {'error': 'link service unavailable'})
            if body is not None and code == 200:
                # 트래커 화면 경로도 같은 값으로 — 보이는 링크와 명령이 나가는 링크를 맞춘다
                try:
                    mode = json.loads(data)['mode']
                    if self._tracker('/api/link?pin=' + urllib.parse.quote(mode)) is None:
                        print('linkctl: tracker pin failed', file=sys.stderr)
                except (ValueError, KeyError, TypeError):
                    pass
            self._send(code, data)

        def _via(self, base, path, body=None):
            """다른 SHADEX 백엔드(Pi5)에 같은 요청을 넘긴다 — 웹 중계는 Pi5 가 한다."""
            try:
                code, data, ct = self._upstream(base, path, 'POST' if body is not None else 'GET', body,
                                                {'X-SHADEX': '1'}, timeout=15)
            except Exception:
                return self._send(503, {'error': 'Pi unavailable'})
            return self._send(code, data, ct)

        def _links(self):
            try:
                with urllib.request.urlopen(ctx.linkctl + '/state', timeout=2) as r:
                    st = json.loads(r.read())
            except Exception:
                st = None
            lte = ctx.lte.state() if ctx.lte else None
            return self._send(200, {'links': link_bars(st, lte), 'pi_bat': (lte or {}).get('pi_bat') if (lte or {}).get('ok') else None})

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
            d = d if isinstance(d, list) else []
            # 트래커 목록에는 판정(실비행·호버…)·시간·고도가 없다 — 웹 목록(랩서버 분석)에서 같은 이름으로 채운다.
            # 웹에 못 붙으면(현장 오프라인) 트래커 목록 그대로.
            info = web_log_info(ctx, [x.get('name') for x in d if isinstance(x, dict) and x.get('name')])
            if info:
                d = [{**info.get(x.get('name'), {}), **x} for x in d if isinstance(x, dict)]
            self._send(200, ctx.pbcache.mark(normalize_logs(d)))

        def _playback(self, u):
            """재생 열기·상태·프레임 — 이 PC 에 남긴 것이 있으면 그것으로, 없으면 원래 길(원격: 웹, 마스터: 트래커)로 받고 프레임을 남긴다."""
            p = u.path
            name = (urllib.parse.parse_qs(u.query).get('name') or [''])[0]
            hit = ctx.pbcache.get(name) if name else None
            if hit:
                return self._send(200, hit[0], 'application/json; charset=utf-8') if p == '/api/playback/frames' else self._send(200, hit[1])
            if ctx.role == 'remote':
                r = self._upstream(ctx.web, self.path, extra={'User-Agent': 'Mozilla/5.0 (SHADEX)'}, timeout=120)
            else:
                r = self._tracker(self.path)
            if r is None:
                return self._send(503, {'error': 'tracker unavailable'})
            if r[0] == 200 and name and p == '/api/playback/frames':
                ctx.pbcache.put(name, r[1])
            return self._send(r[0], r[1], r[2])

        # --- 정적 ---
        def _static(self, path):
            if path in ('/', '/cockpit'):
                path = '/cockpit.html'
            rel = urllib.parse.unquote(path).lstrip('/')
            f = (ctx.static / rel).resolve()
            if f != ctx.static and ctx.static not in f.parents:
                return self._send(403, {'error': 'forbidden'})
            snap = ctx.static_snap.get(rel) if ctx.static_snap is not None else None
            if snap is not None:
                return self._send(200, snap, MIME.get(f.suffix.lower(), 'application/octet-stream'))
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

        def _vworld(self, path):
            data = get_vworld(ctx.vw_cache, path[len('/vw/'):], ctx.vw_fetch)
            if data is None:
                return self._send(404, {'error': 'unavailable'})
            self._send(200, data, MIME.get(Path(path).suffix.lower(), 'application/octet-stream'))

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

        def _pipe(self, url, hdr=None):
            """캠 실시간(multipart JPEG)을 그대로 흘린다. 앱이 끊으면 위로도 끊겨 카메라 송출이 멈춘다.
            앱이 PIPE_WRITE_TIMEOUT 동안 안 받아 가도(멈춘·반쯤 끊긴 연결) 끊는다. 위의 오류 코드(409 busy)는 그대로."""
            if self.command == 'HEAD':
                return self._send(405, {'error': 'GET only'})
            try:
                up = urllib.request.urlopen(urllib.request.Request(url, headers=hdr or {}), timeout=15)
            except urllib.error.HTTPError as e:
                e.close()
                return self._send(e.code, {'error': 'busy' if e.code == 409 else 'cam error %d' % e.code})
            except Exception:
                return self._send(503, {'error': 'cam unavailable'})
            self.connection.settimeout(PIPE_WRITE_TIMEOUT)
            # 버퍼를 작게 — 망이 밀린 것이 캠까지 바로 전해져야 화질을 내린다 (크면 지연만 쌓인다)
            try:
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, PIPE_BUF)
                up.fp.raw._sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, PIPE_BUF)
            except (AttributeError, OSError):
                pass
            self.send_response(200)
            self.send_header('Content-Type', up.headers.get('Content-Type', 'application/octet-stream'))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.close_connection = True
            try:
                while True:
                    b = up.read1(65536)
                    if not b:
                        break
                    self.wfile.write(b)
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                up.close()

        # --- 기내 녹화 (로그 재생 중 캠) ---
        def _camfile(self, url):
            """Pi5: 캠 서비스의 녹화 파일을 그대로 흘린다 (Range 그대로, 메모리에 담지 않는다)."""
            hdr = {'X-SHADEX': '1'}
            if self.headers.get('Range'):
                hdr['Range'] = self.headers['Range']
            try:
                up = urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=30)
            except urllib.error.HTTPError as e:
                e.close()
                return self._send(e.code, {'error': 'cam error %d' % e.code})
            except Exception:
                return self._send(503, {'error': 'cam unavailable'})
            try:
                self.send_response(up.status)
                for k in ('Content-Type', 'Content-Length', 'Content-Range', 'Accept-Ranges'):
                    if up.headers.get(k):
                        self.send_header(k, up.headers[k])
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                if self.command != 'HEAD':
                    self.connection.settimeout(30)
                    while True:
                        b = up.read(REC_CHUNK)
                        if not b:
                            break
                        self.wfile.write(b)
            except OSError:
                self.close_connection = True
            finally:
                up.close()

        def _camrec(self, base, name):
            """보는 PC: 이 PC 캐시에 있으면 Range 로 낸다. 없으면 Pi5(base)에서 받기 시작하고 202 {state, got, size}."""
            f, j = ctx.reccache.want(name, base + '/api/cam/rec/' + name)
            if f is None:
                live = ctx.reccache.job(name)
                end = time.monotonic() + 10
                while live and live['state'] == 'fetching' and live['size'] is None and time.monotonic() < end:
                    time.sleep(0.05)       # 크기(Content-Length)를 알아야 Range 응답을 낸다
                if live is None:           # 그새 다 받았다
                    f = ctx.reccache.file(name)
                    return self._file(f) if f else self._send(502, {'state': 'error'})
                if live['state'] == 'error':
                    return self._send(live.get('code') or 502, {'state': 'error'})
                if live['size'] is None:
                    return self._send(202, {'state': 'fetching', 'got': live['got'], 'size': None})
                # 받는 중인 파일을 그대로 낸다 — 받아진 곳까지 바로 재생, 못 받은 곳은 받아질 때까지 기다린다
                return self._file(ctx.reccache.d / (name + '.part'), live)
            return self._file(f)

        def _file(self, f, live=None):
            try:
                fh = open(f, 'rb')
            except OSError:
                return self._send(404, {'error': 'not found'})
            with fh:
                size = live['size'] if live else os.fstat(fh.fileno()).st_size
                try:
                    os.utime(f)                    # 캐시 정리는 오래 안 본 것부터
                except OSError:
                    pass
                try:
                    rg = parse_range(self.headers.get('Range'), size)
                except ValueError:
                    return self._send(416, b'', extra={'Content-Range': 'bytes */%d' % size})
                a, b = rg or (0, size - 1)
                n = max(0, b - a + 1)
                self.send_response(206 if rg else 200)
                self.send_header('Content-Type', 'video/mp4')
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Length', str(n))
                if rg:
                    self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
                self.end_headers()
                if self.command == 'HEAD':
                    return
                fh.seek(a)
                pos, stall = a, time.monotonic()
                try:
                    while n > 0:
                        lim = n
                        if live and live['state'] == 'fetching':
                            lim = min(n, live['got'] - pos)
                        if lim <= 0:
                            if live['state'] != 'fetching' and live['state'] != 'done' or time.monotonic() - stall > 60:
                                break
                            time.sleep(0.05)   # 아직 못 받은 곳 — 받아질 때까지
                            continue
                        chunk = fh.read(min(REC_CHUNK, lim))
                        if not chunk:
                            break
                        stall = time.monotonic()
                        self.wfile.write(chunk)
                        pos += len(chunk)
                        n -= len(chunk)
                except OSError:
                    self.close_connection = True

        # --- 원격(ku·gram·sw) → master(Pi5) ---
        def _upstream(self, base, pathq, method='GET', body=None, extra=None, timeout=15):
            hdr = {'Accept-Encoding': 'gzip', **(extra or {})}
            if body is not None:
                hdr['Content-Type'] = 'application/json'
            req = cf_access.apply(urllib.request.Request(base + pathq, data=body, method=method, headers=hdr))   # 웹일 때만 붙는다 (Pi5 로는 안 간다)
            try:
                r = urllib.request.urlopen(req, timeout=timeout)
            except urllib.error.HTTPError as e:
                r = e
            data = r.read()
            if (r.headers.get('Content-Encoding') or '') == 'gzip':
                data = gzip.decompress(data)
            return r.status if hasattr(r, 'status') else r.code, data, r.headers.get('Content-Type', 'application/json')

        def _remote(self, u):
            """원격 앱: /api/* 를 master(Pi5 백엔드. 로그·재생은 웹)로 넘긴다."""
            p, pathq = u.path, self.path
            body = self._body() if self.command == 'POST' else None
            if p == '/api/alive':
                return self._send(200, {'ok': True})   # 이 창의 alive 는 어디로도 안 간다 — 하트비트는 rim3 앱 창만
            if p == '/api/role':
                return self._send(200, {'role': ctx.role, 'master': ctx.master, 'nonce': NONCE})
            if p == '/api/links':
                lte = ctx.lte.state() if ctx.lte else None
                return self._send(200, {'links': link_bars(None, lte), 'pi_bat': (lte or {}).get('pi_bat') if (lte or {}).get('ok') else None})
            try:
                if p == '/api/logs' or p.startswith('/api/playback/'):
                    code, data, ct = self._upstream(ctx.web, pathq, extra={'User-Agent': 'Mozilla/5.0 (SHADEX)'}, timeout=120)
                    if p == '/api/logs' and code == 200:
                        d = json.loads(data)
                        return self._send(200, ctx.pbcache.mark(normalize_logs(d if isinstance(d, list) else d.get('logs', []))))
                    return self._send(code, data, ct)
                if p == '/api/preflight/stream':
                    return self._remote_stream(pathq, body)
                if p == '/api/cam/live':
                    return self._pipe(ctx.master + '/api/cam/live', {'X-SHADEX': '1'})
                if p.startswith('/api/cam/rec/'):
                    name = p[len('/api/cam/rec/'):]
                    if not REC_NAME.match(name):
                        return self._send(404, {'error': 'not found'})
                    return self._camrec(ctx.master, name)
                key = pathq if self.command == 'GET' and p in PEER_CACHED else None
                if key:
                    with ctx.peer_lock:
                        hit = ctx.peer_cache.get(key)
                    if hit and time.monotonic() - hit[0] < PEER_CACHE_S:
                        return self._send(*hit[1])
                code, data, ct = self._upstream(ctx.master, pathq, self.command, body, {'X-SHADEX': '1'},
                                                timeout=120 if p.startswith('/api/mission') else 15)
                if key:
                    with ctx.peer_lock:
                        ctx.peer_cache[key] = (time.monotonic(), (code, data, ct))
                return self._send(code, data, ct)
            except Exception:
                return self._send(503, {'error': 'master unavailable'})

        def _remote_stream(self, pathq, body):
            req = urllib.request.Request(ctx.master + pathq, data=body or b'{}', method='POST',
                                         headers={'Content-Type': 'application/json', 'X-SHADEX': '1'})
            try:
                up = urllib.request.urlopen(req, timeout=180)
            except urllib.error.HTTPError as e:
                return self._send(e.code, e.read())
            self.send_response(up.status)
            self.send_header('Content-Type', up.headers.get('Content-Type', 'application/x-ndjson'))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.close_connection = True
            try:
                for line in iter(up.readline, b''):
                    self.wfile.write(line)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                up.close()

        def _guard(self, write, action=False):
            """이 창(127.0.0.1:4500)에서 온 요청만 받는다. 거부했으면 True.
            action: 무언가를 하는 GET (항적 지우기·링크 고정·캠 켜기) — <img>·fetch 가 X-SHADEX 를 못 붙이니
            Sec-Fetch-Site 로 남의 사이트를 막는다 (없음·same-origin·none 만 받는다).

            🔴 rim3 브라우저에 열린 남의 페이지가 이 포트로 요청을 보낼 수 있다(CSRF). 미션 업로드는
               기체까지 간다. Host 로 DNS 재바인딩을, Origin·Content-Type·X-SHADEX 로 남의 페이지를 막는다
               — X-SHADEX 같은 비표준 헤더는 사전 확인(OPTIONS)을 거쳐야 하는데 이 서버는 OPTIONS 를 안 받는다.
            """
            if peer:
                # 원격 입구: ku·gram·sw 의 앱 백엔드(파이썬)만. 브라우저(Origin)·다른 주소·헤더 없는 요청은 거부.
                p = urllib.parse.urlparse(self.path).path
                if self.client_address[0] not in ctx.peers:
                    bad = 'peer'
                elif self.headers.get('Origin') or self.headers.get('X-SHADEX') != '1':
                    bad = 'header'
                elif not p.startswith('/api/') or p == '/api/alive':
                    bad = 'path'                       # 🔴 지상국 하트비트(alive)는 rim3 앱 창만 살린다 — peer 입구는 alive 를 거부한다
                elif (self.command == 'POST'
                      and (self.headers.get('Content-Type') or '').split(';')[0].strip() != 'application/json'):
                    bad = 'content-type'
                else:
                    return False
            elif not local_host(self.headers.get('Host')):
                bad = 'host'
            elif action and (self.headers.get('Sec-Fetch-Site') or 'none') not in ('same-origin', 'none'):
                bad = 'site'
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
            if self._guard(write=p in FC_ROUTES, action=p in ACTION_GETS or p.startswith('/api/cam/rec/')):
                return
            if p == '/api/sim/params':
                return self._send(200, sim_params())
            if p == '/api/pad':   # 연습 탭 — 이 PC 에 꽂힌 조종기(USB 조이스틱). 원격 앱도 자기 PC 것을 읽는다
                if ctx.pad is None:
                    from pad import Pad
                    ctx.pad = Pad()
                return self._send(200, ctx.pad.state())
            if p in ('/api/playback/open', '/api/playback/info', '/api/playback/frames'):
                try:
                    return self._playback(u)
                except Exception as e:
                    return self._send(502, {'error': str(e)})
            if ctx.role == 'remote' and p.startswith('/api/'):
                return self._remote(u)
            if p == '/api/role':
                return self._send(200, {'role': ctx.role, 'nonce': NONCE})
            if p in FC_ROUTES and not ctx.fc_control:
                return self._send(403, {'ok': False, 'error': 'rim3 에서만'})
            if peer and ctx.fc_control and (p in FC_ROUTES or (p == '/api/link' and 'pin' in u.query)):
                return self._send(403, {'ok': False, 'error': 'rim3 앱에서만'})   # 🔴 rim3 의 Tailscale 입구 — FC 쓰기·링크 고정은 rim3 창만
            if p == '/api/share':
                if ctx.share_via:
                    return self._via(ctx.share_via, '/api/share')
                try:
                    return self._send(200, {'on': share_status(ctx.run)})
                except Exception as e:
                    return self._send(500, {'error': str(e)})
            if p == '/api/cam/live':
                if ctx.share_via:
                    return self._pipe(ctx.share_via + '/api/cam/live', {'X-SHADEX': '1'})
                return self._pipe(ctx.cam + '/live')
            if p == '/api/cam/recs':
                return self._via(ctx.share_via or ctx.cam, '/api/cam/recs' if ctx.share_via else '/recs')
            if p.startswith('/api/cam/rec/'):
                name = p[len('/api/cam/rec/'):]
                if not REC_NAME.match(name):
                    return self._send(404, {'error': 'not found'})
                if ctx.share_via:              # rim3: Pi5 에서 받아 이 PC 에 둔다
                    return self._camrec(ctx.share_via, name)
                return self._camfile(ctx.cam + '/rec/' + name)   # Pi5: 캠 서비스 것을 그대로
            if p == '/api/esm/df':           # 전파 버튼 — 켠 앱이 3초마다 묻는다. rim3: Pi5 로, Pi5: ESM(같은 Pi) 의 방탐 결과를 줄여서
                if ctx.share_via:
                    return self._via(ctx.share_via, '/api/esm/df')
                return self._send(*esm_df())
            if p == '/api/wifi':
                if ctx.share_via:
                    return self._via(ctx.share_via, '/api/wifi')
                return self._send(200, wifi_state())
            if p == '/api/hb':
                age, sent_age = ctx.hb.age(), ctx.hb.sent_age()
                return self._send(200, {'sending': ctx.hb.sending(),
                                        'last_alive_age': None if age is None else round(age, 2),
                                        'sent': ctx.hb.sent,
                                        'last_sent_age': None if sent_age is None else round(sent_age, 2),
                                        'thread_alive': ctx.hb.running()})
            if p == '/api/logs':
                return self._logs(u.query)
            if p == '/api/logs/sync':
                base = ctx.logsync_base()
                if base:
                    return self._via(base, '/api/logs/sync')
                return self._send(200, ctx.logsync.status())
            if p == '/api/mission':
                return self._send(*ctx.mission.get_mission())
            if p == '/api/mission/params':
                return self._send(*ctx.mission.get_params())
            if p == '/api/pitot':
                return self._send(*ctx.mission.pitot_state())
            if p == '/api/missions':
                return self._send(*ctx.mission.list_missions())
            if p.startswith('/api/missions/'):
                name = urllib.parse.unquote(p[len('/api/missions/'):])
                return self._send(*ctx.mission.load_mission(name))
            if p == '/api/linkctl':
                return self._linkctl()
            if p == '/api/links':
                return self._links()
            if p == '/api/lte':
                return self._send(200, dict(dongle_status(), fc_usb=fc_usb_present(), pi_bat=pi_battery(),
                                            health=pi_health() if 'health' in u.query else None))
            if p == '/api/push':
                return self._send(200, {'pending': ctx.mission.push.pending})
            if p in PROXY_EXACT or p.startswith(PROXY_PREFIX):
                return self._proxy(self.path)
            if p.startswith('/tiles/'):
                return self._tile(p)
            if p.startswith('/vw/'):
                return self._vworld(p)
            if p.startswith('/api/'):
                return self._send(404, {'error': 'not found'})
            self._static(p)

        do_HEAD = do_GET

        def do_POST(self):
            u = urllib.parse.urlparse(self.path)
            if self._guard(write=True):
                return
            if ctx.role == 'remote':
                return self._remote(u)
            if u.path in FC_ROUTES and not ctx.fc_control:
                self._body()
                return self._send(403, {'ok': False, 'error': 'rim3 에서만'})
            if peer and ctx.fc_control and (u.path in FC_ROUTES or u.path in ('/api/linkctl', '/api/rtl')):
                self._body()
                return self._send(403, {'ok': False, 'error': 'rim3 앱에서만'})   # 🔴 rim3 의 Tailscale 입구 — FC 쓰기·링크 선택은 rim3 창만
            if u.path == '/api/logs/sync':
                d = self._json()
                base = ctx.logsync_base()
                if base:
                    return self._via(base, '/api/logs/sync', json.dumps(d or {}).encode())
                return self._send(200, ctx.logsync.start(dry=bool((d or {}).get('dry'))))
            if u.path == '/api/logs/delete':
                # 랩서버·이 PC 의 사본을 지우고, Pi5 에 미리 받아 둔 사본도 지운다 (local: Pi5 는 사본만)
                d = self._json()
                if not isinstance(d, dict) or not ctx.logsync:
                    return self._send(400, {'ok': False, 'error': 'need json'})
                if ctx.armed() is True:
                    return self._send(409, {'ok': False, 'error': '비행 중'})
                code, r = ctx.logsync.delete(d.get('name'), d.get('flight'), lab=not d.get('local'))
                if code == 200 and ctx.logsync_via and not d.get('local'):
                    try:
                        self._upstream(ctx.logsync_via, '/api/logs/delete', 'POST',
                                       json.dumps({**d, 'local': True}).encode(), {'X-SHADEX': '1'}, timeout=15)
                    except Exception:
                        r['pi'] = 'unavailable'
                return self._send(code, r)
            if u.path == '/api/alive':
                self._body()
                ctx.hb.alive()
                return self._send(200, {'ok': True})
            if u.path == '/api/preflight/stream':
                self._body()
                return self._preflight(u.query)
            if u.path == '/api/pitot':
                self._body()
                return self._send(*ctx.mission.pitot_start())
            if u.path in ('/api/mission/params', '/api/missions/delete', '/api/missions/rename'):
                d = self._json()
                if not isinstance(d, dict):
                    return self._send(400, {'ok': False, 'error': 'need json'})
                if u.path == '/api/mission/params':
                    return self._send(*ctx.mission.set_params(d.get('values')))
                if u.path == '/api/missions/delete':
                    return self._send(*ctx.mission.delete_mission(d.get('name')))
                return self._send(*ctx.mission.rename_mission(d.get('name'), d.get('to')))
            if u.path in ('/api/mission/check', '/api/mission/upload', '/api/missions/save'):
                d = self._json()
                if d is None or not isinstance(d.get('items'), list):
                    return self._send(400, {'ok': False, 'error': 'need {"items":[...]}'})
                if u.path == '/api/mission/check':
                    return self._send(*ctx.mission.check(d['items']))
                if u.path == '/api/mission/upload':
                    return self._send(*ctx.mission.upload(d['items'], d.get('name'), d.get('default_alt')))
                return self._send(*ctx.mission.save_mission(d.get('name'), d['items'], d.get('default_alt')))
            if u.path == '/api/linkctl':
                d = self._json()
                if d is None or d.get('mode') not in ('auto', 'USB', 'LTE', 'ELRS'):
                    return self._send(400, {'error': 'need {"mode":"auto|USB|LTE|ELRS"}'})
                return self._linkctl(json.dumps({'mode': d['mode']}).encode())
            if u.path == '/api/rtl':
                self._body()
                # 🔴 RTL 은 rim3 앱만 (2026-11-18) — Pi5 백엔드(fc_control 꺼짐)는 ku·gram·sw 뷰어의 입구다
                if not ctx.fc_control:
                    return self._send(403, {'ok': False, 'error': 'rim3 앱에서만'})
                if ctx.rtl_send is None:
                    return self._send(503, {'ok': False, 'error': 'no link'})
                code, err, via = rtl_gate(self._linkctl_state())   # 링크 서비스를 거친다. 보내기 전에 그 상태를 본다
                if code:
                    return self._send(code, {'ok': False, 'error': err})
                threading.Thread(target=rtl_burst, args=(ctx.rtl_send, RTL_REPEAT, RTL_GAP), daemon=True).start()
                # 보낸 뒤 FC 가 RTL 로 바뀌었는지 — 하행이 끊겼으면 확인할 길이 없다(confirmed False)
                return self._send(200, {'ok': True, 'via': via, 'confirmed': self._wait_rtl(RTL_CONFIRM_S)})
            if u.path == '/api/wifi':
                d = self._json() or {}
                if ctx.share_via:
                    return self._via(ctx.share_via, '/api/wifi', json.dumps({'off': d.get('off')}).encode())
                try:
                    return self._send(200, wifi_off(d.get('off')))
                except ValueError as e:
                    return self._send(409, {'error': str(e)})
                except Exception as e:
                    return self._send(502, {'error': str(e)})
            if u.path == '/api/share':
                try:
                    on = bool(json.loads(self._body() or b'{}')['on'])
                except (ValueError, KeyError, TypeError):
                    return self._send(400, {'error': 'need {"on":bool}'})
                if ctx.share_via:
                    return self._via(ctx.share_via, '/api/share', json.dumps({'on': on}).encode())
                try:
                    return self._send(200, {'on': share_set(on, ctx.run)})
                except Exception as e:
                    return self._send(500, {'error': str(e)})
            self._send(404, {'error': 'not found'})

    return H


LOCAL_NAMES = ('127.0.0.1', 'localhost', '[::1]')
# FC 와 미션·파라미터를 주고받는 길 — SHADEX_FC_CONTROL=0 이면 거부한다 (저장된 .plan 목록·읽기는 된다)
FC_ROUTES = ('/api/mission', '/api/mission/params', '/api/mission/upload', '/api/pitot')
ACTION_GETS = ('/api/reset', '/api/link', '/api/cam/live')
NONCE = os.environ.get('SHADEX_NONCE', '')   # 앱이 띄운 자식인지 — /api/role 이 돌려준다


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


def make_server(ctx, host='127.0.0.1', port=4500, peer=False):
    srv = ThreadingHTTPServer((host, port), make_handler(ctx, peer))
    srv.daemon_threads = True
    return srv


WEB_LOG_KEYS = ('badge', 'auto', 'duration', 'alt_max', 'speed_max', 'cur_max', 'flight', 'armed', 'corrupt', 'error')
WEB_LOG_TTL = 300.0
WEB_LOG_RETRY = 30.0      # 요약이 없는 로그가 목록에 있을 때 — 업로드 직후 랩서버 분석을 기다린다
_web_logs = {'at': None, 'info': {}}      # None — 첫 호출은 늘 받는다
_web_logs_lock = threading.Lock()


def web_log_info(ctx, names=()):
    """웹(랩서버) 로그 목록의 판정·요약 — 이름 → 칸. 5분 묵혀 쓴다(기록 탭을 열 때만 묻는다).
    names 중 요약이 없는 것이 있으면(방금 올린 로그) 30초만 지났어도 다시 받는다.
    동시에 온 요청은 앞 요청이 받아 올 때까지 기다린다 — 앱 시작 직후 하단 칸·로그 탭이 함께 묻는다."""
    with _web_logs_lock:
        return _web_log_fetch(ctx, names)


def _web_log_fetch(ctx, names=()):
    now = time.monotonic()
    age = None if _web_logs['at'] is None else now - _web_logs['at']
    fresh = age is not None and (age < WEB_LOG_TTL if all(n in _web_logs['info'] for n in names) else age < WEB_LOG_RETRY)
    if fresh or (age is not None and now < _web_logs.get('fail_until', 0)):   # 못 붙은 직후엔 30초 쉰다
        return _web_logs['info']
    _web_logs['at'] = now
    try:
        req = cf_access.apply(urllib.request.Request(ctx.web + '/api/logs', headers={'User-Agent': 'Mozilla/5.0 (SHADEX)', 'Accept-Encoding': 'gzip'}))
        with urllib.request.urlopen(req, timeout=8) as r:
            data = r.read()
            if (r.headers.get('Content-Encoding') or '') == 'gzip':
                data = gzip.decompress(data)
        rows = json.loads(data)
        _web_logs['info'] = {x['name']: {k: x[k] for k in WEB_LOG_KEYS if k in x}
                             for x in rows if isinstance(x, dict) and x.get('name')}
        _web_logs['fail_until'] = 0
    except Exception:
        _web_logs['at'] = now - WEB_LOG_TTL + 30      # 못 붙으면 30초 뒤 다시
        _web_logs['fail_until'] = now + 30
    return _web_logs['info']


def tailscale_ip():
    try:
        out = subprocess.run(['tailscale', 'ip', '-4'], capture_output=True, text=True, timeout=5).stdout
        return out.split()[0] if out.split() else None
    except Exception:
        return None


def peer_entry(ctx, port, stop, period=PEER_RETRY_S):
    """Tailscale 입구(ku·gram·sw 앱)를 연다. 주소가 없거나 못 열면 period 초마다 다시 — 절대 죽지 않는다.
    (Pi5 가 재부팅되면 tailscaled 보다 먼저 떠서 주소가 없다 — 그때 한 번만 보고 포기하면 ku·gram·sw 가 영영 못 붙는다.)"""
    said = False
    while not stop.is_set():
        ip = tailscale_ip()
        try:
            if not ip:
                raise OSError('Tailscale 주소 없음')
            psrv = make_server(ctx, ip, port, peer=True)
        except Exception as e:
            if not said:
                print(f'peer entry: {e} — {period:g}초마다 다시 (ku·gram·sw 원격 앱은 아직 못 붙는다)',
                      file=sys.stderr, flush=True)
                said = True
            stop.wait(period)
            continue
        threading.Thread(target=psrv.serve_forever, daemon=True).start()
        print(f'SHADEX peer entry http://{ip}:{psrv.server_address[1]} ← {",".join(sorted(ctx.peers))}', flush=True)
        return psrv
    return None


def exit_with_parent():
    """앱(Electron)이 stdin 파이프를 쥐고 있다 — 앱이 죽으면 EOF 가 오고 백엔드도 내린다 (하트비트가 남지 않게).
    fd 0 은 /dev/null 로 바꿔 자식(ssh·preflight)이 이 파이프를 물려받지 않게 한다."""
    fd = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)

    def watch():
        try:
            while os.read(fd, 4096):
                pass
        except OSError:
            pass
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=4500)
    ap.add_argument('--cache', default=str(DEFAULT_CACHE))
    ap.add_argument('--tracker', default=os.environ.get('SHADEX_TRACKER', 'http://127.0.0.1:4400'))
    ap.add_argument('--hb-port', type=int, default=14561)
    # 하트비트·RTL 을 보낼 곳. rim3 는 shadex-link 상행(127.0.0.1:14561 → USB·LTE·ELRS 전부), Pi5 는 자기 브리지(<tailscale>:14550)
    ap.add_argument('--fc-udp', default=os.environ.get('SHADEX_FC_UDP', ''))
    ap.add_argument('--lte', default=os.environ.get('SHADEX_LTE', DEFAULT_LTE),
                    help="LTE 링크 품질을 물을 Pi5 백엔드. 'off' 면 안 묻는다 (원격 앱은 master 를 묻는다)")
    ap.add_argument('--linkctl', default='http://127.0.0.1:4590')
    # rim3 면 master, 아니면 remote (ku·gram·sw). Pi5 는 SHADEX_ROLE=master 로 덮는다.
    ap.add_argument('--role', choices=('master', 'remote'),
                    default=os.environ.get('SHADEX_ROLE') or ('master' if socket.gethostname() == MASTER_HOST else 'remote'))
    ap.add_argument('--master', default=os.environ.get('SHADEX_MASTER', DEFAULT_MASTER))
    ap.add_argument('--peers', default=os.environ.get('SHADEX_PEERS', ','.join(DEFAULT_PEERS)))
    ap.add_argument('--web', default=os.environ.get('SHADEX_WEB', DEFAULT_WEB))
    a = ap.parse_args()
    if os.environ.get('SHADEX_STDIN_WATCH') == '1':
        exit_with_parent()
        # 🔴 앱이 띄운 백엔드는 SIGTERM 을 무시한다 (2026-11-18) — `pkill`·세션 종료가 그룹 전체에 보내면 앱이 닫기
        #    확인(시동 중이면 묻는다)을 하기도 전에 하트비트가 멈췄다. 앱은 stdin 을 닫아 내린다(exit_with_parent).
        import signal
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    master = a.role == 'master'
    fc_host, _, fc_port = a.fc_udp.rpartition(':') if a.fc_udp else ('127.0.0.1', '', str(a.hb_port))
    fc_port = int(fc_port)
    lte_url = a.master if not master else (None if a.lte == 'off' else a.lte)
    probe = LteProbe(lte_url) if lte_url else None
    ctx = Ctx(tracker=a.tracker, cache=a.cache, linkctl=a.linkctl, role=a.role, master=a.master,
              peers=[x for x in a.peers.split(',') if x], web=a.web, lte=probe,
              hb_send=udp_gcs_sender(fc_host, fc_port) if master else None,
              rtl_send=udp_rtl_sender(fc_host, fc_port) if master else None,
              fc_control=os.environ.get('SHADEX_FC_CONTROL', '1') != '0', reccache=DEFAULT_RECCACHE,
              static_snapshot=os.environ.get('SHADEX_STDIN_WATCH') == '1')   # 앱이 띄운 백엔드만 (Pi5·손으로 띄운 것은 디스크 그대로)
    moved = move_old_recs()
    if moved:
        print('camrec: 예전 캐시에서 %d개를 %s 로 옮겼다' % (moved, DEFAULT_RECCACHE), flush=True)
    # 🔴 웹 중계는 기체 Pi5 가 한다 (2026-11-06) — rim3 의 「공유」 버튼은 Pi5 의 shade-livepush 를 켜고 끈다
    ctx.share_via = os.environ.get('SHADEX_SHARE_VIA', lte_url if master else '') or None
    # 로그 올리기도 같다 — rim3 에 FC USB 가 없으면 Pi5 백엔드가 한다 (SHADEX_LOGSYNC_VIA 로 늘 넘기게 할 수도 있다)
    ctx.logsync_force = bool(os.environ.get('SHADEX_LOGSYNC_VIA'))
    ctx.logsync_via = os.environ.get('SHADEX_LOGSYNC_VIA', lte_url if master else '') or None
    stop = threading.Event()
    if probe:
        threading.Thread(target=probe.run, args=(stop,), daemon=True).start()
    from logsync import PREFETCH
    if PREFETCH and ctx.logsync:   # 기체 Pi5 — 시동 꺼지면 FC 로그를 USB 로 미리 받아 둔다
        threading.Thread(target=ctx.logsync.watch, args=(stop,), daemon=True).start()
    srv = make_server(ctx, '127.0.0.1', a.port)       # 로컬 입구 먼저 — Tailscale 입구는 실패해도 치명적이지 않다
    print(f'SHADEX backend http://127.0.0.1:{a.port} ({a.role})', flush=True)
    if master:                     # 🔴 지상국 하트비트는 rim3 만
        threading.Thread(target=ctx.hb.run, args=(stop,), daemon=True).start()
        threading.Thread(target=peer_entry, args=(ctx, a.port, stop), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


if __name__ == '__main__':
    main()
