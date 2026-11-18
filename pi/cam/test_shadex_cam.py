import json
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
    low = len(C.LIVE_LEVELS) - 1
    assert C.adapt(low, 1, 10, 0) == (low, 0)                    # 가장 낮은 단계 아래로는 안 간다
    lv, g = 1, 0
    for _ in range(C.ADAPT_UP_N - 1):
        lv, g = C.adapt(lv, 10, 10, g)
        assert lv == 1                                        # 한두 번 좋아서는 안 올린다
    assert C.adapt(lv, 10, 10, g) == (0, 0)                  # 연속으로 좋으면 한 단계 올린다
    assert C.adapt(1, 8, 10, 2) == (1, 0)                    # 애매하면 그대로, 연속은 처음부터
    assert C.adapt(1, 0, 0, 1) == (1, 1)                     # 만든 게 없으면 판단 안 함


# ---------- 녹화 목록·파일 (로그 재생 중 캠, 2026-11-08) ----------

def test_feed_records_first_and_last_frame_time():
    f = C.Feed(['cat'], os.devnull)
    try:
        assert f.t0 is None
        f.put(b'a', 100.0)
        f.put(b'b', 101.5)
        assert (f.t0, f.t1) == (100.0, 101.5)
    finally:
        f.close()


def test_rec_off_writes_sidecar_and_remuxes(tmp_path, monkeypatch):
    monkeypatch.setattr(C, 'CAM_ARGV', ['sleep', '30'])
    monkeypatch.setattr(C, 'REC_ARGV', ['sh', '-c', 'cat > "$0"'])     # 받은 바이트를 그대로 파일로
    monkeypatch.setattr(C, 'REC_DIR', tmp_path)
    # 다시 싸기 — 가짜 ffmpeg: -i 원본 을 끝 인자(tmp)로 복사하고 표시를 붙인다
    monkeypatch.setattr(C, 'REMUX_ARGV', ['sh', '-c', 'for a; do o=$a; done; cp "$2" "$o" && echo X >> "$o"', 'ff'])
    cam = C.Cam()
    cam.want_rec = True
    try:
        cam.apply(100.0)
        f = cam.rec_file
        cam.rec.put(b'frame1', 1000.0)
        cam.rec.put(b'frame2', 1002.0)
        assert f.name in cam.busy_names()
        cam.want_rec = False
        cam.apply(101.0)
        assert f.name in cam.busy_names()                         # 정리 중에는 목록·파일에서 뺀다
        assert wait_for(lambda: f.name not in cam.busy_names(), 10)
        assert json.loads(C.sidecar(f).read_text()) == {'t0': 1000.0, 't1': 1002.0}
        assert f.read_bytes().endswith(b'X\n')                    # 다시 싼 것으로 바뀌었다
        assert not list(tmp_path.glob('.*.tmp'))
        assert C.list_recs(tmp_path) == [{'name': f.name, 't0': 1000.0, 't1': 1002.0, 'size': f.stat().st_size}]
    finally:
        cam.shutdown()


def test_remux_failure_keeps_original(tmp_path):
    f = tmp_path / '20261108_120000.mp4'
    f.write_bytes(b'frag')
    assert C.remux(f, ['sh', '-c', 'echo bad >&2; exit 1', 'ff']) is False
    assert f.read_bytes() == b'frag' and [p.name for p in tmp_path.iterdir()] == [f.name]


def test_list_recs_sidecar_and_name_fallback(tmp_path):
    a, b = tmp_path / '20261108_120000.mp4', tmp_path / '20261108_130000_1.mp4'
    a.write_bytes(b'aa')
    b.write_bytes(b'bbb')
    ta = C.name_t0(a.name)
    C.write_sidecar(a, ta + 0.25, ta + 60.5)
    tb = C.name_t0(b.name)
    os.utime(b, (tb + 90,) * 2)
    (tmp_path / 'keep.mp4').write_bytes(b'x')                     # 이름꼴 아님
    (tmp_path / '20261108_140000.mp4').write_bytes(b'x')           # 녹화 중
    assert C.list_recs(tmp_path, skip={'20261108_140000.mp4'}) == [
        {'name': a.name, 't0': ta + 0.25, 't1': ta + 60.5, 'size': 2},
        {'name': b.name, 't0': tb, 't1': tb + 90, 'size': 3}]     # .json 없음 — 이름(KST)·수정 시각


def test_name_t0_is_kst():
    import datetime as dt
    assert C.name_t0('20261108_090000.mp4') == dt.datetime(2026, 11, 8, 0, 0, tzinfo=dt.timezone.utc).timestamp()
    assert C.name_t0('nope.mp4') is None


def test_prune_deletes_sidecar(tmp_path):
    now = time.time()
    f = tmp_path / '20261001_120000.mp4'
    f.write_bytes(b'x')
    C.write_sidecar(f, 1.0, 2.0)
    os.utime(f, (now - 31 * 86400,) * 2)
    assert C.prune(tmp_path, now) == [f.name]
    assert list(tmp_path.iterdir()) == []


def test_parse_range():
    assert C.parse_range(None, 100) is None
    assert C.parse_range('bytes=0-0', 100) == (0, 0)
    assert C.parse_range('bytes=10-', 100) == (10, 99)
    assert C.parse_range('bytes=-10', 100) == (90, 99)
    assert C.parse_range('bytes=90-500', 100) == (90, 99)
    for bad in ('bytes=100-', 'bytes=5-1', 'items=0-1', 'bytes=-', 'bytes=-0', 'bytes=0-1,5-6'):
        with pytest.raises(ValueError):
            C.parse_range(bad, 100)


@pytest.fixture
def recsrv(tmp_path, monkeypatch):
    cam = C.Cam()
    monkeypatch.setattr(C, 'cam', cam)
    monkeypatch.setattr(C, 'REC_DIR', tmp_path)
    srv = ThreadingHTTPServer(('127.0.0.1', 0), C.Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield cam, tmp_path, 'http://%s:%d' % srv.server_address
    srv.shutdown()


def _http(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=5) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_http_recs_and_range(recsrv):
    cam, d, base = recsrv
    f = d / '20261108_120000.mp4'
    f.write_bytes(bytes(range(256)) * 4)
    C.write_sidecar(f, 10.0, 20.0)
    code, body, _ = _http(base + '/recs')
    assert code == 200 and json.loads(body) == [{'name': f.name, 't0': 10.0, 't1': 20.0, 'size': 1024}]
    code, body, h = _http(base + '/rec/' + f.name)
    assert code == 200 and body == f.read_bytes() and h['Content-Type'] == 'video/mp4' and h['Accept-Ranges'] == 'bytes'
    code, body, h = _http(base + '/rec/' + f.name, {'Range': 'bytes=256-259'})
    assert code == 206 and body == bytes([0, 1, 2, 3]) and h['Content-Range'] == 'bytes 256-259/1024'
    code, body, h = _http(base + '/rec/' + f.name, {'Range': 'bytes=-2'})
    assert code == 206 and body == bytes([254, 255])
    code, _, h = _http(base + '/rec/' + f.name, {'Range': 'bytes=5000-'})
    assert code == 416 and h['Content-Range'] == 'bytes */1024'


def test_http_rec_name_validated(recsrv):
    cam, d, base = recsrv
    (d.parent / 'secret.mp4').write_bytes(b's')
    (d / 'keep.mp4').write_bytes(b'k')
    for name in ('..%2Fsecret.mp4', '../secret.mp4', 'keep.mp4', '20261108_120000.mp4', '20261108_120000.json',
                 '20261108_120000.mp4%00'):
        assert _http(base + '/rec/' + name)[0] == 404, name


def test_http_rec_hides_busy(recsrv):
    cam, d, base = recsrv
    f = d / '20261108_120000.mp4'
    f.write_bytes(b'x')
    cam.finishing.add(f.name)
    assert json.loads(_http(base + '/recs')[1]) == []
    assert _http(base + '/rec/' + f.name)[0] == 404


def test_decide_telemetry_first():
    """LTE 지연이 장수 비율보다 앞선다 — 11/17 처럼 TCP 가 줄 세워 「다 보냄」으로 보여도 지연이 크면 내린다."""
    last = len(C.LIVE_LEVELS) - 1
    assert C.decide(0, 10, 10, 0, rtt=500) == (1, 0, False)          # 다 보냈어도 느리면 내린다
    assert C.decide(0, 10, 10, 0, rtt=1500) == (last, 0, True)        # 아주 느리면 쉰다
    assert C.decide(2, 10, 10, 0, rtt=C.LOST) == (last, 0, True)      # 손실도
    assert C.decide(0, 10, 10, 0, rtt=100, armed=True)[0] == C.ARMED_TOP   # 시동 중엔 720p 금지
    lv, g = 1, C.ADAPT_UP_N - 1
    assert C.decide(lv, 10, 10, g, rtt=300)[0] == 1                   # 지연이 애매하면 안 올린다
    assert C.decide(lv, 10, 10, g, rtt=None)[0] == 1                  # 모르면 안 올린다
    assert C.decide(lv, 10, 10, g, rtt=150)[:2] == (0, 0)             # 30초 좋고 지연도 낮으면 올린다


def test_link_rtt_reads_net_log(tmp_path):
    import datetime as dt, time as tm
    f = tmp_path / (dt.datetime.now(C.KST).strftime('%Y-%m-%d') + '.csv')
    f.write_text('time,armed,rsrp,rssi,bars,net,cell,ppp,rim3_ms,lab_ms\n12:00:00,1,-66,-66,5,LTE,1,ok,163.0,120\n')
    assert C.link_rtt(d=str(tmp_path)) == 163.0
    f.write_text(f.read_text() + '12:00:01,1,-66,-66,5,LTE,1,ok,x,120\n')
    assert C.link_rtt(d=str(tmp_path)) == C.LOST
    assert C.link_rtt(now=tm.time() + 10, d=str(tmp_path)) is None   # 낡았다 — 모른다
