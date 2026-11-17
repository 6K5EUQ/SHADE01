"""미션 API 시험 — 실제 FC·브리지·링크 포트에 붙지 않는다.

가짜 FC: 로컬 UDP 에서 하트비트·MISSION 프로토콜에 답한다 (시동 상태 토글 가능).
기록·커밋은 임시 git 저장소에서만 한다.
"""
import math
import types
import json
import os
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

os.environ.setdefault('MAVLINK20', '1')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mission as M  # noqa: E402
import server as S  # noqa: E402
from pymavlink import mavutil  # noqa: E402

ROOT = M.ROOT

MAV = mavutil.mavlink
# 운용 미션(missions/)은 앱이 올릴 때마다 바뀐다 — 시험은 고정해 둔 사본을 쓴다 (2026-11-06 의 02 이전 판)
PLAN02 = HERE / 'testdata' / '02-hover-test.plan'
PLAN01 = HERE / 'testdata' / '01-square-5pt.plan'


# ── 가짜 FC ─────────────────────────────────────────────────────────────
class _Item:
    def __init__(self, m):
        for k in ('seq', 'frame', 'command', 'current', 'autocontinue', 'param1', 'param2',
                  'param3', 'param4', 'x', 'y', 'z'):
            setattr(self, k, getattr(m, k))


class FakeFC:
    """PX4 VTOL 흉내. 처음 말을 건 주소(또는 reply_to)로 답한다."""

    def __init__(self, bind=('127.0.0.1', 0), reply_to=None, items=None, armed=False,
                 heartbeat=True, autopilot=12, vtype=22, drop_requests=0):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(bind)
        self.port = self.sock.getsockname()[1]
        self.peer = reply_to
        self.fixed_peer = reply_to is not None
        self.mav = MAV.MAVLink(None, srcSystem=1, srcComponent=1)
        self.mav.robust_parsing = True
        self.items = list(items or [])
        self.armed = armed
        self.heartbeat = heartbeat
        self.autopilot, self.vtype = autopilot, vtype
        self.drop_requests = drop_requests   # 처음 n 개의 항목 요청(하행)을 잃는다 — ELRS 흉내
        self.rx_types = []
        self.wake_seen = []
        self._up = None                      # 업로드 중: (count, 받은 항목)
        self.params = {'RTL_RETURN_ALT': 20.0, 'MPC_XY_CRUISE': 3.0}
        self.saved = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _tx(self, msg):
        if self.peer:
            self.sock.sendto(msg.pack(self.mav), self.peer)

    def _hb(self):
        mode = MAV.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED | (
            MAV.MAV_MODE_FLAG_SAFETY_ARMED if self.armed else 0)
        self._tx(self.mav.heartbeat_encode(self.vtype, self.autopilot, mode, 0, 3))

    def _req(self, seq):
        if self.drop_requests > 0:
            self.drop_requests -= 1
            return
        self._tx(self.mav.mission_request_int_encode(250, 190, seq, 0))

    def _handle(self, m):
        t = m.get_type()
        self.rx_types.append(t)
        if t == 'HEARTBEAT':
            self.wake_seen.append((m.get_srcSystem(), m.get_srcComponent(), m.type))
        elif t in ('PARAM_REQUEST_READ', 'PARAM_SET'):
            n = m.param_id.rstrip('\x00') if isinstance(m.param_id, str) else m.param_id.decode().rstrip('\x00')
            if n not in self.params:
                return
            if t == 'PARAM_SET' and not self.armed:
                self.params[n] = m.param_value
            self._tx(self.mav.param_value_encode(n.encode(), self.params[n],
                                                 MAV.MAV_PARAM_TYPE_REAL32, len(self.params), 0))
        elif t == 'COMMAND_LONG' and m.command == MAV.MAV_CMD_PREFLIGHT_STORAGE:
            self.saved += 1
            self._tx(self.mav.command_ack_encode(m.command, MAV.MAV_RESULT_ACCEPTED))
        elif t == 'MISSION_REQUEST_LIST':
            self._tx(self.mav.mission_count_encode(250, 190, len(self.items), 0))
        elif t == 'MISSION_REQUEST_INT':
            if 0 <= m.seq < len(self.items):
                it = self.items[m.seq]
                self._tx(self.mav.mission_item_int_encode(
                    250, 190, m.seq, it.frame, it.command, it.current, it.autocontinue,
                    it.param1, it.param2, it.param3, it.param4, it.x, it.y, it.z, 0))
        elif t == 'MISSION_COUNT':
            if self.armed:
                self._tx(self.mav.mission_ack_encode(250, 190, MAV.MAV_MISSION_DENIED, 0))
                return
            self._up = (m.count, {})
            self._req(0)
        elif t == 'MISSION_ITEM_INT' and self._up:
            n, got = self._up
            got[m.seq] = _Item(m)
            nxt = len(got)
            if nxt < n:
                self._req(nxt)
            else:
                self.items = [got[i] for i in range(n)]
                self._up = None
                self._tx(self.mav.mission_ack_encode(250, 190, MAV.MAV_MISSION_ACCEPTED, 0))

    def _run(self):
        last = 0
        while not self._stop.is_set():
            if self.heartbeat and time.time() - last > 0.3:
                last = time.time()
                self._hb()
            r, _, _ = select.select([self.sock], [], [], 0.05)
            if not r:
                continue
            data, addr = self.sock.recvfrom(4096)
            if not self.fixed_peer:
                self.peer = addr             # 브리지처럼 마지막으로 말을 건 곳에 답한다
            for m in self.mav.parse_buffer(data) or []:
                if m.get_type() != 'BAD_DATA':
                    self._handle(m)

    def close(self):
        self._stop.set()
        self._t.join(1)
        self.sock.close()


def plan_items_to_fc(path):
    """.plan → 가짜 FC 가 들고 있을 항목."""
    class X:
        pass
    out = []
    for i, it in enumerate(json.load(open(path))['mission']['items']):
        x = X()
        p = [0.0 if v is None else v for v in it['params']]
        x.frame, x.command, x.current, x.autocontinue = it['frame'], it['command'], int(i == 0), 1
        x.param1, x.param2, x.param3, x.param4 = p[:4]
        x.x, x.y, x.z = int(round(p[4] * 1e7)), int(round(p[5] * 1e7)), p[6]
        out.append(x)
    return out


API3 = [
    {'seq': 0, 'cmd': 22, 'frame': 3, 'lat': 35.1810871, 'lon': 128.5538216, 'alt': 5.0,
     'params': [0, 0, 0, None]},
    {'seq': 1, 'cmd': 19, 'frame': 3, 'lat': 35.1810871, 'lon': 128.5538216, 'alt': 5.0,
     'params': [5.0, 0, 0, None]},
    {'seq': 2, 'cmd': 21, 'frame': 3, 'lat': 35.1810871, 'lon': 128.5538216, 'alt': 0.0,
     'params': [0, 0, 0, None]},
]


# ── 임시 저장소 ──────────────────────────────────────────────────────────
def git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=str(cwd), capture_output=True, text=True,
                          check=True).stdout.strip()


CHANGELOG = """# FC 변경 기록

## 기록 규칙

| 항목 | 어떻게 |
|---|---|
| 일시 | KST |

## 변경 이력

| 일시 (KST) | PC | 경로 | 대상 | 변경 | 이유 |
|---|---|---|---|---|---|
| 2026-10-13 18:55 | `rim3` | USB | 옛 행 | a → b | 이유 |
"""


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / 'repo'
    (r / 'missions').mkdir(parents=True)
    git(r, 'init', '-q', '-b', 'main')
    git(r, 'config', 'user.email', 't@example.invalid')
    git(r, 'config', 'user.name', 'test')
    (r / 'FC_CHANGELOG.md').write_text(CHANGELOG, encoding='utf-8')
    shutil.copy(PLAN01, r / 'missions' / PLAN01.name)
    shutil.copy(PLAN02, r / 'missions' / PLAN02.name)
    (r / 'missions' / 'README.md').write_text('x\n')
    git(r, 'add', '-A')
    git(r, 'commit', '-q', '-m', 'init')
    # 없는 원격 — push 는 실패한다. 나중에 bare 저장소를 만들면 성공한다.
    git(r, 'remote', 'add', 'origin', str(tmp_path / 'remote.git'))
    git(r, 'config', 'branch.main.remote', 'origin')
    git(r, 'config', 'branch.main.merge', 'refs/heads/main')
    return r


def svc(repo, fc, tmp_path, **kw):
    kw.setdefault('hb_timeout', 2.0)
    kw.setdefault('item_timeout', 0.5)
    return M.MissionService(repo=repo, mav='udpout:127.0.0.1:%d' % fc.port,
                            backup_dir=tmp_path / 'fc-backup', tracker='http://127.0.0.1:9',
                            hostname='testhost', **kw)


@pytest.fixture
def fc():
    f = FakeFC(items=plan_items_to_fc(PLAN02))
    yield f
    f.close()


# ── 다운로드 ─────────────────────────────────────────────────────────────
def test_publish_fc_mission(repo, fc, tmp_path):
    """읽기·올리기가 끝나면 FC 미션을 트래커에 알린다 — 웹 미션 탭이 이것을 그린다."""
    got = []
    s = svc(repo, fc, tmp_path, publish=got.append)
    assert s.get_mission()[0] == 200
    assert [i['cmd'] for i in got[-1]] == [22, 19, 21]
    assert s.upload(API3, None)[0] == 200
    assert len(got) == 2 and [i['cmd'] for i in got[-1]] == [22, 19, 21]
    f = tmp_path / 'fcm.json'
    M.publish_fc_mission(got[-1], f)
    rows = json.loads(f.read_text())['items']
    assert rows[0][2:4] == [0, 22] and abs(rows[0][0] - 35.1810871) < 1e-7
    assert rows[0][4] == got[-1][0]['alt'] and rows[0][5] == got[-1][0]['frame']


def test_download(repo, fc, tmp_path):
    code, d = svc(repo, fc, tmp_path).get_mission()
    assert code == 200 and d['ok'] and d['count'] == 3
    assert [i['cmd'] for i in d['items']] == [22, 19, 21]
    assert d['items'][1]['params'][0] == 5.0
    assert abs(d['items'][0]['lat'] - 35.1810871) < 1e-7
    assert d['link'] == 'direct'
    # 깨우기는 GCS 가 아닌 하트비트, sysid 250 / comp 190
    assert (250, 190, MAV.MAV_TYPE_GENERIC) in fc.wake_seen
    assert all(t != MAV.MAV_TYPE_GCS for _, _, t in fc.wake_seen)


def test_download_link_mode(repo, tmp_path):
    """link 모드: 받기 포트 바인딩, 보내기 포트로 상행 (shadex-link 흉내)."""
    s_in = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s_in.bind(('127.0.0.1', 0))
    port_in = s_in.getsockname()[1]
    s_in.close()
    f = FakeFC(reply_to=('127.0.0.1', port_in), items=plan_items_to_fc(PLAN02))
    try:
        s = M.MissionService(repo=repo, mav='link', link_in=('127.0.0.1', port_in),
                             link_out=('127.0.0.1', f.port), backup_dir=tmp_path / 'b',
                             tracker='http://127.0.0.1:9', hb_timeout=2, item_timeout=0.5)
        code, d = s.get_mission()
        assert code == 200 and d['count'] == 3
        assert d['link'] == 'link'          # 트래커가 없으면 모른다
    finally:
        f.close()


def test_download_retries_lost_items(repo, tmp_path):
    f = FakeFC(items=plan_items_to_fc(PLAN02))
    try:
        # 다운로드에서는 FC 응답이 아니라 우리 요청이 다시 가야 한다 — 하행 손실 흉내로 시험
        orig = f._handle
        drops = {'n': 2}

        def lossy(m):
            if m.get_type() == 'MISSION_REQUEST_INT' and drops['n'] > 0:
                drops['n'] -= 1
                return
            orig(m)
        f._handle = lossy
        code, d = svc(repo, f, tmp_path).get_mission()
        assert code == 200 and d['count'] == 3
    finally:
        f.close()


def test_no_heartbeat(repo, tmp_path):
    f = FakeFC(heartbeat=False)
    try:
        s = svc(repo, f, tmp_path, hb_timeout=1.0)
        assert s.get_mission() == (503, {'ok': False, 'error': 'no heartbeat'})
        code, d = s.upload(API3, '02-hover-test')
        assert code == 503 and d['error'] == 'no heartbeat'
    finally:
        f.close()
    assert git(repo, 'rev-list', '--count', 'HEAD') == '1'


def test_other_fc_rejected(repo, tmp_path):
    f = FakeFC(autopilot=3, vtype=2)        # ArduPilot 쿼드
    try:
        code, d = svc(repo, f, tmp_path).get_mission()
        assert code == 502 and '이 기체 FC 가 아니다' in d['error']
    finally:
        f.close()


# ── 검사 ────────────────────────────────────────────────────────────────
def test_check():
    s = M.MissionService(mav='udpout:127.0.0.1:9')
    assert s.check(API3) == (200, {'ok': True, 'errors': [], 'warnings': []})

    # 2026-11-16 고정익 해제 — 84 는 편집기 명령, 3000 은 편집기 밖이라 거부
    _, d = s.check([dict(API3[0], cmd=84), API3[1], API3[2]])
    assert d['ok'], d

    _, d = s.check([dict(API3[0], cmd=3000)] + API3)
    assert not d['ok'] and any('명령 3000 는 허용 안 됨' in e for e in d['errors'])

    # 선회·호버(19) 반경 p3 — 0·없음은 기본(80), 그 밖에는 80~500 m (2026-11-16)
    _, d = s.check([API3[0], dict(API3[1], cmd=19, params=[30, None, 100, None]), API3[2]])
    assert d['ok'], d
    _, d = s.check([API3[0], dict(API3[1], cmd=19, params=[30, None, 40, None]), API3[2]])
    assert not d['ok'] and any('선회 반경' in e for e in d['errors'])

    _, d = s.check(API3[:2])                  # 착륙 없음
    assert not d['ok'] and any('착륙 항목이 없다' in e for e in d['errors'])

    _, d = s.check([API3[2]] + API3)          # 착륙으로 시작
    assert not d['ok'] and any('착륙으로 시작' in e for e in d['errors'])

    _, d = s.check([dict(API3[0], cmd=20)] + API3[1:])   # RTL — 편집기 허용 밖
    assert not d['ok'] and any('허용 안 됨' in e for e in d['errors'])

    _, d = s.check([dict(API3[0], lat=99)] + API3[1:])
    assert not d['ok'] and any('위경도' in e for e in d['errors'])

    _, d = s.check([])
    assert not d['ok']

    _, d = s.check([dict(API3[1], params=[0, 0, 0, None])] + [API3[2]])
    assert d['ok'] and d['warnings']          # 이륙 아님·체류 0


# ── 업로드 ──────────────────────────────────────────────────────────────
def test_upload_readback_record_commit(repo, fc, tmp_path):
    new = [API3[0], dict(API3[1], params=[8.0, 0, 0, None]), API3[2]]
    s = svc(repo, fc, tmp_path)
    code, d = s.upload(new, '03-hover-8s')
    assert code == 200, d
    assert d['ok'] and d['readback_ok'] and d['diffs'] == []
    assert d['prev_count'] == 3
    assert d['push'] == 'pending' and s.push.pending == 1
    assert len(d['commit']) >= 7
    assert fc.items[1].param1 == 8.0 and fc.items[1].frame == 3
    # p4(yaw) null → NaN (기본)
    assert fc.items[0].param4 != fc.items[0].param4
    # 이전 미션 백업
    bak = Path(d['backup'])
    assert bak.parent == tmp_path / 'fc-backup'
    assert json.loads(bak.read_text())['mission']['items'][1]['params'][0] == 5.0
    # 기록 행: 첫 데이터 행 위
    lines = (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8').split('\n')
    sep = lines.index('|---|---|---|---|---|---|', lines.index('## 변경 이력'))
    row = lines[sep + 1]
    assert row.startswith('| 20') and '`testhost`' in row
    assert '| direct (SHADEX) | 미션 `03-hover-8s` | 3개 → **3개** | SHADEX 업로드, 되읽기 일치 |' in row
    assert lines[sep + 2].startswith('| 2026-10-13 18:55')
    assert lines[:sep - 2] == CHANGELOG.split('\n')[:sep - 2]   # 위쪽 표는 그대로
    # missions/<name>.plan
    saved = json.loads((repo / 'missions' / '03-hover-8s.plan').read_text())
    assert saved['fileType'] == 'Plan' and saved['mission']['items'][1]['params'][0] == 8.0
    # 커밋
    assert git(repo, 'log', '-1', '--format=%s') == 'fc: mission upload 03-hover-8s (SHADEX)'
    assert set(git(repo, 'show', '--name-only', '--format=', 'HEAD').split()) == \
        {'FC_CHANGELOG.md', 'missions/03-hover-8s.plan'}
    assert git(repo, 'rev-parse', '--short', 'HEAD') == d['commit']


def test_upload_unnamed(repo, fc, tmp_path):
    code, d = svc(repo, fc, tmp_path).upload(API3, None)
    assert code == 200 and d['readback_ok']
    row = (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8')
    assert '미션 `이름 없음`' in row
    assert git(repo, 'log', '-1', '--format=%s') == 'fc: mission upload unnamed (SHADEX)'


def test_upload_retries_lost_requests(repo, tmp_path):
    f = FakeFC(items=plan_items_to_fc(PLAN02), drop_requests=2)
    try:
        code, d = svc(repo, f, tmp_path).upload(API3, None)
        assert code == 200 and d['readback_ok'], d
    finally:
        f.close()


def test_upload_yaw_specified_sends_zero(repo, fc, tmp_path):
    code, d = svc(repo, fc, tmp_path, yaw_unspecified=False).upload(API3, None)
    assert code == 200 and d['readback_ok']
    assert fc.items[0].param4 == 0.0


def test_upload_armed_409(repo, tmp_path):
    f = FakeFC(items=plan_items_to_fc(PLAN02), armed=True)
    try:
        code, d = svc(repo, f, tmp_path).upload(API3, '02-hover-test')
        assert code == 409 and d == {'ok': False, 'error': 'armed'}
        assert 'MISSION_COUNT' not in f.rx_types
    finally:
        f.close()
    assert git(repo, 'rev-list', '--count', 'HEAD') == '1'


def test_upload_check_failed(repo, fc, tmp_path):
    code, d = svc(repo, fc, tmp_path).upload([dict(API3[0], cmd=85)], None)
    assert code == 400 and d['errors']
    assert 'MISSION_COUNT' not in fc.rx_types


def test_upload_bad_name(repo, fc, tmp_path):
    code, _ = svc(repo, fc, tmp_path).upload(API3, '../x')
    assert code == 400


# ── 저장 ────────────────────────────────────────────────────────────────
def test_save_numbering(repo, tmp_path):
    s = M.MissionService(repo=repo, mav='udpout:127.0.0.1:9')
    assert s.save_mission('square', API3) == (200, {'ok': True, 'name': '03-square'})
    assert s.save_mission('99-x', API3) == (200, {'ok': True, 'name': '04-x'})
    # 기존 이름이면 덮어쓴다 (번호 안 붙인다)
    assert s.save_mission('02-hover-test', API3) == (200, {'ok': True, 'name': '02-hover-test'})
    code, lst = s.list_missions()
    assert [m['name'] for m in lst] == ['01-square-5pt', '02-hover-test', '03-square', '04-x']
    assert all(m['count'] in (3, 6) for m in lst)
    code, d = s.load_mission('03-square')
    assert code == 200 and [i['cmd'] for i in d['items']] == [22, 19, 21]
    assert d['items'][0]['params'][3] is None and d['items'][0]['frame'] == 3
    assert s.load_mission('nope')[0] == 404
    assert s.save_mission('../evil', API3)[0] == 400
    assert s.save_mission('ok', [{'cmd': 22}])[0] == 400
    # 저장 형식은 기존 .plan 과 같은 키
    a = json.loads((repo / 'missions' / '03-square.plan').read_text())
    b = json.loads(PLAN02.read_text())
    assert list(a) == list(b) and list(a['mission']) == list(b['mission'])
    assert list(a['mission']['items'][0]) == list(b['mission']['items'][0])


def test_load_existing_plan(repo):
    s = M.MissionService(repo=repo, mav='udpout:127.0.0.1:9')
    code, d = s.load_mission('02-hover-test')
    assert code == 200 and d['items'][1] == {
        'seq': 1, 'cmd': 19, 'frame': 6, 'lat': 35.1810871, 'lon': 128.5538216, 'alt': 5.0,
        'params': [5.0, 0.0, 0.0, None]}


# ── 푸시 큐 ─────────────────────────────────────────────────────────────
def test_push_fail_then_retry(repo, fc, tmp_path):
    s = svc(repo, fc, tmp_path, push_interval=0.3)
    code, d = s.upload(API3, None)
    assert code == 200 and d['push'] == 'pending' and s.push.pending == 1
    code, d = s.upload(API3, '03-a')
    assert code == 200, d
    assert d['push'] == 'pending' and s.push.pending == 2
    git(tmp_path, 'init', '-q', '--bare', '-b', 'main', 'remote.git')
    for _ in range(50):
        if s.push.pending == 0:
            break
        time.sleep(0.1)
    assert s.push.pending == 0
    assert git(tmp_path / 'remote.git', 'rev-parse', 'main') == git(repo, 'rev-parse', 'HEAD')
    # 원격이 살아 있으면 바로 done
    code, d = s.upload(API3, '04-b')
    assert d['push'] == 'done' and s.push.pending == 0


# ── HTTP 라우트 ─────────────────────────────────────────────────────────
@pytest.fixture
def http(repo, fc, tmp_path):
    ms = svc(repo, fc, tmp_path)
    ctx = S.Ctx(static=tmp_path, mission=ms)
    srv = S.make_server(ctx, '127.0.0.1', 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield 'http://127.0.0.1:%d' % srv.server_address[1]
    srv.shutdown()


def call(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method='POST' if data else 'GET',
                                 headers={'Content-Type': 'application/json', 'X-SHADEX': '1'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_http_routes(http, fc, repo):
    code, d = call(http + '/api/mission')
    assert code == 200 and d['count'] == 3
    code, d = call(http + '/api/mission/check', {'items': API3})
    assert code == 200 and d['ok']
    code, d = call(http + '/api/mission/check', {'nope': 1})
    assert code == 400
    code, d = call(http + '/api/missions')
    assert code == 200 and [m['name'] for m in d] == ['01-square-5pt', '02-hover-test']
    code, d = call(http + '/api/missions/02-hover-test')
    assert code == 200 and d['name'] == '02-hover-test' and len(d['items']) == 3
    code, d = call(http + '/api/missions/save', {'name': 'new', 'items': API3})
    assert (code, d) == (200, {'ok': True, 'name': '03-new'})
    code, d = call(http + '/api/mission/upload', {'items': API3, 'name': '03-new'})
    assert code == 200 and d['readback_ok'] and d['commit']
    code, d = call(http + '/api/push')
    assert (code, d) == (200, {'pending': 1})
    code, d = call(http + '/api/mission/params')
    assert code == 200 and d['values']['MPC_XY_CRUISE'] == 3.0
    code, d = call(http + '/api/mission/params', {'values': {'MPC_XY_CRUISE': 4.0}})
    assert code == 200 and d['changed'] == ['MPC_XY_CRUISE']
    code, d = call(http + '/api/missions/rename', {'name': '03-new', 'to': 'renamed'})
    assert (code, d) == (200, {'ok': True, 'name': '03-renamed'})
    code, d = call(http + '/api/missions/delete', {'name': '03-renamed'})
    assert (code, d) == (200, {'ok': True})
    fc.armed = True
    time.sleep(0.4)
    code, d = call(http + '/api/mission/upload', {'items': API3, 'name': None})
    assert (code, d) == (409, {'ok': False, 'error': 'armed'})


# ── 속도 항목 · 미션 세팅 · 저장 목록 관리 ─────────────────────────────────
SPEED5 = {'seq': 1, 'cmd': 178, 'frame': 2, 'lat': 0, 'lon': 0, 'alt': 0, 'params': [1, 5.0, -1, 0]}
API_SPD = [API3[0], SPEED5, API3[1], API3[2]]


def test_check_speed_item():
    assert M.ml.check_api(API_SPD) == ([], [])
    bad = dict(SPEED5, frame=3)
    assert any('frame 2' in e for e in M.ml.check_api([API3[0], bad, API3[2]])[0])
    zero = dict(SPEED5, params=[1, 0, -1, 0])
    assert any('속도' in e for e in M.ml.check_api([API3[0], zero, API3[2]])[0])


def test_upload_speed_readback(repo, fc, tmp_path):
    code, d = svc(repo, fc, tmp_path).upload(API_SPD, None)
    assert code == 200 and d['readback_ok']
    assert (fc.items[1].command, fc.items[1].frame, fc.items[1].param2) == (178, 2, 5.0)


def test_params_get_set_record(repo, fc, tmp_path):
    s = svc(repo, fc, tmp_path)
    assert s.get_params() == (200, {'ok': True, 'values': {'RTL_RETURN_ALT': 20.0, 'MPC_XY_CRUISE': 3.0}})
    code, d = s.set_params({'RTL_RETURN_ALT': 30.0, 'MPC_XY_CRUISE': 3.0})
    assert code == 200 and d['readback_ok'] and d['changed'] == ['RTL_RETURN_ALT'] and d['commit']
    assert fc.params['RTL_RETURN_ALT'] == 30.0 and fc.saved == 1
    log = (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8')
    assert '`RTL_RETURN_ALT` | `20` → **`30`** | SHADEX 미션 세팅, 저장·되읽기 일치 |' in log
    assert git(repo, 'log', '-1', '--format=%s') == 'fc: RTL_RETURN_ALT 20 -> 30 (SHADEX)'
    # 같은 값이면 쓰지도 기록하지도 않는다
    code, d = s.set_params({'RTL_RETURN_ALT': 30.0})
    assert code == 200 and d['changed'] == [] and fc.saved == 1


def test_params_rejects(repo, fc, tmp_path):
    s = svc(repo, fc, tmp_path)
    assert s.set_params({'RC_MAP_TRANS_SW': 7})[0] == 400
    assert s.set_params({'MPC_XY_CRUISE': 20})[0] == 400
    fc.armed = True
    time.sleep(0.4)
    assert s.set_params({'RTL_RETURN_ALT': 40.0}) == (409, {'ok': False, 'error': 'armed'})
    assert fc.params['RTL_RETURN_ALT'] == 20.0


def test_delete_rename_info_default_alt(repo):
    s = M.MissionService(repo=repo, mav='link', git=lambda *a, **k: (0, ''))
    lst = s.list_missions()[1]
    one = next(m for m in lst if m['name'] == '01-square-5pt')
    assert one['count'] == 6 and one['alt_max'] == 5.0 and 50 < one['dist'] < 200
    assert s.rename_mission('02-hover-test', 'hover') == (200, {'ok': True, 'name': '02-hover'})
    assert s.rename_mission('02-hover', '01-x')[0] == 200      # 앞 번호는 무시하고 02 를 지킨다
    assert s.rename_mission('02-x', 'square-5pt')[0] == 200
    assert s.rename_mission('01-square-5pt', 'square-5pt') == (409, {'ok': False, 'error': 'exists'})
    assert s.delete_mission('02-square-5pt') == (200, {'ok': True})
    assert s.delete_mission('02-square-5pt')[0] == 404
    assert s.delete_mission('../FC_CHANGELOG')[0] == 400
    assert s.save_mission('alt', API3, 12.5) == (200, {'ok': True, 'name': '02-alt'})
    assert s.load_mission('02-alt')[1]['default_alt'] == 12.5
    assert s.load_mission('01-square-5pt')[1]['default_alt'] is None


# ── mission_push.py 회귀 ────────────────────────────────────────────────
VERIFY_01 = """shadex/backend/testdata/01-square-5pt.plan:
  0  TAKEOFF     (  22)  alt=5.0    35.1810871,128.5538216
  1  WAYPOINT    (  16)  alt=5.0    35.1809392,128.5539346
  2  WAYPOINT    (  16)  alt=5.0    35.1805049,128.5538287
  3  WAYPOINT    (  16)  alt=5.0    35.1805582,128.5535262
  4  WAYPOINT    (  16)  alt=5.0    35.1809775,128.5536296
  5  LAND        (  21)  alt=0.0    35.1810927,128.5537881
검사:
  이륙 있음 / 착륙 있음 / 항목 6개
  ✅ 통과
"""
VERIFY_02 = """shadex/backend/testdata/02-hover-test.plan:
  0  TAKEOFF     (  22)  alt=5.0    35.1810871,128.5538216
  1  LOITER_TIME (  19)  alt=5.0    35.1810871,128.5538216  체류 5s
  2  LAND        (  21)  alt=0.0    35.1810871,128.5538216
검사:
  이륙 있음 / 착륙 있음 / 항목 3개
  ✅ 통과
"""


@pytest.mark.parametrize('plan,want', [('shadex/backend/testdata/01-square-5pt.plan', VERIFY_01),
                                       ('shadex/backend/testdata/02-hover-test.plan', VERIFY_02)])
def test_mission_push_verify_unchanged(plan, want):
    p = subprocess.run([sys.executable, 'tools/fc/mission_push.py', 'verify', '--new', plan],
                       cwd=str(ROOT), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0 and p.stdout == want and p.stderr == ''


def test_mission_push_verify_failures(tmp_path):
    """실패 출력도 예전 형식: 🔴 착륙으로 시작, exit 1."""
    d = json.loads(PLAN02.read_text())
    d['mission']['items'][0]['command'] = 21
    d['mission']['items'] = d['mission']['items'][:2]
    f = tmp_path / 'bad.plan'
    f.write_text(json.dumps(d))
    p = subprocess.run([sys.executable, str(ROOT / 'tools/fc/mission_push.py'), 'verify',
                        '--new', str(f)], capture_output=True, text=True, timeout=60)
    assert p.returncode == 1
    assert '  🔴 미션이 착륙으로 시작한다\n' in p.stdout
    assert '  이륙 없음 / 착륙 있음 / 항목 2개\n' in p.stdout
    assert p.stderr.strip() == '🔴 검사 실패 — 올리지 마라'


# ── 응답 손실 · 커밋 범위 (2026-11-08 감사) ────────────────────────────────
def _drop_final_ack(f):
    """업로드는 받아들이되 마지막 MISSION_ACK 를 잃는다 (ELRS 하행 손실)."""
    tx = f._tx

    def lossy(msg):
        if msg.get_type() == 'MISSION_ACK' and msg.type == MAV.MAV_MISSION_ACCEPTED:
            return
        tx(msg)
    f._tx = lossy


def test_upload_lost_final_ack_readback_success(repo, fc, tmp_path):
    _drop_final_ack(fc)
    new = [API3[0], dict(API3[1], params=[8.0, 0, 0, None]), API3[2]]
    code, d = svc(repo, fc, tmp_path, retries=1).upload(new, '03-ack-lost')
    assert code == 200 and d['ok'] and d['readback_ok'], d
    assert fc.items[1].param1 == 8.0
    assert git(repo, 'log', '-1', '--format=%s') == 'fc: mission upload 03-ack-lost (SHADEX)'
    assert '되읽기 일치' in (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8')


def test_upload_lost_ack_and_readback_unverified(repo, fc, tmp_path):
    _drop_final_ack(fc)
    handle = fc._handle

    def no_list(m):                       # 올린 뒤의 되읽기도 안 된다
        if m.get_type() == 'MISSION_REQUEST_LIST' and 'MISSION_COUNT' in fc.rx_types:
            return
        handle(m)
    fc._handle = no_list
    code, d = svc(repo, fc, tmp_path, retries=1).upload(API3, None)
    assert code == 502 and not d['ok'] and d['unverified'] and '들어갔을 수 있다' in d['note']
    assert d['commit']                                      # 시도는 기록한다
    log = (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8')
    assert '미확인' in log
    assert git(repo, 'log', '-1', '--format=%s') == 'fc: mission upload unnamed (SHADEX) - unverified'


def test_upload_rejected_keeps_old_no_record(repo, fc, tmp_path):
    handle = fc._handle

    def deny(m):
        if m.get_type() == 'MISSION_COUNT':
            fc.rx_types.append('MISSION_COUNT')
            return fc._tx(fc.mav.mission_ack_encode(250, 190, MAV.MAV_MISSION_ERROR, 0))
        handle(m)
    fc._handle = deny
    # FC 에 이미 같은 미션(PLAN02)이 있으면 거부돼도 「이미 올라가 있음」으로 본다 — 다른 미션을 올린다
    other = [API3[0], dict(API3[1], alt=7.0), API3[2]]
    code, d = svc(repo, fc, tmp_path).upload(other, None)
    assert code == 502 and 'unverified' not in d and 'ACK' in d['error']
    assert git(repo, 'rev-list', '--count', 'HEAD') == '1'


def test_set_param_lost_echo_verified_by_read(repo, fc, tmp_path):
    tx = fc._tx
    handle = fc._handle
    state = {'set': False}

    def h(m):
        state['set'] = m.get_type() == 'PARAM_SET'
        handle(m)

    def lossy(msg):                        # PARAM_SET 에 대한 응답만 잃는다 — 값은 들어갔다
        if msg.get_type() == 'PARAM_VALUE' and state['set']:
            return
        tx(msg)
    fc._handle, fc._tx = h, lossy
    code, d = svc(repo, fc, tmp_path, retries=1).set_params({'RTL_RETURN_ALT': 30.0})
    assert code == 200 and d['changed'] == ['RTL_RETURN_ALT'] and d['readback_ok'] and d['commit'], d
    assert fc.params['RTL_RETURN_ALT'] == 30.0
    assert '`RTL_RETURN_ALT` | `20` → **`30`**' in (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8')


def test_commit_only_own_paths(repo, fc, tmp_path):
    (repo / 'other.txt').write_text('staged by someone else\n')
    git(repo, 'add', 'other.txt')
    (repo / 'missions' / 'README.md').write_text('edited\n')
    git(repo, 'add', 'missions/README.md')
    code, d = svc(repo, fc, tmp_path).upload(API3, '03-own')
    assert code == 200 and d['commit']
    assert set(git(repo, 'show', '--name-only', '--format=', 'HEAD').split()) == \
        {'FC_CHANGELOG.md', 'missions/03-own.plan'}
    assert set(git(repo, 'diff', '--cached', '--name-only').split()) == {'other.txt', 'missions/README.md'}


class _PitotMsg:
    def __init__(self, typ, **kw):
        self._t = typ
        self.__dict__.update(kw)

    def get_type(self):
        return self._t


class _PitotM:
    """STATUSTEXT 를 차례로 돌려주는 가짜 연결 — FC 없이 절차만 본다."""
    target_system = target_component = 1

    def __init__(self):
        self.sent, self.closed = [], False
        self.mav = self

    def command_long_send(self, *a):
        self.sent.append(a)

    def close(self):
        self.closed = True


def _pitot(monkeypatch, repo, tmp_path, texts, reads, armed=False):
    """reads: read_param 이 차례로 낼 값. 끝나면 (서비스, 연결, set_param 호출)."""
    m, msgs, reads, sets = _PitotM(), [_PitotMsg('STATUSTEXT', text=t) for t in texts], list(reads), []
    svc_ = M.MissionService(repo=repo, mav='link', backup_dir=tmp_path / 'b', tracker='http://127.0.0.1:9',
                            hostname='testhost', item_timeout=0.1, retries=0)
    monkeypatch.setattr(svc_, '_open', lambda: (m, object()))
    monkeypatch.setattr(M.ml, 'is_armed', lambda hb: armed)
    monkeypatch.setattr(M.ml, 'last_fc_heartbeat', lambda m: None)
    monkeypatch.setattr(M.ml, 'read_param', lambda *a: reads.pop(0))
    monkeypatch.setattr(M.ml, 'set_param', lambda m, n, v, *a: sets.append((n, v)) or v)
    monkeypatch.setattr(M.ml, 'save_params', lambda *a: sets.append('save'))
    monkeypatch.setattr(M.ml, '_recv', lambda *a: msgs.pop(0) if msgs else None)
    monkeypatch.setattr(M, 'PITOT_START_S', 0.3)
    monkeypatch.setattr(M, 'PITOT_TIMEOUT', 0.5)
    assert svc_.pitot_start()[0] == 200
    t0 = time.time()
    while svc_.pitot_state()[1]['state'] not in ('done', 'failed') and time.time() - t0 < 5:
        time.sleep(0.02)
    assert svc_._op.acquire(timeout=2)
    svc_._op.release()
    return svc_, m, sets


def test_pitot_done_records_without_commit(repo, tmp_path, monkeypatch):
    log0 = subprocess.run(['git', 'log', '--oneline'], cwd=repo, capture_output=True, text=True).stdout
    s, m, sets = _pitot(monkeypatch, repo, tmp_path, ['[cal] calibration started: 2 airspeed', '[cal] progress <40>',
                                                     '[cal] Blow into front of pitot without touching',
                                                     '[cal] Create air pressure! (got 23, wanted: 50 Pa)',
                                                     '[cal] calibration done: airspeed'], [-3.0643, -1.92])
    st = s.pitot_state()[1]
    assert (st['state'], st['prev'], st['new'], st['progress'], st['pressure']) == ('done', -3.0643, -1.92, 40, 23)
    assert m.sent[0][2] == 241 and m.sent[0][9] == 2 and m.closed and not sets      # param6=2, 되돌리지 않는다
    text = (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8')
    assert '`SENS_DPRES_OFF` | `-3.0643` → **`-1.92`** | 피토 보정' in text
    assert subprocess.run(['git', 'log', '--oneline'], cwd=repo, capture_output=True, text=True).stdout == log0


def test_pitot_failure_restores(repo, tmp_path, monkeypatch):
    before = (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8')
    s, m, sets = _pitot(monkeypatch, repo, tmp_path, ['[cal] calibration started: 2 airspeed',
                                                     '[cal] calibration failed: airspeed'], [-3.0643, 0.0, -3.0643])
    st = s.pitot_state()[1]
    assert (st['state'], st['restored'], sets) == ('failed', True, [('SENS_DPRES_OFF', -3.0643), 'save'])
    assert (repo / 'FC_CHANGELOG.md').read_text(encoding='utf-8') == before


def test_pitot_no_response_touches_nothing(repo, tmp_path, monkeypatch):
    s, m, sets = _pitot(monkeypatch, repo, tmp_path, [], [-3.0643])
    assert (s.pitot_state()[1]['state'], s.pitot_state()[1]['restored'], sets) == ('failed', True, [])


def test_pitot_refused_when_armed(repo, tmp_path, monkeypatch):
    s, m, sets = _pitot(monkeypatch, repo, tmp_path, [], [], armed=True)
    assert (s.pitot_state()[1]['error'], m.sent, sets) == ('armed', [], [])



def test_upload_loiter_yaw_always_unspecified(repo, fc, tmp_path):
    # FC 에서 읽어 온 LOITER_TIME 은 p4 가 0 이다(PX4 가 loiter_exit_xtrack 을 돌려준다). 0 을 그대로 올리면
    # PX4 는 「북쪽을 봐라」로 읽는다 — 2026-11-17 16:12 미션. 업로드는 늘 NaN 으로 보낸다.
    from_fc = [dict(API3[0]), dict(API3[1], params=[5.0, 0, 0, 0.0]), dict(API3[2])]
    code, d = svc(repo, fc, tmp_path).upload(from_fc, None)
    assert code == 200 and d['readback_ok'], d
    assert math.isnan(fc.items[1].param4) and fc.items[1].param1 == 5.0


def test_readback_relative_frames_3_and_6_are_same():
    # 앱이 새 점을 frame 3 으로 만들고 PX4 는 되읽을 때 6 으로 답한다 — 같은 상대고도라 불일치가 아니다
    plan = M.ml.api_to_plan_items(API3)
    back = [types.SimpleNamespace(command=p['command'], frame=6, param1=float(p['params'][0] or 0),
                                  param2=0.0, x=int(round(p['params'][4] * 1e7)), y=int(round(p['params'][5] * 1e7)),
                                  z=float(p['params'][6])) for p in plan]
    assert M.ml.compare_diffs(plan, back) == []
    back[0].frame = 0   # 절대고도로 돌아오면 여전히 잡는다
    assert M.ml.compare_diffs(plan, back) == ['0번 frame: 보낸 rel ≠ 받은 0']
