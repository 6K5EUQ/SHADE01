#!/usr/bin/env python3
"""SHADEX 캠 — 기체 Pi5 카메라. 시동 중엔 Pi5 에 녹화하고, 앱이 보면 실시간 화면을 낸다.

  시동(ARM)   → 720p 30fps H.264 녹화 시작, 해제(DISARM) → 끝. 파일은 REC_DIR 에만 남는다.
  앱이 보는 중 → 640×360 MJPEG 를 GET /live 로 낸다 (multipart). 연결이 끊기면 송출도 멈춘다.
  둘 다 아니면 카메라를 끈다. 시동 꺼진 채로 보면 송출만 하고 저장은 안 한다.

카메라는 한 프로세스만 잡을 수 있어 rpicam-vid 하나가 YUV 를 내고, 여기서 녹화(ffmpeg libx264)와
실시간(ffmpeg mjpeg, 3장에 1장)으로 나눠 준다. Pi5 엔 H.264 하드웨어 인코더가 없다 — superfast 로 약 1코어.

시동 상태는 Pi5 트래커(127.0.0.1:4400)에서 읽는다. FC 로는 아무것도 안 보낸다. 링크가 끊겨 모르는
동안은 녹화를 이어 간다 (추락 때 남기려고) — 다만 LOST_STOP_S 넘게 모르면 끝낸다.

127.0.0.1 에만 연다. 앱은 Pi5 백엔드(/api/cam/live)를 거친다.
  GET /status  {camera, rec, file, viewers}
  GET /live    multipart/x-mixed-replace JPEG — 한 명만 (먼저 온 쪽). 보는 중이면 409 {"error":"busy"}

녹화 파일은 REC_KEEP_DAYS 지나면 지운다 (켤 때와 한 시간마다).
"""

import json
import os
import queue
import re
import signal
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get('CAM_PORT', '8092'))
TRACKER = os.environ.get('CAM_TRACKER', 'http://127.0.0.1:4400')
REC_DIR = Path(os.environ.get('CAM_REC_DIR', str(Path.home() / 'shade-cam' / 'rec')))
W, H, FPS = 1280, 720, 30
LIVE_W, LIVE_H, LIVE_EVERY, LIVE_Q = 640, 360, 3, 9     # 10 fps, mjpeg -q:v (작을수록 좋고 크다)
FRAME = W * H * 3 // 2
VIEW_GRACE_S = 5.0          # 마지막 시청자가 나가고 이만큼 뒤 카메라를 끈다 (재접속에 끄고 켜지 않게)
LOST_STOP_S = 600.0         # 시동 상태를 모른 채 이만큼 지나면 녹화를 끝낸다
POLL_S = 0.5
REC_RETRY_S = 10.0          # 녹화 ffmpeg 가 죽으면 이만큼 뒤에 다시 (디스크가 찼을 때 0.5초마다 띄우지 않게)
REC_KEEP_DAYS = 30
REC_NAME = re.compile(r'^\d{8}_\d{6}(_\d+)?\.mp4$')
LIVE_WRITE_TIMEOUT = 5.0    # 시청자에게 한 장 쓰는 데 이보다 오래 걸리면(멈춘·반쯤 끊긴 연결) 끊는다

CAM_ARGV = ['rpicam-vid', '-n', '-t', '0', '--codec', 'yuv420', '--width', str(W), '--height', str(H),
            '--framerate', str(FPS), '--mode', '1640:1232:10', '-o', '-']
RAW_IN = ['-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', f'{W}x{H}']
REC_ARGV = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-use_wallclock_as_timestamps', '1', *RAW_IN, '-i', '-',
            '-c:v', 'libx264', '-preset', 'superfast', '-crf', '23', '-g', str(FPS * 2), '-threads', '2',
            '-fps_mode', 'passthrough',
            # 조각 mp4 — 전원이 끊겨도 쓴 데까지 재생된다
            '-movflags', '+frag_keyframe+empty_moov+default_base_moof', '-f', 'mp4']
# 실시간 화질 단계 (2026-11-08) — 망이 밀리면 내리고 여유가 생기면 올린다. (폭, 높이, mjpeg -q:v, 몇 장에 한 장)
LIVE_LEVELS = [(LIVE_W, LIVE_H, LIVE_Q, LIVE_EVERY),   # 10 fps
               (640, 360, 14, 4),                      # 7.5 fps
               (480, 270, 16, 6),                      # 5 fps
               (320, 180, 20, 10)]                     # 3 fps
ADAPT_S = 3.0           # 이 간격마다 보낸 장수 / 만든 장수를 본다
ADAPT_DOWN = 0.7        # 이보다 적게 보냈으면 한 단계 내린다
ADAPT_UP = 0.98         # 이 이상을 ADAPT_UP_N 번 연속이면 한 단계 올린다
ADAPT_UP_N = 3
LIVE_SNDBUF = 64 * 1024  # 보내기 버퍼를 작게 — 망이 밀리면 바로 느끼게 (커지면 지연만 쌓인다)


def live_argv(level):
    w, h, q, every = LIVE_LEVELS[level]
    return ['ffmpeg', '-hide_banner', '-loglevel', 'error', *RAW_IN, '-framerate', str(FPS // every), '-i', '-',
            '-vf', f'scale={w}:{h}', '-c:v', 'mjpeg', '-q:v', str(q), '-f', 'image2pipe', '-']


LIVE_ARGV = live_argv(0)


def adapt(level, sent, made, good):
    """(새 단계, 연속 좋음 횟수). sent/made = 이번 간격에 보낸/만든 장수."""
    if made <= 0:
        return level, good
    r = sent / made
    if r < ADAPT_DOWN:
        return min(level + 1, len(LIVE_LEVELS) - 1), 0
    if r >= ADAPT_UP:
        good += 1
        if good >= ADAPT_UP_N and level > 0:
            return level - 1, 0
        return level, good
    return level, 0


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def kill(p, wait=5):
    if p is None:
        return
    try:
        if p.stdin:
            p.stdin.close()
    except OSError:
        pass
    try:
        p.wait(wait)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


class Feed:
    """프레임을 받아 ffmpeg 하나에 넘긴다. 못 따라오면 버린다 (카메라를 막지 않게)."""

    def __init__(self, argv, out=None):
        self.p = subprocess.Popen(argv + ([out] if out else []), stdin=subprocess.PIPE,
                                  stdout=None if out else subprocess.PIPE, stderr=None)
        self.q = queue.Queue(maxsize=8)
        self.dropped = 0
        threading.Thread(target=self._pump, daemon=True).start()

    def put(self, buf):
        try:
            self.q.put_nowait(buf)
        except queue.Full:
            self.dropped += 1

    def _pump(self):
        while True:
            b = self.q.get()
            if b is None:
                break
            try:
                self.p.stdin.write(b)
            except (BrokenPipeError, ValueError, OSError):
                break
        kill(self.p)

    def close(self):
        """절대 막히지 않는다 — 잠금을 쥔 채 불러도 된다. 쌓인 프레임은 버리고 끝 표시만 넣는다."""
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        try:
            self.q.put_nowait(None)
        except queue.Full:
            pass
        threading.Thread(target=self._reap, daemon=True).start()

    def _reap(self):
        """쓰기에서 멈춘 채(ffmpeg 가 안 읽는다) 끝 표시를 못 보면 죽인다."""
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()

    def alive(self):
        return self.p.poll() is None


class Busy(Exception):
    """이미 다른 시청자가 보고 있다."""


class Cam:
    def __init__(self):
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.proc = None            # rpicam-vid
        self.rec = None             # Feed (녹화)
        self.rec_file = None
        self.live = None            # Feed (실시간)
        self.jpg = None             # (seq, bytes)
        self.viewers = 0
        self.level = 0              # 실시간 화질 단계 (LIVE_LEVELS)
        self.made = 0               # 실시간 ffmpeg 가 낸 장수 (누적)
        self.left_at = 0.0          # 마지막 시청자가 나간 시각
        self.want_rec = False
        self.rec_retry_at = 0.0     # 녹화가 죽었으면 이 시각(monotonic)까지 다시 안 띄운다

    # --- 카메라 ---
    def _cam_on(self):
        if self.proc and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen(CAM_ARGV, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        log('camera on')

    def _cam_off(self):
        p, self.proc = self.proc, None
        if p is None:
            return
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        threading.Thread(target=self._reap_cam, args=(p,), daemon=True).start()   # 잠금을 쥔 채 기다리지 않는다
        log('camera off')

    @staticmethod
    def _reap_cam(p):
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()

    def _read(self, p):
        n = 0
        buf = bytearray(FRAME)
        view = memoryview(buf)
        while True:
            got = 0
            while got < FRAME:
                k = p.stdout.readinto(view[got:])
                if not k:
                    return
                got += k
            frame = bytes(buf)
            with self.lock:
                if self.proc is not p:
                    return
                rec, live = self.rec, self.live
            if rec:
                rec.put(frame)
            if live and n % LIVE_LEVELS[self.level][3] == 0:
                live.put(frame)
            n += 1

    # --- 녹화 ---
    def _rec_on(self, now):
        if self.rec and self.rec.alive():
            return
        if self.rec:                # 녹화 ffmpeg 가 죽었다 (디스크 가득 등)
            self.rec.close()
            self.rec = None
            self.rec_retry_at = now + REC_RETRY_S
            log('rec died', self.rec_file.name, '- retry in %.0f s' % REC_RETRY_S)
        if now < self.rec_retry_at:
            return
        REC_DIR.mkdir(parents=True, exist_ok=True)
        stem = time.strftime('%Y%m%d_%H%M%S')
        f, k = REC_DIR / (stem + '.mp4'), 0
        while f.exists():           # 같은 초에 다시 띄웠다 — 덮지 않는다 (ffmpeg 는 묻느라 멈춘다)
            k += 1
            f = REC_DIR / ('%s_%d.mp4' % (stem, k))
        self.rec_file = f
        self.rec = Feed(REC_ARGV, str(self.rec_file))
        log('rec start', self.rec_file.name)

    def _rec_off(self):
        r, self.rec = self.rec, None
        if r:
            r.close()
            log('rec stop', self.rec_file.name, 'dropped', r.dropped)

    # --- 실시간 ---
    def _live_on(self):
        if self.live and self.live.alive():
            return
        if self.live:
            self.live.close()
        self.live = Feed(live_argv(self.level))
        threading.Thread(target=self._jpegs, args=(self.live,), daemon=True).start()

    def _live_off(self):
        f, self.live = self.live, None
        if f:
            f.close()

    def _jpegs(self, f):
        """ffmpeg mjpeg 출력을 JPEG 한 장씩 자른다 (EOI FFD9 — 엔트로피 데이터엔 안 나온다)."""
        pend = b''
        seq = 0
        while True:
            b = f.p.stdout.read1(65536)
            if not b:
                break
            pend += b
            while True:
                i = pend.find(b'\xff\xd9')
                if i < 0:
                    break
                seq += 1
                with self.lock:
                    self.made += 1
                    self.jpg = (seq, pend[:i + 2])
                    self.cond.notify_all()
                pend = pend[i + 2:]

    # --- 상태 맞추기 ---
    def apply(self, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            watching = self.viewers > 0 or now - self.left_at < VIEW_GRACE_S
            if self.want_rec or watching:
                self._cam_on()
            if self.want_rec:
                self._rec_on(now)
            else:
                self._rec_off()
            if self.viewers > 0:
                self._live_on()
            elif not watching:
                self._live_off()
            if not (self.want_rec or watching):
                self._live_off()
                self._cam_off()

    def status(self):
        with self.lock:
            return {'camera': bool(self.proc and self.proc.poll() is None), 'rec': bool(self.rec),
                    'file': self.rec_file.name if self.rec and self.rec_file else None, 'viewers': self.viewers}

    def set_level(self, level):
        """실시간 화질 단계를 바꾼다 — 실시간 ffmpeg 만 다시 띄운다 (녹화는 그대로)."""
        with self.lock:
            if level == self.level:
                return
            log('live level', self.level, '->', level, LIVE_LEVELS[level])
            self.level = level
            if self.live:
                self._live_off()
                self._live_on()

    def watch(self):
        """시청자 한 명 — JPEG 가 올 때마다 낸다. 이미 보는 사람이 있으면 첫 next() 에서 Busy."""
        with self.lock:
            if self.viewers:
                raise Busy()
            self.viewers += 1
        try:
            self.apply()
            seen = 0
            t0, made0, sent, good = time.monotonic(), self.made, 0, 0
            while True:
                with self.lock:
                    self.cond.wait_for(lambda: self.jpg is not None and self.jpg[0] != seen, timeout=10)
                    f = self.jpg
                if f is None or f[0] == seen:
                    return              # 10초 동안 한 장도 없다 — 끊어서 앱이 알게 한다
                seen = f[0]
                yield f[1]              # 망이 밀리면 여기서 쓰기가 늦어지고 그사이 만든 장은 건너뛴다
                sent += 1
                now = time.monotonic()
                if now - t0 >= ADAPT_S:
                    lv, good = adapt(self.level, sent, self.made - made0, good)
                    self.set_level(lv)
                    t0, made0, sent = now, self.made, 0
        finally:
            with self.lock:
                self.viewers -= 1
                if self.viewers == 0:
                    self.left_at = time.monotonic()
                    self.jpg = None

    def shutdown(self):
        with self.lock:
            self._rec_off()
            self._live_off()
            self._cam_off()


def tracker_armed():
    """(live, armed). 트래커가 없거나 링크가 끊겼으면 live=False."""
    try:
        with urllib.request.urlopen(TRACKER + '/api/state?track=0', timeout=2) as r:
            j = json.loads(r.read())
        return bool(j.get('live')), bool((j.get('d') or {}).get('armed'))
    except Exception:
        return False, False


def arm_loop(cam, stop, read=tracker_armed, clock=time.monotonic, sleep=time.sleep):
    """시동이면 녹화. 모르는 동안은 지금 상태를 이어 가되 LOST_STOP_S 넘으면 끝낸다."""
    known_at = clock()
    while not stop.is_set():
        try:
            live, armed = read()
            now = clock()
            if live:
                known_at = now
                cam.want_rec = armed
            elif cam.want_rec and now - known_at > LOST_STOP_S:
                cam.want_rec = False
            cam.apply(now)
        except Exception as e:      # 한 번의 실패(Popen·디스크)로 시동 감시가 멈추면 안 된다
            log('arm_loop error', repr(e))
        sleep(POLL_S)


def prune(d=None, now=None, days=REC_KEEP_DAYS):
    """REC_DIR 의 녹화(이 이름꼴 *.mp4 만) 중 days 일 지난 것을 지운다. 지운 이름 목록."""
    d = Path(d or REC_DIR)
    now = time.time() if now is None else now
    gone = []
    try:
        files = list(d.glob('*.mp4'))
    except OSError:
        return gone
    for f in files:
        try:
            if REC_NAME.match(f.name) and f.is_file() and now - f.stat().st_mtime > days * 86400:
                f.unlink()
                gone.append(f.name)
        except OSError as e:
            log('prune failed', f.name, e)
    if gone:
        log('pruned %d recordings older than %d days' % (len(gone), days))
    return gone


def prune_loop(stop, period=3600.0):
    while True:
        try:
            prune()
        except Exception as e:
            log('prune error', repr(e))
        if stop.wait(period):
            return


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_HEAD(self):
        """머리만 — 카메라를 켜거나 시청자를 차지하지 않는다."""
        if self.path in ('/status', '/live'):
            self.send_response(200)
            self.send_header('Content-Type', 'application/json' if self.path == '/status'
                             else 'multipart/x-mixed-replace; boundary=f')
        else:
            self.send_response(404)
        self.end_headers()

    def _busy(self):
        b = b'{"error":"busy"}'
        self.send_response(409)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == '/status':
            b = json.dumps(cam.status()).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if self.path == '/live':
            g = cam.watch()
            try:
                try:
                    first = next(g)
                except Busy:
                    return self._busy()
                except StopIteration:   # 카메라가 10초 동안 한 장도 못 냈다
                    self.send_response(503)
                    self.end_headers()
                    return
                # 멈춘·반쯤 끊긴 연결이 쓰기에서 영영 막혀 카메라를 쥐지 않게
                self.connection.settimeout(LIVE_WRITE_TIMEOUT)
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, LIVE_SNDBUF)
                self.send_response(200)
                self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=f')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                jpg = first
                while True:
                    self.wfile.write(b'--f\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n' % len(jpg)
                                     + jpg + b'\r\n')
                    self.wfile.flush()
                    jpg = next(g, None)
                    if jpg is None:
                        break
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                pass
            finally:
                g.close()
            self.close_connection = True
            return
        self.send_response(404)
        self.end_headers()


cam = Cam()


def main():
    stop = threading.Event()
    threading.Thread(target=arm_loop, args=(cam, stop), daemon=True).start()
    threading.Thread(target=prune_loop, args=(stop,), daemon=True).start()
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    srv.daemon_threads = True

    def bye(*_):
        stop.set()
        cam.shutdown()
        os._exit(0)
    signal.signal(signal.SIGTERM, bye)
    log('shadex-cam 127.0.0.1:%d → %s' % (PORT, REC_DIR))
    srv.serve_forever()


if __name__ == '__main__':
    main()
