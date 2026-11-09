#!/usr/bin/env python3
"""서버쪽 자체검사. 브라우저 검사(_selftest.html)의 짝이다.

    .venv/bin/python web/live/_selftest.py

FC 도 백팩도 필요 없다 — 전부 합성이다. **FAIL 0 이어야 배포한다.**

여기 있는 것은 전부 실기에서 한 번씩 물렸던 것들이다:
  - 경로 중재 (둘 다 살아 있으면 USB, 죽으면 폴백, 돌아오면 복귀)
  - 백팩 AP 를 껐다 켰다 해도 소켓이 따라오는가 (**fd 누수**)
  - 기록 보존 규칙 (경로마다 파일 · USB 야외 + 1MB · LTE/ELRS 는 ARM 이면 무조건)
  - 오래된 기록 청소
"""

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mav_live as M                                        # noqa: E402

PASS = FAIL = 0


def check(name, got, want):
    global PASS, FAIL
    ok = got == want
    if ok:
        PASS += 1
    else:
        FAIL += 1
    print('%s %-46s %s' % ('OK  ' if ok else 'FAIL', name,
                           '' if ok else '(%r != %r)' % (got, want)))


# ── 1. 경로 중재 ──────────────────────────────────────────────────────
def t_arbitration():
    st = M.State()
    check('프레임 전에는 경로가 없다', st.active_link(), None)
    st.touch(('127.0.0.1', 14550), 1, 'USB')
    check('USB 만 → USB', st.active_link(), 'USB')
    st.touch(('10.0.0.1', 14555), 1, 'ELRS')
    # 🔴 2026-10-16 사용자 결정 — 둘 다 살아 있으면 USB.
    check('둘 다 → USB 우선', st.active_link(), 'USB')
    st.link_seen['USB'] = time.monotonic() - 5.0
    check('USB 조용 → ELRS 로 폴백', st.active_link(), 'ELRS')
    st.touch(('127.0.0.1', 14550), 1, 'USB')
    check('USB 복귀 → 다시 USB', st.active_link(), 'USB')
    st.link_seen['ELRS'] = time.monotonic() - 50.0
    st.link_seen['USB'] = time.monotonic() - 9.0
    check('둘 다 조용 → 마지막에 말한 쪽', st.active_link(), 'USB')


# ── 1-2. 배터리 % 출처 ────────────────────────────────────────────────
# SYS_STATUS 와 BATTERY_STATUS 가 같은 칸을 두고 다툰다. 조종기(ELRS)는
# BATTERY_STATUS 만 읽으므로 웹도 그쪽으로 굳어야 두 화면이 같은 숫자를 보인다.
class _M:
    def __init__(self, t, **kw):
        self._t = t
        self.__dict__.update(kw)

    def get_type(self):
        return self._t

    def get_srcSystem(self):
        return 1

    def get_srcComponent(self):
        return 1


def _sys_status(pct):
    return _M('SYS_STATUS', voltage_battery=24000, current_battery=1200,
              battery_remaining=pct, load=250)


def _batt_status(pct):
    return _M('BATTERY_STATUS', current_battery=1200,
              voltages=[24000] + [65535] * 9, voltages_ext=[],
              battery_remaining=pct, current_consumed=5000, id=124,
              temperature=32767)


def _pct_after(seq):
    st = M.State()
    for m in seq:
        M.handle(m, st)
    return st.d.get('batt_pct')


def _gps_raw(lat, lon, fix=3, sats=8):
    return _M('GPS_RAW_INT', lat=int(lat * 1e7), lon=int(lon * 1e7),
              fix_type=fix, satellites_visible=sats, eph=314)


def _global_pos(lat, lon):
    return _M('GLOBAL_POSITION_INT', lat=int(lat * 1e7), lon=int(lon * 1e7),
              alt=50000, relative_alt=10000, vx=0, vy=0, vz=0, hdg=9000)


def t_gps_coords():
    """🔴 좌표는 GPS_RAW_INT 만 와도 채워져야 한다 (2026-09-10).

    lat/lon 을 GLOBAL_POSITION_INT 에서만 채우고 있었는데, 이 기체는 그
    스트림이 안 온다 — 실측 GPS_RAW 201회 / GLOBAL 0회. fix 3·위성 8·
    eph 3.14m 로 GPS 는 멀쩡한데 지도만 "GPS 대기 중" 이었다. 계기는 fix 를,
    지도는 lat 을 보고 있어 같은 화면이 서로 다른 말을 했다.
    """
    st = M.State()
    M.handle(_gps_raw(35.1795, 128.5553), st)
    check('GPS_RAW 만 와도 lat 이 채워진다', round(st.d.get('lat') or 0, 4), 35.1795)
    check('GPS_RAW 만 와도 항적이 쌓인다', st.track_total >= 1, True)

    # GLOBAL 이 오는 기체에서는 그쪽이 이긴다 — EKF 를 거친 값이라 더 매끄럽다.
    st2 = M.State()
    M.handle(_gps_raw(35.0, 128.0), st2)
    M.handle(_global_pos(36.0, 129.0), st2)
    check('GLOBAL 이 GPS_RAW 를 덮는다', round(st2.d.get('lat') or 0, 3), 36.0)
    M.handle(_gps_raw(35.0, 128.0), st2)
    check('GLOBAL 뒤의 GPS_RAW 는 못 덮는다', round(st2.d.get('lat') or 0, 3), 36.0)

    # fix 가 없으면 좌표를 쓰지 않는다 — 0,0 이 대서양 한가운데로 찍힌다.
    st3 = M.State()
    M.handle(_gps_raw(0, 0, fix=0, sats=0), st3)
    check('fix 없으면 좌표를 안 쓴다', st3.d.get('lat'), None)

    # 🔴 항적의 점마다 **시각**이 붙어야 한다 (2026-09-10). 프론트가 시간
    #    창(1분/3분/10분)으로 자르는 기준이다. 예전에는 프론트가 "받은
    #    시각" 을 붙였는데, 새로고침하면 서버가 5533점을 한 묶음으로 줘서
    #    전부 같은 시각이 됐고 시간 창이 하나도 못 잘랐다.
    st4 = M.State()
    M.handle(_gps_raw(35.1795, 128.5553), st4)
    M.handle(_gps_raw(35.1800, 128.5560), st4)
    check('항적 점에 시각이 붙는다', len(st4.track[0]) >= 4, True)
    if len(st4.track) >= 2 and len(st4.track[0]) >= 4:
        import time as _t
        check('시각이 현재 시각과 맞는다', abs(st4.track[-1][3] - _t.time()) < 5, True)


def _sys_invalid():
    """배터리를 뽑았을 때 FC 가 보내는 SYS_STATUS — 무효를 **명시**한다."""
    return _M('SYS_STATUS', voltage_battery=65535, current_battery=-1,
              battery_remaining=-1, load=250)


def t_battery_removed():
    """🔴 배터리를 뽑으면 값이 **지워져야** 한다 (2026-09-12).

    voltage 65535 · remaining -1 은 "못 받았다" 가 아니라 "배터리가 없다" 다.
    예전에는 batt_pct_src 가 battery_status 로 굳으면 SYS_STATUS 분기를
    통째로 건너뛰어, 배터리를 뽑아도 화면에 5% · 15184mAh 가 그대로 남았다.
    링크 끊김은 고려했는데 배터리 분리는 고려하지 않았던 것이다.
    """
    st = M.State()
    M.handle(_batt_status(62), st)          # 먼저 정상값이 들어온다
    check('배터리 있을 때 pct 가 찬다', st.d.get('batt_pct'), 62)
    M.handle(_sys_invalid(), st)            # 배터리를 뽑았다
    for k in ('batt_pct', 'mah', 'volt', 'cur', 'batt_temp'):
        check('배터리 뽑으면 %s 가 지워진다' % k, st.d.get(k), None)
    check('소스 표시도 지워진다', st.d.get('batt_pct_src'), None)
    # 🔴 링크만 끊긴 것과 구별해야 한다 — 그때는 마지막 값이 남아야 한다.
    st2 = M.State()
    M.handle(_batt_status(62), st2)
    M.handle(_sys_status(80), st2)          # 유효한 SYS 가 와도 battery 가 이긴다
    check('유효한 SYS 는 battery 를 못 덮는다', st2.d.get('batt_pct'), 62)


def t_battery_pct():
    check('SYS 먼저 와도 BATTERY 가 이긴다',
          _pct_after([_sys_status(80), _batt_status(62)]), 62)
    check('BATTERY 뒤의 SYS 는 못 덮는다',
          _pct_after([_batt_status(62), _sys_status(80)]), 62)
    check('번갈아 와도 BATTERY 값만 보인다',
          _pct_after([_sys_status(80), _batt_status(62),
                      _sys_status(79), _batt_status(61),
                      _sys_status(78)]), 61)
    check('BATTERY 가 없으면 SYS 값이라도 보인다',
          _pct_after([_sys_status(80), _sys_status(77)]), 77)
    check('BATTERY 가 -1 이면 마지막 정상값을 지킨다',
          _pct_after([_batt_status(62), _batt_status(-1)]), 62)


# ── 2. --listen 파싱 ──────────────────────────────────────────────────
def t_parse():
    check("'14551'", M.parse_listen('14551', 14550), ('0.0.0.0', 14551))
    check("':14551'", M.parse_listen(':14551', 14550), ('0.0.0.0', 14551))
    check("'10.0.0.100:14550'", M.parse_listen('10.0.0.100:14550', 14550),
          ('10.0.0.100', 14550))
    check("'10.0.0.100' (포트 생략)", M.parse_listen('10.0.0.100', 14550),
          ('10.0.0.100', 14550))
    for bad in ('', 'x:y', '10.0.0.1:99999'):
        try:
            M.parse_listen(bad, 14550)
            check('잘못된 값 %r 은 거부' % bad, 'no error', 'ValueError')
        except ValueError:
            check('잘못된 값 %r 은 거부' % bad, 'ValueError', 'ValueError')


# ── 3. 백팩 AP 토글 — fd 누수 ─────────────────────────────────────────
def t_toggle(cycles=25):
    """🔴 AP 를 껐다 켰다 반복해도 매번 붙어야 한다.

    소켓을 닫을 때 수신 스레드를 join 하지 않으면, 그 스레드가 소켓을 붙들어
    포트가 안 풀린다 — **두 번째부터 영영 실패한다.** 처음 한 번은 되므로
    눈으로는 멀쩡해 보인다. 실제로 199/200 실패로 잡았다 (2026-09-06).
    """
    up = {'v': False}
    real_addr, real_port = M._local_backpack_addr, M._backpack_send_port
    M._local_backpack_addr = lambda: '127.0.0.1' if up['v'] else None
    M._backpack_send_port = lambda host, default=14550: 15699
    try:
        st = M.State()
        st.rec = M.Recorder(tempfile.gettempdir(), enabled=False)
        st.player = M.Player(st)
        lst = M.Listeners(st, [('127.0.0.1', 15698)])
        if not lst.start():
            check('토글 시험 준비 (포트 15698)', 'bind 실패', 'ok')
            return
        bad = 0
        for _ in range(cycles):
            up['v'] = True
            lst._tick()
            if lst.bp_key is None or lst.bp_key not in lst.socks:
                bad += 1
            up['v'] = False
            lst._tick()
            if lst.bp_key is not None:
                bad += 1
        check('AP %d회 토글 — 매번 붙고 떨어진다' % cycles, bad, 0)
        check('fd 누수 없음 (고정 소켓 1개만 남는다)', len(lst.socks), 1)
        for key in list(lst.socks):
            lst._close(key)
    finally:
        M._local_backpack_addr, M._backpack_send_port = real_addr, real_port


# ── 4. 기록 보존 규칙 ─────────────────────────────────────────────────
def _record(gps_seq, target_bytes, link='USB'):
    """합성 비행 하나를 적고, 남은 파일 개수를 돌려준다."""
    d = tempfile.mkdtemp()
    try:
        r = M.Recorder(d, enabled=True)
        r.on_arm(True)
        frame = b'\xfd' + b'x' * 200
        for i in range(max(1, target_bytes // (len(frame) + 8))):
            r.write(frame, link, gps_seq[min(i, len(gps_seq) - 1)])
        r.on_arm(False)
        r._closing_at = time.monotonic() - 1
        r.tick()
        return len([f for f in os.listdir(d) if f.endswith('.tlog')])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_recording():
    OUT, IN = {'fix': 3, 'sats': 9}, {'fix': 1, 'sats': 2}
    # 🔴 2026-11-08: USB 는 블랙박스에 안 적는다 (지상 작업)
    check('USB 야외 + 2MB → 안 적는다', _record([OUT], 2_000_000), 0)
    check('야외 + 0.2MB → 지운다 (너무 작다)', _record([OUT], 200_000), 0)
    check('실내 + 2MB → 지운다 (GPS 없음)', _record([IN], 2_000_000), 0)
    check('실내 + 0.2MB → 지운다', _record([IN], 200_000), 0)

    # 🔴 ELRS 백팩은 문턱이 다르다 (2026-09-09). 1MB 를 두 경로에 똑같이
    #    걸었더니 그 값이 링크 대역폭을 재고 있었고, 야외 실비행 9편이
    #    전부 버려졌다 — 388초를 날고도 0.5MB 였다.
    #    실측 최소가 92초 0.1MB 이므로 그 아래(0.2MB)도 남아야 한다.
    check('ELRS 야외 + 0.2MB → 남긴다', _record([OUT], 200_000, 'ELRS'), 1)
    check('ELRS 야외 + 0.1MB → 남긴다', _record([OUT], 100_000, 'ELRS'), 1)
    # 🔴 2026-11-08: LTE·ELRS 는 ARM 중에 적었으면 크기와 상관없이 남긴다 (비행은 전부, 지우는 것은 사용자).
    check('ELRS ARM + 0.01MB → 남긴다 (블랙박스)', _record([OUT], 10_000, 'ELRS'), 1)
    # USB 는 1MB 문턱을 지킨다 — 낮춘 것은 ELRS 뿐이다.
    check('USB 야외 + 0.2MB → 여전히 지운다', _record([OUT], 200_000, 'USB'), 0)
    # 🔴 블랙박스 (2026-11-07): LTE·ELRS 는 GPS 없이도 남긴다 — GPS 고장 추락. LTE 문턱은 50KB
    check('LTE 실내(GPS 없음) + 0.2MB → 남긴다', _record([IN], 200_000, 'LTE'), 1)
    check('LTE ARM + 0.01MB → 남긴다 (블랙박스)', _record([IN], 10_000, 'LTE'), 1)
    check('USB 실내 0.01MB → 지운다', _record([IN], 10_000, 'USB'), 0)
    check('ELRS GPS 없음 + 0.2MB → 남긴다', _record([IN], 200_000, 'ELRS'), 1)
    # 🔴 fix 가 늦게 잡혀도 남아야 하고, **이륙 순간이 파일에 있어야** 한다.
    check('ELRS 늦게 fix → 남긴다', _record([IN] * 2000 + [OUT], 2_000_000, 'ELRS'), 1)


def _sink_kept(kind, nbytes, armed, outdoor=False):
    """_Sink 하나를 직접 닫아 남았나 본다 — ARM 을 못 본 파일은 Recorder 로는 못 만든다."""
    d = tempfile.mkdtemp()
    try:
        sk = M._Sink(d, kind)
        sk.open(time.time())
        sk.armed, sk.outdoor = armed, outdoor
        sk.write(b'x' * max(1, nbytes - 8))
        return sk.close() is not None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_recording_unarmed_floor():
    check('LTE ARM 못 봄 + 0.01MB → 지운다 (문턱)', _sink_kept('LTE', 10_000, False), False)
    check('ELRS ARM 못 봄 + 0.01MB → 지운다 (문턱)', _sink_kept('ELRS', 10_000, False), False)
    check('LTE ARM 못 봄 + 0.1MB → 남긴다', _sink_kept('LTE', 100_000, False), True)
    check('USB ARM + 야외 + 0.2MB → 지운다 (1MB 문턱)', _sink_kept('USB', 200_000, True, True), False)


def t_recording_split():
    """한 비행에서 USB·LTE·ELRS 를 받으면 파일이 셋, 판정은 파일마다."""
    d = tempfile.mkdtemp()
    try:
        r = M.Recorder(d, enabled=True)
        r.on_arm(True)
        frame = b'\xfd' + b'x' * 200
        IN = {'fix': 1, 'sats': 2}
        for _ in range(500):                       # 약 0.1MB 씩
            for k in ('USB', 'LTE', 'ELRS'):
                r.write(frame, k, IN)
        check('적는 중 경로 — USB 는 안 적는다', r.status()['kinds'], ['ELRS', 'LTE'])
        check('LTE·ELRS 가 있으면 실내대기 아님', r.status()['waiting'], False)
        r.on_arm(False)
        r._closing_at = time.monotonic() - 1
        r.tick()
        names = sorted(f for f in os.listdir(d) if f.endswith('.tlog'))
        # USB 는 실내라 버려지고 LTE·ELRS 는 남는다 — 파일마다 따로 판정
        check('LTE·ELRS 만 남는다', [n.rsplit('_', 1)[1] for n in names], ['ELRS.tlog', 'LTE.tlog'])
        open(os.path.join(d, names[0].replace('_ELRS', '_USB')), 'wb').write(b'x')
        old = os.path.join(d, '2026-09-05_18-24-03_KST_FC.tlog')
        open(old, 'wb').write(b'x')
        open(os.path.join(d, '2026-09-05_18-24-03_KST_ELRS.tlog'), 'wb').write(b'x')
        g = M.list_recordings(d)
        check('목록: 새 이름은 한 비행으로', g[0]['kinds'], ['ELRS', 'LTE', 'USB'])
        check('목록: 옛 _FC 도 읽는다', g[1]['kinds'], ['ELRS', 'FC'])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _free_port(kind):
    import socket
    sk = socket.socket(socket.AF_INET, kind)
    sk.bind(('127.0.0.1', 0))
    port = sk.getsockname()[1]
    sk.close()
    return port


def t_recording_sigterm():
    """systemd stop(SIGTERM) 도 Ctrl-C 처럼 기록을 닫고 판정한다 — 진짜 main() 을 띄워 본다.

    🔴 포트는 빈 것을 골라 쓴다 — 돌고 있는 트래커(4400·14550~)를 건드리지 않는다.
    """
    import signal
    import socket
    import subprocess
    d = tempfile.mkdtemp()
    try:
        udp, http = _free_port(socket.SOCK_DGRAM), _free_port(socket.SOCK_STREAM)
        # serve_forever 직전에 ARM 한 기록 둘(LTE·USB 실내)을 열어 두고 신호를 기다린다
        code = (
            'import sys; sys.path.insert(0, %r); import mav_live as M\n'
            'orig = M.ThreadingHTTPServer.serve_forever\n'
            'def sf(self, *a):\n'
            '    if self.address_family != M.socket.AF_INET:\n'   # ::1 쪽 서버도 serve_forever 를 부른다
            '        return orig(self, *a)\n'
            '    r = M.Handler.st.rec\n'
            '    with M.Handler.st.lock:\n'
            '        r.on_arm(True)\n'
            '        r.write(b"x" * 300, "LTE", {})\n'
            '        r.write(b"x" * 300, "USB", {})\n'
            '    print("ready", flush=True)\n'
            '    return orig(self, *a)\n'
            'M.ThreadingHTTPServer.serve_forever = sf\n'
            'sys.argv = ["mav_live", "--listen", "127.0.0.1:%d", "--http", "%d", "--rec-dir", %r]\n'
            'M.main()\n'
            % (os.path.dirname(os.path.abspath(__file__)), udp, http, d))
        env = dict(os.environ, LIVE_BACKPACK_AUTOBIND='0', SHADE_PB_CACHE=os.path.join(d, 'cache'))
        p = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, env=env, text=True)
        try:
            for line in p.stdout:
                if line.strip() == 'ready':
                    break
            time.sleep(0.2)
            p.send_signal(signal.SIGTERM)
            p.wait(10)
        finally:
            if p.poll() is None:
                p.kill()
        names = sorted(f for f in os.listdir(d) if f.endswith('.tlog'))
        check('SIGTERM: LTE 는 남고 USB(실내)는 지운다', [n.rsplit('_', 1)[1] for n in names], ['LTE.tlog'])
        check('SIGTERM: 끝까지 디스크에', os.path.getsize(os.path.join(d, names[0])) if names else 0, 308)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_playback_cache_truncated():
    """잘린 .json.gz 캐시는 EOFError — 지우고 새로 굽는다."""
    import gzip
    import playback
    d = tempfile.mkdtemp()
    real = playback.load_flight
    try:
        log = os.path.join(d, 'a.ulg')
        open(log, 'wb').write(b'x')
        pb = M.Playback(os.path.join(d, 'cache'))
        os.makedirs(pb.cache_dir)
        stt = os.stat(log)
        cf = os.path.join(pb.cache_dir, 'a.ulg.%s.%d.%d.json.gz' % (pb.fp, stt.st_size, int(stt.st_mtime)))
        full = gzip.compress(b'{"ok": 1, "pad": "' + b'z' * 5000 + b'"}')
        open(cf, 'wb').write(full[:len(full) // 2])
        playback.load_flight = lambda path: {'rebuilt': True}
        try:
            got = pb._bake('a.ulg', log)
        except Exception as e:                     # noqa: BLE001
            got = repr(e)
        check('잘린 캐시 → 다시 굽는다', got, {'rebuilt': True})
        with gzip.open(cf, 'rt') as fh:
            check('캐시가 새것으로 바뀐다', fh.read(), '{"rebuilt": true}')
    finally:
        playback.load_flight = real
        shutil.rmtree(d, ignore_errors=True)


def t_routes():
    """재생의 미션·RTL 경로 — 수행한 항목에서 번호당 하나, 고도는 홈 기준, RTL 은 구간별."""
    import numpy as np
    import playback
    nan = float('nan')
    rows = [  # t, seq, cmd, lat, lon, alt, 상대
        (2.0,  0, 22, 35.10, 128.10, 45.0, 0),   # 이륙 — 해발 → 홈 40 기준 5
        (12.0, 0, 16, 35.10, 128.11, 5.0,  1),   # FC 가 끼운 WAYPOINT — 빠진다
        (14.0, 1, 19, 35.11, 128.11, 5.0,  1),
        (26.0, 2, 16, 35.12, 128.11, 45.0, 0),   # 착륙 앞 WAYPOINT — 21 로 바뀐다
        (29.0, 2, 21, 35.12, 128.11, 0.0,  1),
        (30.0, 2, 0,  35.12, 128.11, 0.0,  1),   # 명령 없음 — 빠진다
        (31.0, 3, 16, nan,   nan,    5.0,  1),   # 좌표 없음 — 빠진다
        (41.0, 0, 31, 35.13, 128.12, 60.0, 0),   # RTL 1 (모드 전환보다 0.2초 앞)
        (45.0, 1, 16, 35.10, 128.10, 60.0, 0),
        (50.0, 7, 21, 35.10, 128.10, 42.0, 0),
        (71.0, 0, 31, 35.14, 128.13, 55.0, 0),   # RTL 2 — 사이에 다른 모드
        (90.0, 0, 16, 35.15, 128.14, 5.0,  1),   # POSCTL 중 — 빠진다
    ]
    a = np.array(rows, dtype=float)
    items = {'timestamp': a[:, 0] * 1e6, 'sequence_current': a[:, 1], 'nav_cmd': a[:, 2], 'latitude': a[:, 3],
             'longitude': a[:, 4], 'altitude': a[:, 5], 'altitude_is_relative': a[:, 6]}
    status = {'timestamp': np.array([0, 2, 40.2, 60, 70.8, 80], dtype=float) * 1e6,
              'nav_state': np.array([15, 3, 5, 2, 5, 2])}
    home = {'timestamp': np.array([0.0]), 'alt': np.array([40.0])}
    mis, rtl = playback._routes(items, status, home, 0, 100)
    check('미션 — 번호당 진짜 명령, 고도 홈 기준', mis, [[35.1, 128.1, 0, 22, 5.0, 3], [35.11, 128.11, 1, 19, 5.0, 3], [35.12, 128.11, 2, 21, 0.0, 3]])
    check('RTL — 구간 둘', rtl, [[[35.13, 128.12, 20.0], [35.1, 128.1, 20.0], [35.1, 128.1, 2.0]], [[35.14, 128.13, 15.0]]])
    check('토픽 없음 → 비움', playback._routes(None, status, home, 0, 100), ([], []))


def t_t0_utc():
    """재생 프레임 t=0 의 UTC — GPS time_utc_usec 와 그 timestamp 짝의 중앙값 (기내 녹화 맞추기)."""
    import numpy as np
    import playback

    class DS:
        def __init__(self, name, data):
            self.name, self.data = name, data

    class U:
        def __init__(self, *ds):
            self.data_list = list(ds)
    ts = np.array([0, 10_000_000, 10_200_000, 10_400_000, 10_600_000], dtype=np.uint64)
    tu = np.array([0, 1_791_878_845_000_000, 1_791_878_845_200_000, 1_791_878_999_000_000,
                   1_791_878_845_600_000], dtype=np.uint64)      # 0 = 수신 전, 셋째 뒤는 튀는 표본
    off = playback._utc_offset(U(DS('vehicle_gps_position', {'timestamp': ts, 'time_utc_usec': tu})))
    check('GPS 짝 중앙값 (0·튀는 값 무시)', round(off, 3), 1_791_878_835.0)
    off = playback._utc_offset(U(DS('sensor_gps', {'timestamp': ts, 'time_utc_usec': tu})))
    check('vehicle_gps_position 없으면 sensor_gps', round(off, 3), 1_791_878_835.0)
    check('GPS 시각 없음 → None', playback._utc_offset(U(DS('sensor_gps', {'timestamp': ts, 'time_utc_usec': ts * 0}))), None)
    real = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'logs', '2026-10-13_08_07_25.ulg')
    if os.path.exists(real):                       # .ulg 는 git 에 없다 — 있는 PC 에서만
        fl = playback.load_flight(real)
        # 파일명(FC SD, UTC 08:07:25) 과 1초 안 — arm 이 로그 시작 직후다
        check('실로그 t0_utc (gps, 파일명과 1초 안)', (fl['t0_src'], abs(fl['t0_utc'] - 1791878845.0) < 1.0), ('gps', True))


def t_rc_time():
    st = M.State()
    msg = _M('RC_CHANNELS', rssi=255, chancount=8,
             **{'chan%d_raw' % i: 1500 for i in range(1, 19)})
    t0 = time.time()
    M.handle(msg, st)
    check('rc_t = RC_CHANNELS 받은 시각', abs(st.d.get('rc_t', 0) - t0) < 1.0, True)
    check('rc_chan 은 그대로', st.d['rc_chan'], [1500] * 8)


def t_recording_keeps_takeoff():
    d = tempfile.mkdtemp()
    try:
        r = M.Recorder(d, enabled=True)
        r.on_arm(True)
        frame = b'\xfd' + b'x' * 200
        n = 9600
        for i in range(n):
            r.write(frame, 'ELRS',
                    {'fix': 1, 'sats': 2} if i < 3000 else {'fix': 3, 'sats': 9})
        r.on_arm(False)
        r._closing_at = time.monotonic() - 1
        r.tick()
        files = [f for f in os.listdir(d) if f.endswith('.tlog')]
        got = os.path.getsize(os.path.join(d, files[0])) // (len(frame) + 8) if files else 0
        # fix 이전 3000 프레임까지 다 들어 있어야 한다 (이륙 순간이 그 안에 있다)
        check('fix 이전 프레임도 파일에 있다 (이륙이 안 잘린다)', got, n)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_recording_flush():
    """링크가 다 끊겨 파일이 열린 채여도 받은 데까지는 디스크에 있다 (블랙박스)."""
    d = tempfile.mkdtemp()
    try:
        r = M.Recorder(d, enabled=True)
        r.on_arm(True)
        r.write(b'\xfd' + b'x' * 200, 'LTE', {})
        r.tick()                                  # 1초마다 도는 것 — 프레임이 더 안 와도
        f = [x for x in os.listdir(d) if x.endswith('.tlog')]
        check('열린 채로 디스크에 있다', os.path.getsize(os.path.join(d, f[0])) if f else 0, 209)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ── 5. 오래된 기록 청소 ───────────────────────────────────────────────
def t_prune():
    d = tempfile.mkdtemp()
    try:
        old = os.path.join(d, '2026-01-01_00-00-00_KST_FC.tlog')
        new = os.path.join(d, '2026-09-06_00-00-00_KST_FC.tlog')
        other = os.path.join(d, 'notes.txt')
        for f in (old, new, other):
            open(f, 'wb').write(b'x')
        os.utime(old, (time.time() - 200 * 86400,) * 2)
        os.utime(new, (time.time() - 5 * 86400,) * 2)
        check('90일 지난 것만 지운다', M.prune_recordings(d, days=90), 1)
        check('.tlog 아닌 파일은 안 건드린다', os.path.exists(other), True)
        check('최근 기록은 남는다', os.path.exists(new), True)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_message_delta():
    """중계용 메시지 증분 — msince 뒤의 줄만, 모르면 최근 40줄과 msg_from."""
    st = M.State()
    for i in range(5):
        M._push_message(st, 'INFO', str(i))
    s = st.snapshot(0, False)
    check('msince 없음 = 최근 40줄', [m['text'] for m in s['messages']], ['0', '1', '2', '3', '4'])
    s = st.snapshot(0, False, 3)
    check('msince=3 → 3,4', ([m['text'] for m in s['messages']], s['msg_from'], s['msg_n']), (['3', '4'], 3, 5))
    s = st.snapshot(0, False, 5)
    check('새 줄 없음', (s['messages'], s['msg_from']), ([], 5))
    s = st.snapshot(0, False, 9)
    check('받는 쪽이 더 앎 → 통째로', (len(s['messages']), s['msg_from']), (5, 0))
    for i in range(5, 260):
        M._push_message(st, 'INFO', str(i))
    s = st.snapshot(0, False, 10)
    check('버린 줄을 원함 → 최근 40', (len(s['messages']), s['msg_from'], s['messages'][0]['text']), (40, 220, '220'))
    s = st.snapshot(0, False, 250)
    check('증분 10줄', (len(s['messages']), s['msg_from']), (10, 250))


if __name__ == '__main__':
    for fn in (t_arbitration, t_gps_coords, t_battery_removed, t_battery_pct, t_parse, t_toggle, t_recording,
               t_recording_unarmed_floor, t_recording_split, t_recording_sigterm,
               t_recording_keeps_takeoff, t_recording_flush, t_prune, t_message_delta,
               t_playback_cache_truncated, t_rc_time, t_t0_utc, t_routes):
        fn()
    print('\n%d PASS · %d FAIL' % (PASS, FAIL))
    sys.exit(1 if FAIL else 0)
