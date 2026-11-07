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
  GET /live    multipart/x-mixed-replace JPEG
"""

import json
import os
import queue
import signal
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

CAM_ARGV = ['rpicam-vid', '-n', '-t', '0', '--codec', 'yuv420', '--width', str(W), '--height', str(H),
            '--framerate', str(FPS), '--mode', '1640:1232:10', '-o', '-']
RAW_IN = ['-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', f'{W}x{H}']
REC_ARGV = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-use_wallclock_as_timestamps', '1', *RAW_IN, '-i', '-',
            '-c:v', 'libx264', '-preset', 'superfast', '-crf', '23', '-g', str(FPS * 2), '-threads', '2',
            '-fps_mode', 'passthrough',
            # 조각 mp4 — 전원이 끊겨도 쓴 데까지 재생된다
            '-movflags', '+frag_keyframe+empty_moov+default_base_moof', '-f', 'mp4']
LIVE_ARGV = ['ffmpeg', '-hide_banner', '-loglevel', 'error', *RAW_IN, '-framerate', str(FPS // LIVE_EVERY), '-i', '-',
             '-vf', f'scale={LIVE_W}:{LIVE_H}', '-c:v', 'mjpeg', '-q:v', str(LIVE_Q), '-f', 'image2pipe', '-']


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
        self.q.put(None)

    def alive(self):
        return self.p.poll() is None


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
        self.left_at = 0.0          # 마지막 시청자가 나간 시각
        self.want_rec = False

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
            p.wait(5)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        log('camera off')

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
            if live and n % LIVE_EVERY == 0:
                live.put(frame)
            n += 1

    # --- 녹화 ---
    def _rec_on(self):
        if self.rec and self.rec.alive():
            return
        REC_DIR.mkdir(parents=True, exist_ok=True)
        self.rec_file = REC_DIR / time.strftime('%Y%m%d_%H%M%S.mp4')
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
        self.live = Feed(LIVE_ARGV)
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
                self._rec_on()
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

    def watch(self):
        """시청자 한 명 — JPEG 가 올 때마다 낸다."""
        with self.lock:
            self.viewers += 1
        self.apply()
        try:
            seen = 0
            while True:
                with self.lock:
                    self.cond.wait_for(lambda: self.jpg is not None and self.jpg[0] != seen, timeout=10)
                    f = self.jpg
                if f is None or f[0] == seen:
                    return              # 10초 동안 한 장도 없다 — 끊어서 앱이 알게 한다
                seen = f[0]
                yield f[1]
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
        live, armed = read()
        now = clock()
        if live:
            known_at = now
            cam.want_rec = armed
        elif cam.want_rec and now - known_at > LOST_STOP_S:
            cam.want_rec = False
        cam.apply(now)
        sleep(POLL_S)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == '/status':
            b = json.dumps(cam.status()).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if self.path == '/live':
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=f')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            try:
                for jpg in cam.watch():
                    self.wfile.write(b'--f\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n' % len(jpg)
                                     + jpg + b'\r\n')
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
            return
        self.send_response(404)
        self.end_headers()


cam = Cam()


def main():
    stop = threading.Event()
    threading.Thread(target=arm_loop, args=(cam, stop), daemon=True).start()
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
