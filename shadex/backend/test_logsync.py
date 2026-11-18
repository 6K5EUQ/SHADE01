"""로그 업로드(logsync)·목록 정규화 시험 — FC·랩서버 없이 전송 계층을 가짜로 바꾼다."""
import json
import os
import sys
import urllib.error
import urllib.request

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logsync as L  # noqa: E402
import server as S  # noqa: E402

CONF = {'SERVER': 'user@lab', 'SERVER_LOGS': '/srv/data/logs', 'SERVER_VENV': '~/venv/bin/python',
        'SERVER_REPO': '~/SHADE01', 'PRUNED_FILE': '/srv/data/pruned.txt', 'JUDGED_FILE': '/srv/data/judged.txt',
        'KEEP_FILE': '/srv/data/always-keep.txt', 'SERVER_UNIT': 'lab-unit'}


# ---------- 목록 정규화 ----------

def test_title_and_order_with_duplicate_numbers():
    tracker = [   # 트래커가 주는 순서·모양 그대로 (번호 내림차순, 같은 번호가 두 날짜에)
        {'name': 'log_98_2026-8-25-18-11-28.ulg', 'disp': 'log_98_2026-8-25-18-11-28.ulg', 'num': 98, 'size': 5094960},
        {'name': 'log_77_2026-8-22-13-34-07.ulg', 'disp': 'log_77_2026-8-22-13-34-07.ulg', 'num': 77, 'size': 574307},
        {'name': 'log_75_2026-10-13-17-35-03.ulg', 'disp': 'log_75_2026-10-13-17-35-03.ulg', 'num': 75},
        {'name': 'log_71_2026-10-13-17-32-11.ulg', 'disp': 'log_71_2026-10-13-17-32-11.ulg', 'num': 71},
        {'name': 'log_71_2026-8-22-13-29-25.ulg', 'disp': 'log_71_2026-8-22-13-29-25.ulg', 'num': 71},
    ]
    out = S.normalize_logs(tracker)
    assert [x['title'] for x in out] == [
        'log_75 · 2026-10-13 17:35',
        'log_71 · 2026-10-13 17:32',
        'log_98 · 2026-08-25 18:11',
        'log_77 · 2026-08-22 13:34',
        'log_71 · 2026-08-22 13:29',
    ]
    assert out[2]['utc'] == '2026-08-25T18:11:28' and out[2]['size'] == 5094960
    assert out[2]['name'] == 'log_98_2026-8-25-18-11-28.ulg'      # 재생에 쓰는 이름은 그대로


def test_other_name_forms():
    out = S.normalize_logs([
        {'name': '2026-10-13_08_35_03.ulg'},                       # FC 이름 = UTC → +9
        {'name': 'REF_other.ulg', 'when': '2026-09-01 10:00'},      # 번호 없음 — 트래커 when
        {'name': 'RECOVERED_x.ulg'},                                # 시각 없음 — 맨 아래
        {'name': 'web.ulg', 'utc': '2026-10-14T09:00:00', 'badge': 'flight'},   # 웹 목록 모양
        'junk', {'size': 1},
    ])
    assert [x['title'] for x in out] == ['web · 2026-10-14 09:00', '2026-10-13_08_35_03 · 2026-10-13 17:35',
                                         'REF_other · 2026-09-01 10:00', 'RECOVERED_x']
    assert out[0]['badge'] == 'flight' and out[1]['utc'] == '2026-10-13T17:35:03'


def test_same_time_orders_by_number():
    out = S.normalize_logs([{'name': 'log_5_2026-9-1-10-0-0.ulg'}, {'name': 'log_6_2026-9-1-10-0-0.ulg'}])
    assert [x['num'] for x in out] == [6, 5]


# ---------- 가짜 전송 계층 ----------

class FakeT:
    def __init__(self, tmp, fc_ok=True, holder_forever=False, verdict='keep\tflight (위성 30)'):
        self.tmp = tmp
        self.calls = []
        self.bridge_on = True
        self.fc_ok = fc_ok
        self.holder_forever = holder_forever
        self.verdict = verdict
        self.inputs = {}
        self.sizes = {'08_35_03.ulg': 2340000, '09_00_00.ulg': 5000000}

    def fc_present(self):
        return True

    free = None

    def free_dev(self, usb_only=False):
        return self.free

    def bridge(self, verb):
        self.calls.append(('bridge', verb))
        if verb == 'is-active':
            return self.bridge_on
        self.bridge_on = verb == 'start'
        return True

    def port_holder(self):
        return '1234' if self.holder_forever else ''

    def fc(self, *args, timeout=900, abort=None):
        self.calls.append(('fc',) + args)
        assert args[0] in ('fcfetch.py', 'fclist.py')            # FC 에는 읽기 도구만
        assert args[0] != 'fcfetch.py' or args[1] in ('ls', 'get')
        if not self.fc_ok:
            return 1, 'HEARTBEAT 없음'
        paths = [a for a in args[2:] if a.startswith('/')] if args[:2] == ('fcfetch.py', 'ls') else []
        if args[:2] == ('fcfetch.py', 'ls') and not paths:
            return 0, ('[/fs/microsd/log] err=0  3개\n  DIR 2026-10-01\n  DIR 2026-10-12\n  DIR 2026-10-13\n')
        if args[:2] == ('fcfetch.py', 'ls'):
            out = ''
            for p in paths:
                if p.endswith('2026-10-13'):
                    out += ('[%s] err=0  3개\n      08_35_03.ulg              2.34M\n'
                            '      09_00_00.ulg              5.00M\n      09_10_00.ulg              0.50M\n' % p)
                else:
                    out += '[%s] err=0  0개\n' % p
            return 0, out
        if args[:2] == ('fcfetch.py', 'get'):
            with open(args[3], 'wb') as f:          # 목록 크기 그대로 (성긴 파일)
                f.truncate(self.sizes.get(os.path.basename(args[2]), 1))
            return 0, 'ok err=0'
        if args[0] == 'fclist.py':
            with open(args[2], 'w') as f:
                f.write('[]')
            return 0, ''
        return 1, ''

    def logcheck(self, p):
        self.calls.append(('logcheck', os.path.basename(p)))
        return True

    def srv(self, cmd, input=None, timeout=300):
        self.calls.append(('srv', cmd))
        if 'stat -c' in cmd:
            return 0, 'log_75_2026-10-13-17-35-03.ulg\t2342502\nlog_70_2026-10-12-10-00-00.ulg\t9000000\n'
        if 'uploadable.py' in cmd:
            return 0, '__TODO__1\n%s\t2026-10-13_09_00_00.ulg\n' % self.verdict
        if 'rm -f --' in cmd:
            self.inputs['delete'] = input
            return 0, '1\n'
        if "seen[$1]" in cmd:
            self.inputs['judged'] = input
            return 0, ''
        if 'renumber.py' in cmd:
            self.inputs['entries'] = input
            return 0, 'RENAME\t2026-10-13_09_00_00.ulg\tlog_76_2026-10-13-18-00-00.ulg\n'
        return 0, ''

    def put(self, paths, remote_dir, abort=None):
        self.calls.append(('put', [os.path.basename(p) for p in paths], remote_dir))
        return True

    def health(self):
        return True

    rows = None

    def catalog(self):
        return self.rows


def run(t, tmp, **kw):
    return L.run_sync(t, CONF, tmp / 'logs', log=lambda m: None, sleep=lambda s: None, **kw)


def test_sync_fetches_only_missing_and_uploads(tmp_path):
    t = FakeT(tmp_path)
    r = run(t, tmp_path)
    gets = [c for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'get')]
    assert [c[3] for c in gets] == ['/fs/microsd/log/2026-10-13/09_00_00.ulg']   # 서버에 있는 것·1MB 미만 제외
    lss = [c[3:] for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'ls') and len(c) > 3]
    assert lss == [('/fs/microsd/log/2026-10-12', '/fs/microsd/log/2026-10-13')]   # 최근 폴더만, 한 번에
    assert ('put', ['2026-10-13_09_00_00.ulg'], '/srv/data/logs') in t.calls
    assert ('logcheck', '2026-10-13_09_00_00.ulg') in t.calls
    assert r['uploaded'] == 1
    assert t.inputs['judged'].startswith('2026-10-13_09_00_00.ulg\tflight')
    assert t.inputs['entries'] == '[]'
    br = [c[1] for c in t.calls if c[0] == 'bridge']
    assert br == ['is-active', 'stop', 'start']
    # 브리지는 업로드 전에 되살린다 — FC 일이 끝나면 바로
    i_start = t.calls.index(('bridge', 'start'))
    assert i_start < next(i for i, c in enumerate(t.calls) if c[0] == 'put')
    assert any('systemctl restart lab-unit' in c[1] for c in t.calls if c[0] == 'srv')


def test_sync_ground_is_deleted_and_not_counted(tmp_path):
    t = FakeT(tmp_path, verdict='keep\tground (위성 3)')
    r = run(t, tmp_path)
    assert r['uploaded'] == 0
    assert t.inputs['delete'].startswith('2026-10-13_09_00_00.ulg\tground')


def test_sync_auto_tag_kept(tmp_path):
    t = FakeT(tmp_path, verdict='keep\tground+misn (위성 3)')
    assert run(t, tmp_path)['uploaded'] == 1 and 'delete' not in t.inputs


def test_sync_already_local_is_uploaded_without_refetch(tmp_path):
    (tmp_path / 'logs').mkdir()
    (tmp_path / 'logs' / '2026-10-13_09_00_00.ulg').write_bytes(b'x')
    t = FakeT(tmp_path)
    assert run(t, tmp_path)['uploaded'] == 1
    assert not [c for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'get')]


def test_sync_dry_touches_nothing(tmp_path):
    t = FakeT(tmp_path)
    r = run(t, tmp_path, dry=True)
    assert r == {'uploaded': 0, 'want': ['09_00_00.ulg\t5.00\t2026-10-13']}
    assert not [c for c in t.calls if c[0] == 'put' or c[:3] == ('fc', 'fcfetch.py', 'get')]
    assert t.bridge_on


def test_sync_fc_failure_restores_bridge(tmp_path):
    t = FakeT(tmp_path, fc_ok=False)
    with pytest.raises(L.SyncError, match='FC 없음'):
        run(t, tmp_path)
    assert t.bridge_on and t.calls[-1] == ('bridge', 'start')


def test_sync_port_busy_restores_bridge(tmp_path):
    t = FakeT(tmp_path, holder_forever=True)
    clock = iter(range(0, 100))
    with pytest.raises(L.SyncError, match='링크 점유'):
        L.run_sync(t, CONF, tmp_path / 'logs', log=lambda m: None, sleep=lambda s: None,
                   clock=lambda: next(clock))
    assert t.bridge_on
    assert not [c for c in t.calls if c[0] == 'fc']


def test_keep_badge():
    assert L.keep_badge('hover+rtl (위성 30 · eph 0.17m)')
    assert not L.keep_badge('abort (2초)') and not L.keep_badge('indoor')


def test_read_conf(tmp_path):
    f = tmp_path / 'hosts.conf'
    f.write_text('SOURCES=(\n  "a@b"\n)\nSERVER="u@lab"\nSERVER_LOGS="/d/x/logs"\nSERVER_VENV="~/v/bin/python"\n')
    c = L.read_conf(f)
    assert c['SERVER'] == 'u@lab' and c['PRUNED_FILE'] == '/d/x/pruned.txt' and c['SERVER_VENV'] == '~/v/bin/python'
    with pytest.raises(L.SyncError):
        L.read_conf(tmp_path / 'none.conf')


def test_rq_keeps_tilde():
    assert L.rq('~/a b/py') == "~/'a b/py'" and L.rq('/x y') == "'/x y'"


# ---------- 작업 상태 ----------

def ls(armed, runner=None, present=True, tmp=None):
    t = FakeT(tmp)
    t.fc_present = lambda: present
    return L.LogSync(armed=lambda: armed, transport=t, conf=CONF, local_dir=tmp,
                     runner=runner or (lambda *a, **k: {'uploaded': 3, 'want': []}))


def test_logsync_refuses_when_armed_or_unknown(tmp_path):
    assert ls(True, tmp=tmp_path).start() == {'state': 'error', 'uploaded': 0, 'reason': '시동 중'}
    assert ls(None, tmp=tmp_path).start()['reason'] == '상태 불명'
    assert ls(False, present=False, tmp=tmp_path).start()['reason'] == 'FC 없음'


def test_logsync_done_and_error(tmp_path):
    s = ls(False, tmp=tmp_path)
    assert s.start(wait=True) == {'state': 'done', 'uploaded': 3, 'reason': ''}

    def boom(*a, **k):
        raise L.SyncError('서버 없음')
    s = ls(False, runner=boom, tmp=tmp_path)
    assert s.start(wait=True) == {'state': 'error', 'uploaded': 0, 'reason': '서버 없음'}


def test_logsync_second_start_returns_running(tmp_path):
    import threading
    gate = threading.Event()
    s = ls(False, runner=lambda *a, **k: (gate.wait(5), {'uploaded': 1, 'want': []})[1], tmp=tmp_path)
    assert s.start()['state'] == 'running'
    assert s.start()['state'] == 'running'
    gate.set()
    s.thread.join(5)
    assert s.status()['state'] == 'done'


# ---------- HTTP ----------

def _req(url, method='GET', body=None):
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={'Content-Type': 'application/json', 'X-SHADEX': '1'})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _serve(tmp_path, logsync=None):
    import threading
    (tmp_path / 'pub').mkdir(exist_ok=True)
    ctx = S.Ctx(static=tmp_path / 'pub', tracker='http://127.0.0.1:1', cache=tmp_path / 'tiles',
                linkctl='http://127.0.0.1:1', mission=object(), logsync=logsync)
    srv = S.make_server(ctx, '127.0.0.1', 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, 'http://127.0.0.1:%d' % srv.server_address[1]


def test_http_master(tmp_path):
    srv, base = _serve(tmp_path, ls(False, tmp=tmp_path))
    try:
        assert _req(base + '/api/logs/sync') == (200, {'state': 'idle', 'uploaded': 0, 'reason': ''})
        code, st = _req(base + '/api/logs/sync', 'POST', b'{}')
        assert code == 200 and st['state'] in ('running', 'done')
    finally:
        srv.shutdown()


def test_http_master_tracker_down_is_unknown(tmp_path, monkeypatch):
    # 실제 LogSync — 트래커가 없으니 시동 상태를 모른다. FC 가 있으면 거절 (진짜 전송은 안 만든다)
    monkeypatch.setattr(L, 'Transport', lambda c: FakeT(tmp_path))
    monkeypatch.setattr(L, 'read_conf', lambda: {})
    srv, base = _serve(tmp_path)
    try:
        assert _req(base + '/api/logs/sync', 'POST', b'{}')[1]['reason'] == '상태 불명'
    finally:
        srv.shutdown()


def test_unknown_without_fc_uploads_prefetched(tmp_path):
    """Pi5: FC 를 끄면 트래커가 못 들어 시동 상태를 모른다 — FC 가 없으니 받아 둔 것만 올린다."""
    t = FakeT(tmp_path)
    t.fc_present = lambda: False
    (tmp_path / 'log_1.ulg').write_bytes(b'x')
    ran = []
    s = L.LogSync(armed=lambda: None, transport=t, conf={}, local_dir=tmp_path,
                  runner=lambda *a, **k: ran.append(1))
    st = s.start(wait=True)
    assert ran and st['reason'] != '상태 불명'


def test_logsync_fc_present_real_class(tmp_path, monkeypatch):
    """서버가 부르는 LogSync.fc_present — 전송 계층이 있으면 그것에, 없으면 FC 경로 설정에 묻는다."""
    assert L.LogSync(armed=lambda: False, transport=FakeT(tmp_path)).fc_present() is True
    dev = tmp_path / 'ttyAMA0'
    monkeypatch.setattr(L, 'FC_DEVICES', f'{dev}@921600')
    live = [True]
    monkeypatch.setattr(L, 'tracker_live', lambda: live[0])
    ls = L.LogSync(armed=lambda: False)
    assert ls.fc_present() is False
    dev.write_text('')
    assert ls.fc_present() is True
    live[0] = False                       # Pi5: UART 노드는 늘 있다 — 트래커가 FC 를 못 들으면 「없음」
    assert ls.fc_present() is False


def test_sync_free_path_keeps_bridge(tmp_path):
    """빈 경로(Pi5 의 USB)가 있으면 브리지를 세우지 않고 그 경로로 받는다."""
    t = FakeT(tmp_path)
    t.free = 1
    assert run(t, tmp_path)['uploaded'] == 1
    assert [c[1] for c in t.calls if c[0] == 'bridge'] == []
    assert t.bridge_on


def test_sync_without_fc_uploads_prefetched(tmp_path):
    """FC 가 안 보이면 미리 받아 둔 것 중 랩서버에 없는 것만 올린다 — FC 에는 안 붙는다."""
    d = tmp_path / 'logs'
    d.mkdir()
    (d / '2026-10-13_09_00_00.ulg').write_bytes(b'x' * 10)
    (d / '2026-10-13_08_35_03.ulg').write_bytes(b'x' * 2342502)  # 랩서버에 이미 있다 (log_75 …17-35-03)
    (d / L.ENTRIES).write_text('[1]')
    t = FakeT(tmp_path)
    t.fc_present = lambda: False
    assert run(t, tmp_path)['uploaded'] == 1
    assert not [c for c in t.calls if c[0] in ('fc', 'bridge')]
    assert ('put', ['2026-10-13_09_00_00.ulg'], '/srv/data/logs') in t.calls
    assert t.inputs['entries'] == '[1]'


def test_sync_without_fc_or_prefetched_is_fc_missing(tmp_path):
    t = FakeT(tmp_path)
    t.fc_present = lambda: False
    with pytest.raises(L.SyncError, match='FC 없음'):
        run(t, tmp_path)


def test_prefetch_newest_dir_over_usb_only(tmp_path):
    t = FakeT(tmp_path)
    t.free = 1
    r = L.prefetch(t, tmp_path / 'logs', abort=lambda: False, log=lambda m: None)
    assert r['files'] == 2 and r['mb'] == 7.34                     # 0.5MB 는 빼고, 가장 최근 폴더만
    gets = [c[3] for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'get')]
    assert gets == ['/fs/microsd/log/2026-10-13/09_00_00.ulg', '/fs/microsd/log/2026-10-13/08_35_03.ulg']
    assert (tmp_path / 'logs' / '2026-10-13_09_00_00.ulg').exists()
    assert not list((tmp_path / 'logs').glob('*.part'))
    assert (tmp_path / 'logs' / L.ENTRIES).exists()
    assert not [c for c in t.calls if c[0] == 'bridge']
    assert L.prefetch(t, tmp_path / 'logs', abort=lambda: False, log=lambda m: None)['files'] == 0   # 이미 있다


def test_prefetch_skips_without_free_usb(tmp_path):
    t = FakeT(tmp_path)
    assert L.prefetch(t, tmp_path / 'logs', abort=lambda: False, log=lambda m: None) is None
    assert not t.calls


def test_prefetch_stops_on_arm(tmp_path):
    t = FakeT(tmp_path)
    t.free = 1
    real = t.fc

    def fc(*a, **k):
        if a[:2] == ('fcfetch.py', 'get'):
            t.calls.append(('fc',) + a)
            return 130, 'aborted'
        return real(*a, **k)
    t.fc = fc
    with pytest.raises(L.SyncError, match='시동'):
        L.prefetch(t, tmp_path / 'logs', abort=lambda: True, log=lambda m: None)
    assert len([c for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'get')]) == 1
    assert not list((tmp_path / 'logs').glob('*'))


def test_tick_prefetches_after_disarm(tmp_path, monkeypatch):
    state = {'armed': False}
    t = FakeT(tmp_path)
    s = L.LogSync(armed=lambda: state['armed'], transport=t, conf=CONF, local_dir=tmp_path / 'logs')
    calls = []
    monkeypatch.setattr(L, 'prefetch', lambda *a, **k: calls.append(1) or {'files': 1, 'mb': 5.0, 's': 3.0})
    s.tick(0)
    state['armed'] = True
    s.tick(1)
    state['armed'] = False
    s.tick(2)
    s.tick(2 + L.PREFETCH_SETTLE_S - 1)
    assert calls == []                                             # 로거가 닫을 때까지 기다린다
    s.tick(2 + L.PREFETCH_SETTLE_S)
    assert calls == [1]
    assert s.status()['pre'] == {'files': 1, 'mb': 5.0, 's': 3.0, 'state': 'done'}
    s.tick(100)
    assert calls == [1]                                            # 한 번만


def test_sync_free_path_silent_falls_back_to_bridge_stop(tmp_path):
    """빈 경로(죽은 UART)에 FC 가 말이 없으면 브리지를 세우고 전 경로로 받는다."""
    t = FakeT(tmp_path)
    t.free = 0
    real = t.fc

    def fc(*a, **k):
        if t.only is not None:
            t.calls.append(('fc-only',) + a)
            return 1, 'HEARTBEAT 없음'
        return real(*a, **k)
    t.only = None
    t.fc = fc
    assert run(t, tmp_path)['uploaded'] == 1
    assert [c[1] for c in t.calls if c[0] == 'bridge'] == ['is-active', 'stop', 'start']
    assert ('fc-only', 'fcfetch.py', 'ls', '--hb-timeout', '6') in t.calls     # 20초를 다 기다리지 않는다


def test_sync_via_bridge_keeps_link(tmp_path, monkeypatch):
    """빈 경로가 없어도 브리지 UDP 가 있으면 브리지를 세우지 않고 그 너머로 받는다 (앱 LINK LOST 없음)."""
    monkeypatch.setattr(L, 'BRIDGE_UDP', '100.113.82.108:14550')
    t = FakeT(tmp_path)
    seen = []
    real = t.fc

    def fc(*a, **k):
        seen.append(t.only)
        return real(*a, **k)
    t.only = None
    t.fc = fc
    assert run(t, tmp_path)['uploaded'] == 1
    assert [c[1] for c in t.calls if c[0] == 'bridge'] == ['is-active']
    assert set(seen) == {L.VIA_BRIDGE} and t.bridge_on and t.only is None


def test_sync_via_bridge_skips_uart_probe(tmp_path, monkeypatch):
    """브리지가 돌면 빈 경로는 USB 만 본다 — 기지에서 비어 있는 UART 를 6초씩 두드리지 않는다."""
    monkeypatch.setattr(L, 'BRIDGE_UDP', '100.113.82.108:14550')
    t = FakeT(tmp_path)
    asked = []
    t.free_dev = lambda usb_only=False: asked.append(usb_only)
    assert run(t, tmp_path)['uploaded'] == 1
    assert asked == [True]
    assert not [c for c in t.calls if c[0] == 'bridge' and c[1] != 'is-active']


def test_sync_via_bridge_silent_falls_back_to_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(L, 'BRIDGE_UDP', '100.113.82.108:14550')
    t = FakeT(tmp_path)
    real = t.fc

    def fc(*a, **k):
        if t.only == L.VIA_BRIDGE:
            t.calls.append(('fc-bridge',) + a)
            return 1, 'HEARTBEAT 없음'
        return real(*a, **k)
    t.only = None
    t.fc = fc
    assert run(t, tmp_path)['uploaded'] == 1
    assert [c[1] for c in t.calls if c[0] == 'bridge'] == ['is-active', 'is-active', 'stop', 'start']
    assert len([c for c in t.calls if c[0] == 'fc-bridge']) == 2


def test_delete_log_lab_and_local_copies(tmp_path):
    a, b = tmp_path / 'rim3', tmp_path / 'pi'
    a.mkdir(), b.mkdir()
    (a / 'log_519_2026-11-6-16-46-46.ulg').write_bytes(b'x')
    (b / '2026-11-06_07_43_03.ulg').write_bytes(b'x')
    (b / '2026-11-06_07_48_38.ulg').write_bytes(b'x')                       # 다른 비행은 남는다
    t = FakeT(tmp_path)
    r = L.delete_log(t, CONF, 'log_519_2026-11-6-16-46-46.ulg', '/fs/microsd/log/2026-11-06/07_43_03.ulg',
                     [a, b], log=lambda m: None, sleep=lambda s: None)
    assert r == {'ok': True, 'local': 2}
    assert sorted(p.name for p in b.iterdir()) == ['2026-11-06_07_48_38.ulg']
    cmd = [c[1] for c in t.calls if c[0] == 'srv']
    assert "rm -f -- log_519_2026-11-6-16-46-46.ulg" in cmd[0]
    assert '2026-11-06_07_43_03.ulg' in cmd[0] and '/srv/data/pruned.txt' in cmd[0]   # FC 이름으로 기록
    assert 'systemctl restart lab-unit' in cmd[1]
    assert not [c for c in t.calls if c[0] in ('fc', 'bridge')]                     # FC 는 안 건드린다


def test_delete_log_local_only_and_bad_name(tmp_path):
    t = FakeT(tmp_path)
    assert L.delete_log(t, CONF, 'log_1_2026-1-1-1-1-1.ulg', None, [tmp_path], lab=False, log=lambda m: None) \
        == {'ok': True, 'local': 0}
    assert not t.calls
    for bad in ('../x.ulg', 'log_1_2026-1-1-1-1-1.ulg; rm -rf ~', '2026-11-06_07_43_03.ulg'):
        with pytest.raises(L.SyncError, match='이름'):
            L.delete_log(t, CONF, bad, None, [tmp_path], log=lambda m: None)


# ---------- 2026-11-08 감사 ----------

def test_fc_present_usb_unchanged_uart_needs_tracker(monkeypatch):
    monkeypatch.setattr(L.glob, 'glob', lambda p: ['/dev/serial/by-id/x'])
    assert L.fc_present([(None, None)], live=lambda: False)            # rim3: USB 가 있으면 있다
    monkeypatch.setattr(L.glob, 'glob', lambda p: [])
    assert not L.fc_present([(None, None)], live=lambda: True)
    assert not L.fc_present([('/dev/null', 921600)], live=lambda: False)
    assert L.fc_present([('/dev/null', 921600)], live=lambda: True)


def test_pi_without_fc_uploads_prefetched_only(tmp_path, monkeypatch):
    """Pi5 에 FC 가 없으면(UART 는 있어도 트래커가 못 듣는다) 미리 받은 것만 올린다 — 브리지는 안 건드린다."""
    monkeypatch.setattr(L, 'tracker_live', lambda: False)
    d = tmp_path / 'logs'
    d.mkdir()
    (d / '2026-10-13_09_00_00.ulg').write_bytes(b'x' * 10)
    t = FakeT(tmp_path)
    t.fc_present = lambda: L.fc_present([('/dev/null', 921600)])
    assert run(t, tmp_path)['uploaded'] == 1
    assert not [c for c in t.calls if c[0] in ('fc', 'bridge')]


def test_sync_aborts_when_armed_mid_sync(tmp_path):
    t = FakeT(tmp_path)
    armed = [False]
    real = t.fc

    def fc(*a, **k):
        if a[:2] == ('fcfetch.py', 'get'):
            armed[0] = True                   # 받는 중에 시동
            assert k.get('abort') and k['abort']()
            t.calls.append(('fc',) + a)
            return 130, 'aborted'
        return real(*a, **k)
    t.fc = fc
    with pytest.raises(L.SyncError, match='비행 중 — 중단'):
        L.run_sync(t, CONF, tmp_path / 'logs', log=lambda m: None, sleep=lambda s: None, abort=lambda: armed[0])
    assert len([c for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'get')]) == 1     # 다시 받지 않는다
    assert t.bridge_on and t.calls[-1] == ('bridge', 'start')
    assert not [c for c in t.calls if c[0] == 'put']
    assert not (tmp_path / 'logs' / L.BRIDGE_MARKER).exists()
    assert not list((tmp_path / 'logs').glob('*.part'))


def test_sync_aborts_when_fcfetch_sees_fc_armed(tmp_path):
    """브리지를 세운 동안 트래커는 시동을 모른다(abort 는 늘 거짓) — fcfetch 가 FC 하트비트로 본 시동(종료 코드 7)에 멈춘다."""
    t = FakeT(tmp_path)
    real = t.fc

    def fc(*a, **k):
        if a[:2] == ('fcfetch.py', 'get'):
            t.calls.append(('fc',) + a)
            t.fc_armed = True                 # 실제 Transport.fc 가 종료 코드 7 에서 하는 일
            return L.FC_ARMED_RC, 'FC ARMED — 받기 중단'
        return real(*a, **k)
    t.fc = fc
    with pytest.raises(L.SyncError, match='비행 중 — 중단'):
        L.run_sync(t, CONF, tmp_path / 'logs', log=lambda m: None, sleep=lambda s: None, abort=lambda: False)
    assert len([c for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'get')]) == 1
    assert t.bridge_on and t.calls[-1] == ('bridge', 'start')                       # 브리지를 바로 되살린다
    assert not list((tmp_path / 'logs').glob('*.part'))


def test_logsync_armed_while_waiting_for_fc_lock(tmp_path):
    armed = [False]
    t = FakeT(tmp_path)
    s = L.LogSync(armed=lambda: armed[0], transport=t, conf=CONF, local_dir=tmp_path)
    s.fc_lock.acquire()                       # 미리 받기가 돌고 있다
    s.start()
    armed[0] = True
    s.fc_lock.release()
    s.thread.join(10)
    assert s.status()['reason'] == '비행 중 — 중단'
    assert ('bridge', 'stop') not in t.calls


def test_bridge_marker_recovered_on_startup(tmp_path):
    t = FakeT(tmp_path)
    t.bridge_on = False
    (tmp_path / L.BRIDGE_MARKER).write_text('1')          # 앞선 백엔드가 세운 채 죽었다
    L.LogSync(armed=lambda: False, transport=t, conf=CONF, local_dir=tmp_path)
    assert t.bridge_on and not (tmp_path / L.BRIDGE_MARKER).exists()
    t2 = FakeT(tmp_path)
    L.LogSync(armed=lambda: False, transport=t2, conf=CONF, local_dir=tmp_path)
    assert t2.calls == []                                   # 표시가 없으면 손대지 않는다


def test_bridge_marker_written_before_stop(tmp_path):
    t = FakeT(tmp_path)
    seen = []
    real = t.bridge

    def bridge(verb):
        if verb == 'stop':
            seen.append((tmp_path / 'logs' / L.BRIDGE_MARKER).exists())
        return real(verb)
    t.bridge = bridge
    run(t, tmp_path)
    assert seen == [True] and not (tmp_path / 'logs' / L.BRIDGE_MARKER).exists()


def _prefetch_fc(get):
    class P(FakeT):
        free = 1

        def fc(self, *a, **k):
            if a[:2] == ('fcfetch.py', 'get'):
                self.calls.append(('fc',) + a)
                return get(a)
            return FakeT.fc(self, *a, **k)
    return P


def test_prefetch_rc0_without_file_skips_and_continues(tmp_path):
    """fcfetch 는 MAVFTP 오류에도 0 으로 끝난다 — 파일이 없으면 그것만 건너뛴다."""
    def get(a):
        if a[2].endswith('09_00_00.ulg'):
            return 0, 'x  0.00 MB  0초  err=2'
        with open(a[3], 'wb') as f:
            f.truncate(2340000)
        return 0, 'ok err=0'
    t = _prefetch_fc(get)(tmp_path)
    r = L.prefetch(t, tmp_path / 'logs', abort=lambda: False, log=lambda m: None)
    assert r['files'] == 1
    assert sorted(p.name for p in (tmp_path / 'logs').glob('*.ulg')) == ['2026-10-13_08_35_03.ulg']


def test_prefetch_partial_file_deleted_not_renamed(tmp_path):
    def get(a):
        with open(a[3], 'wb') as f:
            f.truncate(1000000)                 # 잘렸다
        return 0, 'ok err=None'
    t = _prefetch_fc(get)(tmp_path)
    assert L.prefetch(t, tmp_path / 'logs', abort=lambda: False, log=lambda m: None)['files'] == 0
    assert list((tmp_path / 'logs').iterdir()) == []


def test_sync_partial_file_not_uploaded(tmp_path):
    t = FakeT(tmp_path)
    t.sizes['09_00_00.ulg'] = 123
    r = run(t, tmp_path)
    assert r['uploaded'] == 0 and not [c for c in t.calls if c[0] == 'put']
    assert len([c for c in t.calls if c[:3] == ('fc', 'fcfetch.py', 'get')]) == 3       # 다시 해 봤다
    assert not list((tmp_path / 'logs').glob('*'))


def test_start_non_syncerror_does_not_stick_running(tmp_path, monkeypatch):
    import subprocess

    def boom(*a, **k):
        raise subprocess.TimeoutExpired('bash', 10)
    monkeypatch.setattr(L, 'read_conf', boom)
    s = L.LogSync(armed=lambda: False, local_dir=tmp_path)
    assert s.start() == {'state': 'error', 'uploaded': 0, 'reason': '오류'}
    assert s.start()['state'] == 'error'


def test_progress_rises_never_falls_and_learns(tmp_path):
    now = [0.0]
    p = L.Progress(tmp_path, clock=lambda: now[0])
    seen = [p.value()]
    now[0] = 10
    seen.append(p.value())
    p('want', bytes=10e6, key='usb')                   # 10 MB — 기본 450 KB/s 면 약 22초 + 마무리
    part = tmp_path / 'x.part'
    p('file', part=part)
    for t, size in ((15, 2e6), (20, 5e6), (25, 8e6)):
        now[0] = t
        part.write_bytes(b'\0' * int(size))
        seen.append(p.value())
    now[0] = 27
    p('got', bytes=10e6)
    p('post', bytes=10e6)
    seen.append(p.value())
    now[0] = 30
    p('put', s=3)
    now[0] = 500                                       # 예상보다 훨씬 늦어도 100 은 안 된다
    seen.append(p.value())
    assert seen == sorted(seen) and seen[0] == 0 and seen[-1] == 99
    assert 0 < seen[2] < seen[4] < 99
    p.learn()
    r = json.loads((tmp_path / L.Progress.RATES).read_text())
    assert r['fetch_bps']['usb'] != 450e3 and r['up_bps'] != 1e6
    assert L.Progress(tmp_path).r == r                 # 다음 회차가 실측을 이어받는다


def test_sync_reports_progress_events(tmp_path):
    ev = []
    t = FakeT(tmp_path)
    L.run_sync(t, CONF, tmp_path / 'logs', log=lambda m: None, sleep=lambda s: None,
               prog=lambda e, **kw: ev.append((e, kw)))
    names = [e for e, _ in ev]
    assert names == ['want', 'file', 'got', 'post', 'put']
    assert ev[0][1]['bytes'] == 5e6 and ev[3][1]['bytes'] == 5000000


def test_recs_follow_flights_and_skip_existing(tmp_path, monkeypatch):
    """랩서버에 남은 로그의 비행 시간대 녹화만, 아직 없는 것만 올린다 (짝 .json 이 있는 것만)."""
    rec = tmp_path / 'rec'
    rec.mkdir()
    s = L.dt.datetime(2026, 11, 10, 7, 29, 22, tzinfo=L.dt.timezone.utc).timestamp()
    for name, t0, t1 in (('a', s + 5, s + 30), ('b', s - 400, s - 300), ('c', s + 20, s + 25), ('d', s + 1, s + 2)):
        (rec / (name + '.mp4')).write_bytes(b'v' * 1000)
        if name != 'd':
            (rec / (name + '.json')).write_text(json.dumps({'t0': t0, 't1': t1}))
    monkeypatch.setattr(L, 'CAM_REC', rec)
    t = FakeT(tmp_path)
    t.rows = [{'flight': '/fs/microsd/log/2026-11-10/07_29_22.ulg', 'duration': 35.6}, {'flight': None}]
    real = t.srv
    t.srv = lambda cmd, **k: (0, 'c.mp4\nc.json\n') if 'camrec' in cmd and 'ls' in cmd else real(cmd, **k)
    ev = []
    L._upload_recs(t, CONF, lambda m: None, lambda e, **kw: ev.append((e, kw)), lambda: False)
    puts = [c for c in t.calls if c[0] == 'put']
    assert puts == [('put', ['a.mp4', 'a.json'], '/srv/data/camrec')]
    assert ev[0] == ('video', {'bytes': 1000 + len((rec / 'a.json').read_bytes())}) and ev[1][0] == 'put'


def test_recs_nothing_without_catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(L, 'CAM_REC', tmp_path)
    t = FakeT(tmp_path)
    L._upload_recs(t, CONF, lambda m: None, lambda e, **kw: None, lambda: False)
    assert not [c for c in t.calls if c[0] in ('put', 'srv')]
