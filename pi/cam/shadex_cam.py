#!/usr/bin/env python3
"""SHADEX 캠 — 기체 Pi5 카메라. 시동 중엔 Pi5 에 녹화하고, 앱이 보면 실시간 화면을 낸다.

  시동(ARM)   → 1080p 30fps H.264 녹화 시작, 해제(DISARM) → 끝. 파일은 REC_DIR 에만 남는다.
  앱이 보는 중 → 1280×720 15fps MJPEG 를 GET /live 로 낸다 (multipart, 망이 밀리면 단계적으로 640×360·320×180 까지 낮춘다). 연결이 끊기면 송출도 멈춘다.
  둘 다 아니면 카메라를 끈다. 시동 꺼진 채로 보면 송출만 하고 저장은 안 한다.

카메라는 한 프로세스만 잡을 수 있어 rpicam-vid 하나가 YUV 를 내고, 여기서 녹화(ffmpeg libx264)와
실시간(ffmpeg mjpeg, 2장에 1장)으로 나눠 준다. Pi5 엔 H.264 하드웨어 인코더가 없다 — 1080p 는 ultrafast 로 약 1.3코어
(2026-11-10 실측: superfast 는 1080p 30fps 를 겨우 맞춰 2.3코어 이상, ultrafast crf26 은 최고 58fps).
센서는 1640×1232 모드(화각 전체)에서 키운다 — 1920×1080 모드는 가운데만 잘라 화각이 약 59% 로 준다.

시동 상태는 Pi5 트래커(127.0.0.1:4400)에서 읽는다. FC 로는 아무것도 안 보낸다. 링크가 끊겨 모르는
동안은 녹화를 이어 간다 (추락 때 남기려고) — 다만 LOST_STOP_S 넘게 모르면 끝낸다.

127.0.0.1 에만 연다. 앱은 Pi5 백엔드(/api/cam/live)를 거친다.
  GET /status  {camera, rec, file, viewers}
  GET /live    multipart/x-mixed-replace JPEG — 한 명만 (먼저 온 쪽). 보는 중이면 409 {"error":"busy"}
  GET /recs    끝난 녹화 [{name, t0, t1, size}] — t0/t1 은 첫·마지막 프레임 UTC epoch 초 (앱 로그 재생이 맞춘다)
  GET /rec/<이름>  녹화 파일 (Range 지원). 녹화 중·정리 중인 파일은 404

녹화가 끝나면 옆에 <이름>.json {t0, t1} 을 쓰고, 뒤에서 이어 붙이기 쉬운 mp4 로 다시 싼다
(-c copy +faststart — 재생 PC 의 <video> 가 바로 찾아 가게). 실패하면 조각 mp4 원본을 그대로 둔다.
.json 이 없는 옛 녹화는 파일명(KST)을 t0, 수정 시각을 t1 로 본다 (초 단위로 거칠다).

녹화 파일은 REC_KEEP_DAYS 지나면 지운다 (켤 때와 한 시간마다). .json 도 같이.
"""

import json
import os
import queue
import datetime as dt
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
W, H, FPS = 1920, 1080, 30
LIVE_W, LIVE_H, LIVE_EVERY, LIVE_Q = 1280, 720, 2, 14    # 15 fps, mjpeg -q:v (작을수록 좋고 크다)
FRAME = W * H * 3 // 2
VIEW_GRACE_S = 5.0          # 마지막 시청자가 나가고 이만큼 뒤 카메라를 끈다 (재접속에 끄고 켜지 않게)
LOST_STOP_S = 600.0         # 시동 상태를 모른 채 이만큼 지나면 녹화를 끝낸다
POLL_S = 0.5
REC_RETRY_S = 10.0          # 녹화 ffmpeg 가 죽으면 이만큼 뒤에 다시 (디스크가 찼을 때 0.5초마다 띄우지 않게)
REC_KEEP_DAYS = 30
REC_NAME = re.compile(r'^\d{8}_\d{6}(_\d+)?\.mp4$')
KST = dt.timezone(dt.timedelta(hours=9))     # 파일명은 Pi 의 지역 시각(KST)
REMUX_ARGV = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y']
FILE_CHUNK = 256 * 1024
FILE_WRITE_TIMEOUT = 30.0   # /rec 받는 쪽이 이만큼 안 받아 가면 끊는다
LIVE_WRITE_TIMEOUT = 5.0    # 시청자에게 한 장 쓰는 데 이보다 오래 걸리면(멈춘·반쯤 끊긴 연결) 끊는다

CAM_ARGV = ['rpicam-vid', '-n', '-t', '0', '--codec', 'yuv420', '--width', str(W), '--height', str(H),
            '--framerate', str(FPS), '--mode', '1640:1232:10', '--rotation', '180', '-o', '-']   # 거꾸로 달렸다
RAW_IN = ['-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', f'{W}x{H}']
REC_ARGV = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-use_wallclock_as_timestamps', '1', *RAW_IN, '-i', '-',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '26', '-g', str(FPS * 2), '-threads', '3',
            '-fps_mode', 'passthrough',
            # 조각 mp4 — 전원이 끊겨도 쓴 데까지 재생된다
            '-movflags', '+frag_keyframe+empty_moov+default_base_moof', '-f', 'mp4']
# 실시간 화질 단계 (2026-11-08) — 망이 밀리면 내리고 여유가 생기면 올린다. (폭, 높이, mjpeg -q:v, 몇 장에 한 장)
LIVE_LEVELS = [(LIVE_W, LIVE_H, LIVE_Q, LIVE_EVERY),   # 15 fps
               (640, 360, 9, 3),                       # 10 fps
               (640, 360, 14, 4),                      # 7.5 fps
               (480, 270, 16, 6),                      # 5 fps
               (320, 180, 20, 10)]                     # 3 fps
ADAPT_S = 3.0           # 이 간격마다 보낸 장수 / 만든 장수를 본다
ADAPT_DOWN = 0.7        # 이보다 적게 보냈으면 한 단계 내린다
ADAPT_UP = 0.98         # 이 이상을 ADAPT_UP_N 번 연속이면 한 단계 올린다
ADAPT_UP_N = 10         # 30초 연속 좋아야 한 단계 올린다 (2026-11-18, 3 → 10 — 9초마다 720p 로 되올라 LTE 를 다시 막았다)
# 🔴 텔레메트리 우선 (2026-11-18) — 캠과 텔레메트리는 같은 LTE·Tailscale 중계(TCP) 한 줄에 줄을 선다. 11/17 비행에서
#    캠 720p(380~455 KB/s) 구간마다 rim3 왕복이 1.8~5.7초로 튀었다. 장수 비율만으로는 못 느낀다(TCP 가 줄 세워 다 보낸다).
#    그래서 net-log 가 1초마다 재는 rim3 왕복(ms)을 같이 본다.
RTT_DOWN_MS = 400       # 이보다 느리면 바로 한 단계 내린다
RTT_PAUSE_MS = 1000     # 이보다 느리거나 손실이면 송출을 쉰다(가장 낮은 단계, PAUSE_KEEPALIVE_S 마다 한 장만)
RTT_UP_MS = 250         # 이보다 빨라야 올릴 수 있다
RTT_FRESH_S = 3.0       # net-log 마지막 줄이 이보다 오래됐으면 지연을 모른다고 본다
ARMED_TOP = 1           # 시동 중 가장 높은 단계 — 720p 금지, 640×360 10fps 까지
PAUSE_KEEPALIVE_S = 5.0 # 쉬는 동안에도 이 간격으로 한 장 — 앱이 연결 끊김으로 보지 않게 (시청 종료 10초보다 짧게)
NET_LOG_DIR = os.path.expanduser(os.environ.get('NET_LOG_DIR', '~/shade-net'))
LOST = 'lost'
LIVE_SNDBUF = 64 * 1024  # 보내기 버퍼를 작게 — 망이 밀리면 바로 느끼게 (커지면 지연만 쌓인다)


def live_argv(level):
    w, h, q, every = LIVE_LEVELS[level]
    return ['ffmpeg', '-hide_banner', '-loglevel', 'error', *RAW_IN, '-framerate', str(FPS // every), '-i', '-',
            '-vf', f'scale={w}:{h}', '-c:v', 'mjpeg', '-q:v', str(q), '-f', 'image2pipe', '-']


LIVE_ARGV = live_argv(0)


def link_rtt(now=None, d=NET_LOG_DIR):
    """net-log 의 마지막 rim3 왕복(ms). 손실이면 LOST, 기록이 없거나 낡았으면 None (모른다)."""
    try:
        f = os.path.join(d, dt.datetime.now(KST).strftime('%Y-%m-%d') + '.csv')
        if (now or time.time()) - os.stat(f).st_mtime > RTT_FRESH_S:
            return None
        with open(f, 'rb') as fh:
            fh.seek(max(0, os.fstat(fh.fileno()).st_size - 512))
            row = fh.read().decode(errors='replace').strip().splitlines()[-1].split(',')
        v = row[8]                         # time,armed,rsrp,rssi,bars,net,cell,ppp,rim3_ms,…
        return LOST if v == 'x' else (float(v) if v else None)
    except (OSError, IndexError, ValueError):
        return None


def decide(level, sent, made, good, rtt=None, armed=False):
    """(새 단계, 연속 좋음, 쉬나). 지연(rtt)이 장수 비율보다 앞선다 — 텔레메트리를 지키는 게 먼저다."""
    last = len(LIVE_LEVELS) - 1
    top = ARMED_TOP if armed else 0
    if rtt == LOST or (rtt is not None and rtt > RTT_PAUSE_MS):
        return last, 0, True
    if rtt is not None and rtt > RTT_DOWN_MS:
        return max(min(level + 1, last), top), 0, False
    lv, g = adapt(level, sent, made, good)
    if lv < level and not (rtt is not None and rtt < RTT_UP_MS):
        lv, g = level, 0                   # 지연이 확실히 낮을 때만 올린다 (모르면 안 올린다)
    return max(lv, top), g, False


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
        self.t0 = self.t1 = None    # 처음·마지막으로 넘긴 프레임의 시각 (epoch 초) — 녹화 .json
        threading.Thread(target=self._pump, daemon=True).start()

    def put(self, buf, at=None):
        try:
            self.q.put_nowait(buf)
        except queue.Full:
            self.dropped += 1
            return
        at = time.time() if at is None else at
        if self.t0 is None:
            self.t0 = at
        self.t1 = at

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
        self.finishing = set()      # 끝났지만 .json·다시 싸기가 아직인 녹화 이름 — /recs·/rec 에서 뺀다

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
            at = time.time()        # 프레임이 다 온 시각 — 녹화 t0/t1 의 기준
            frame = bytes(buf)
            with self.lock:
                if self.proc is not p:
                    return
                rec, live = self.rec, self.live
            if rec:
                rec.put(frame, at)
            if live and n % LIVE_LEVELS[self.level][3] == 0:
                live.put(frame)
            n += 1

    # --- 녹화 ---
    def _rec_on(self, now):
        if self.rec and self.rec.alive():
            return
        if self.rec:                # 녹화 ffmpeg 가 죽었다 (디스크 가득 등)
            self._finish(self.rec, self.rec_file)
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
            self._finish(r, self.rec_file)
            log('rec stop', self.rec_file.name, 'dropped', r.dropped)

    def _finish(self, feed, f):
        """녹화 Feed 를 닫고, 뒤에서 ffmpeg 가 끝나길 기다려 .json 을 쓰고 다시 싼다. 잠금을 쥔 채 불린다."""
        feed.close()
        self.finishing.add(f.name)
        threading.Thread(target=self._seal, args=(feed, f), daemon=True).start()

    def _seal(self, feed, f):
        try:
            try:
                feed.p.wait(15)     # _reap 이 10초 뒤 죽인다
            except subprocess.TimeoutExpired:
                pass
            if feed.t0 is not None:
                write_sidecar(f, feed.t0, feed.t1)
            remux(f)
        except Exception as e:
            log('seal error', f.name, repr(e))
        finally:
            with self.lock:
                self.finishing.discard(f.name)

    def busy_names(self):
        """지금 쓰는 중이라 내주면 안 되는 녹화 이름."""
        with self.lock:
            out = set(self.finishing)
            if self.rec and self.rec_file:
                out.add(self.rec_file.name)
            return out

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
            paused, last_sent = False, 0.0
            if self.want_rec:              # 시동 중에 보기 시작 — 처음부터 상한 아래로
                self.set_level(max(self.level, ARMED_TOP))
            while True:
                with self.lock:
                    self.cond.wait_for(lambda: self.jpg is not None and self.jpg[0] != seen, timeout=10)
                    f = self.jpg
                if f is None or f[0] == seen:
                    return              # 10초 동안 한 장도 없다 — 끊어서 앱이 알게 한다
                seen = f[0]
                now = time.monotonic()
                if not paused or now - last_sent >= PAUSE_KEEPALIVE_S:
                    yield f[1]          # 망이 밀리면 여기서 쓰기가 늦어지고 그사이 만든 장은 건너뛴다
                    sent += 1
                    last_sent = time.monotonic()
                now = time.monotonic()
                if now - t0 >= ADAPT_S:
                    rtt = link_rtt()
                    lv, good, pause = decide(self.level, sent, self.made - made0, good, rtt, self.want_rec)
                    if pause != paused:
                        log('live', 'pause' if pause else 'resume', 'rtt', rtt)
                        paused = pause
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
            r, f = self.rec, self.rec_file
            self._rec_off()
            if r and r.t0 is not None:      # 곧 os._exit — 뒤 스레드를 못 기다린다. .json 만 쓰고 원본(조각 mp4)은 그대로
                try:
                    write_sidecar(f, r.t0, r.t1)
                except OSError as e:
                    log('sidecar failed', f.name, e)
            self._live_off()
            self._cam_off()


def sidecar(f):
    return Path(f).with_suffix('.json')


def write_sidecar(f, t0, t1):
    """<이름>.json {t0, t1} — 첫·마지막 프레임의 UTC epoch 초. 원자적으로 쓴다."""
    j, tmp = sidecar(f), Path(f).with_suffix('.json.tmp')
    tmp.write_text(json.dumps({'t0': round(t0, 3), 't1': round(t1, 3)}))
    os.replace(tmp, j)


def remux(f, argv=None):
    """조각 mp4 → 찾아 가기 쉬운 mp4 (-c copy +faststart). 다 쓰면 원자적으로 바꾼다. 실패하면 원본 그대로. 성공 여부."""
    f = Path(f)
    if not f.is_file():
        return False
    tmp = f.with_name('.' + f.name + '.tmp')
    argv = argv or REMUX_ARGV
    try:
        r = subprocess.run(argv + ['-i', str(f), '-c', 'copy', '-movflags', '+faststart', '-f', 'mp4', str(tmp)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=600)
        if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise RuntimeError((r.stderr or b'').decode(errors='replace').strip()[-200:] or 'exit %d' % r.returncode)
        st = f.stat()
        os.replace(tmp, f)
        os.utime(f, (st.st_atime, st.st_mtime))     # 보관 기한(prune)·옛 t1 추정은 녹화 시각 기준 그대로
        return True
    except Exception as e:
        log('remux failed', f.name, e)
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


def name_t0(name):
    """파일명(KST)의 epoch 초. 이름꼴이 아니면 None."""
    try:
        return dt.datetime.strptime(name[:15], '%Y%m%d_%H%M%S').replace(tzinfo=KST).timestamp()
    except ValueError:
        return None


def list_recs(d=None, skip=()):
    """끝난 녹화 [{name, t0, t1, size}] — t0 순. skip 은 녹화·정리 중인 이름."""
    d = Path(d or REC_DIR)
    out = []
    try:
        files = sorted(d.glob('*.mp4'))
    except OSError:
        return out
    for f in files:
        if not REC_NAME.match(f.name) or f.name in skip:
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        t0 = t1 = None
        try:
            j = json.loads(sidecar(f).read_text())
            t0, t1 = float(j['t0']), float(j['t1'])
        except (OSError, ValueError, KeyError, TypeError):
            t0, t1 = name_t0(f.name), st.st_mtime      # 옛 녹화 — 초 단위로 거칠다
        if t0 is None:
            continue
        out.append({'name': f.name, 't0': t0, 't1': max(t0, t1), 'size': st.st_size})
    out.sort(key=lambda x: x['t0'])
    return out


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
                try:
                    sidecar(f).unlink()
                except FileNotFoundError:
                    pass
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

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _rec(self, name):
        """녹화 파일 하나 — 이름은 이름꼴만, 녹화·정리 중이면 404. Range 를 받는다 (<video> 가 찾아 간다)."""
        if not REC_NAME.match(name) or name in cam.busy_names():
            return self._json(404, {'error': 'not found'})
        f = REC_DIR / name
        try:
            fh = open(f, 'rb')
        except OSError:
            return self._json(404, {'error': 'not found'})
        with fh:
            size = os.fstat(fh.fileno()).st_size
            try:
                rg = parse_range(self.headers.get('Range'), size)
            except ValueError:
                self.send_response(416)
                self.send_header('Content-Range', 'bytes */%d' % size)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            a, b = rg or (0, size - 1)
            n = max(0, b - a + 1)
            self.send_response(206 if rg else 200)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(n))
            if rg:
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
            self.end_headers()
            self.connection.settimeout(FILE_WRITE_TIMEOUT)
            fh.seek(a)
            try:
                while n > 0:
                    chunk = fh.read(min(FILE_CHUNK, n))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    n -= len(chunk)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                self.close_connection = True

    def do_GET(self):
        path = self.path.split('?', 1)[0]
        if path == '/recs':
            return self._json(200, list_recs(skip=cam.busy_names()))
        if path.startswith('/rec/'):
            return self._rec(path[len('/rec/'):])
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
