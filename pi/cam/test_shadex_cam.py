import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import shadex_cam as C  # noqa: E402


class FakeCam:
    want_rec = False

    def apply(self, now):
        pass


def run(reads, step=1.0):
    """reads: (live, armed) 차례 — 한 번에 step 초씩. 각 회차 뒤 want_rec 를 모은다."""
    cam, stop, t, out = FakeCam(), threading.Event(), [0.0], []
    it = iter(reads)

    def read():
        try:
            return next(it)
        except StopIteration:
            stop.set()
            return False, False

    def sleep(_):
        t[0] += step
        out.append(cam.want_rec)
    C.arm_loop(cam, stop, read=read, clock=lambda: t[0], sleep=sleep)
    return out[:len(reads)]


def test_arm_starts_disarm_stops():
    assert run([(True, False), (True, True), (True, True), (True, False)]) == [False, True, True, False]


def test_link_lost_keeps_recording_then_gives_up():
    reads = [(True, True)] + [(False, False)] * 3
    assert run(reads) == [True, True, True, True]
    out = run([(True, True)] + [(False, False)] * 3, step=C.LOST_STOP_S / 2)
    assert out[1] is True and out[-1] is False


def test_unknown_while_disarmed_stays_off():
    assert run([(False, False), (False, True)]) == [False, False]


# ---------- 막힘·누수 (2026-11-08 감사) ----------
import os  # noqa: E402
import socket  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

import pytest  # noqa: E402

DIES = ['sh', '-c', 'exit 1']          # 바로 죽는 인코더 (디스크 가득 등)


def wait_for(cond, s=5.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < s:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_feed_close_never_blocks_after_encoder_died():
    f = C.Feed(DIES)
    assert wait_for(lambda: not f.alive())
    for _ in range(20):
        f.put(b'x' * 100000)            # _read 는 계속 넣는다 — 큐가 찬다
    t = threading.Thread(target=f.close, daemon=True)
    t.start()
    t.join(1)
    assert not t.is_alive()


def test_dead_recorder_no_deadlock_and_backs_off(tmp_path, monkeypatch):
    monkeypatch.setattr(C, 'CAM_ARGV', ['sleep', '30'])
    monkeypatch.setattr(C, 'REC_ARGV', DIES)
    monkeypatch.setattr(C, 'REC_DIR', tmp_path)
    cam = C.Cam()
    cam.want_rec = True
    try:
        cam.apply(100.0)
        first = cam.rec_file
        first.write_bytes(b'')              # 진짜 ffmpeg 는 파일을 만든다
        assert wait_for(lambda: not cam.rec.alive())
        for _ in range(20):
            cam.rec.put(b'x' * 100000)
        t = threading.Thread(target=cam.apply, args=(100.5,), daemon=True)
        t.start()
        t.join(2)
        assert not t.is_alive() and cam.lock.acquire(timeout=1)
        cam.lock.release()
        assert cam.rec is None              # 죽은 녹화는 닫고
        cam.apply(101.0)
        assert cam.rec is None              # 0.5초마다 다시 띄우지 않는다
        cam.apply(100.5 + C.REC_RETRY_S)
        assert cam.rec is not None and cam.rec_file != first
        if cam.rec_file.stem.startswith(first.stem):
            assert cam.rec_file.name == first.stem + '_1.mp4'   # 같은 초 — 덮지 않는다
    finally:
        cam.want_rec = False
        cam.shutdown()


def test_watch_apply_failure_does_not_leak_viewer():
    cam = C.Cam()

    def bad(now=None):
        raise OSError('Popen failed')
    cam.apply = bad
    with pytest.raises(OSError):
        next(cam.watch())
    assert cam.viewers == 0


def test_arm_loop_survives_apply_exception():
    cam = C.Cam()
    n = [0]

    def bad(now=None):
        n[0] += 1
        raise OSError('No space left on device')
    cam.apply = bad
    stop = threading.Event()
    t = threading.Thread(target=C.arm_loop, args=(cam, stop),
                         kwargs=dict(read=lambda: (True, True), sleep=lambda s: time.sleep(0.01)), daemon=True)
    t.start()
    assert wait_for(lambda: n[0] >= 5, 2)
    assert t.is_alive()
    stop.set()
    t.join(1)


def test_prune_keeps_recent_and_foreign(tmp_path):
    now = time.time()
    old, new, other, sfx = (tmp_path / n for n in
                            ('20261001_120000.mp4', '20261107_120000.mp4', 'keep.mp4', '20261001_120000_1.mp4'))
    for f in (old, new, other, sfx):
        f.write_bytes(b'x')
    for f in (old, other, sfx):
        os.utime(f, (now - 31 * 86400,) * 2)
    assert sorted(C.prune(tmp_path, now)) == [old.name, sfx.name]
    assert new.exists() and other.exists() and not old.exists()


# ---------- HTTP ----------

@pytest.fixture
def served(monkeypatch):
    cam = C.Cam()
    cam.apply = lambda now=None: None
    stop = threading.Event()
    size = [30000]

    def frames():
        s = 0
        while not stop.is_set():
            s += 1
            with cam.lock:
                cam.jpg = (s, b'\xff\xd8' + b'a' * size[0] + b'\xff\xd9')
                cam.cond.notify_all()
            time.sleep(0.05)
    threading.Thread(target=frames, daemon=True).start()
    monkeypatch.setattr(C, 'cam', cam)
    srv = ThreadingHTTPServer(('127.0.0.1', 0), C.Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield cam, srv, size
    stop.set()
    srv.shutdown()


def test_second_viewer_busy_first_keeps(served):
    cam, srv, _ = served
    url = 'http://%s:%d/live' % srv.server_address
    a = urllib.request.urlopen(url, timeout=5)
    assert a.read(200).startswith(b'--f')
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(url, timeout=5)
    assert e.value.code == 409 and b'busy' in e.value.read()
    assert len(a.read(100000)) == 100000 and cam.viewers == 1     # 먼저 온 쪽은 계속 받는다
    a.close()
    assert wait_for(lambda: cam.viewers == 0)
    b = urllib.request.urlopen(url, timeout=5)                    # 나간 뒤엔 다음 사람이
    assert b.read(3) == b'--f'
    b.close()


def test_head_does_not_take_viewer(served):
    cam, srv, _ = served
    r = urllib.request.urlopen(urllib.request.Request('http://%s:%d/live' % srv.server_address, method='HEAD'),
                               timeout=5)
    assert r.status == 200 and r.read() == b'' and cam.viewers == 0


def test_stalled_client_released(served, monkeypatch):
    cam, srv, size = served
    monkeypatch.setattr(C, 'LIVE_WRITE_TIMEOUT', 1.0)
    size[0] = 400000                    # 버퍼가 금방 차게
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.connect(srv.server_address)
    s.sendall(b'GET /live HTTP/1.0\r\n\r\n')
    try:
        assert wait_for(lambda: cam.viewers == 1)
        assert wait_for(lambda: cam.viewers == 0, 30)                # 읽지 않는 상대 — 쓰기 시한으로 끊긴다
    finally:
        s.close()


def test_adapt_steps_down_fast_and_up_slowly():
    assert C.adapt(0, 5, 10, 0) == (1, 0)                    # 절반만 보냄 → 내린다
    assert C.adapt(3, 1, 10, 0) == (3, 0)                    # 가장 낮은 단계 아래로는 안 간다
    lv, g = 1, 0
    for _ in range(C.ADAPT_UP_N - 1):
        lv, g = C.adapt(lv, 10, 10, g)
        assert lv == 1                                        # 한두 번 좋아서는 안 올린다
    assert C.adapt(lv, 10, 10, g) == (0, 0)                  # 연속으로 좋으면 한 단계 올린다
    assert C.adapt(1, 8, 10, 2) == (1, 0)                    # 애매하면 그대로, 연속은 처음부터
    assert C.adapt(1, 0, 0, 1) == (1, 1)                     # 만든 게 없으면 판단 안 함
