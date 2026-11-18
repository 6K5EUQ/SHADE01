"""shadex_link 시험 — 실제 FC·백팩·네트워크 없이 로컬 UDP 소켓으로 흉내 낸다.

    .venv/bin/python -m unittest discover -s shadex/link -v

🔴 14550·14551 을 바인딩하지 않는다 (실제 브리지·트래커 자리). 포트는 전부 커널이 주는 빈 포트다.
"""

import json
import os
import socket
import sys
import threading
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.environ.get('SHADE01_ROOT') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'), 'web', 'live'))

import shadex_link as sl                                    # noqa: E402

MAV = sl.MAV


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def udp(port=0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(('127.0.0.1', port))
    s.settimeout(0.05)
    return s


class Enc:
    """MAVLink 프레임을 바이트로 만든다."""

    def __init__(self, sysid=1, compid=1):
        self.buf = []
        out = self

        class _W:
            def write(self, b):
                out.buf.append(bytes(b))

        self.mav = MAV.MAVLink(_W(), srcSystem=sysid, srcComponent=compid)

    def __getattr__(self, name):
        fn = getattr(self.mav, name + '_send')

        def call(*a):
            self.buf.clear()
            fn(*a)
            return b''.join(self.buf)
        return call


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Rig(unittest.TestCase):
    """가짜 브리지·백팩·소비자·클라이언트를 세운 서비스 한 벌."""

    wake = 'heartbeat-generic'

    def setUp(self):
        self.clock = Clock()
        self.bridge = udp()
        self.backpack = udp()                    # 백팩의 listen 포트
        self.tracker, self.app, self.qgc = udp(), udp(), udp()
        self.elrs_port = free_port()             # 서비스가 백팩 쪽으로 바인딩할 send 포트
        self.ap = {'addr': '10.0.0.100'}         # AP 감지 흉내 — 실제 네트워크는 안 본다

        self.usb = sl.UdpOutLink('USB', self.bridge.getsockname(), bind=('127.0.0.1', 0))
        self.elrs = sl.ElrsLink(
            host='127.0.0.1',
            addr_fn=lambda: self.ap['addr'],
            ports_fn=lambda: (self.backpack.getsockname()[1], self.elrs_port),
            bind_ip='127.0.0.1')
        self.elrs.watch()
        self.app_in = ('127.0.0.1', free_port())
        self.qgc_in = ('127.0.0.1', free_port())
        self.svc = sl.Service(
            [self.usb, self.elrs],
            {'tracker': self.tracker.getsockname(), 'app': self.app.getsockname(),
             'qgc': self.qgc.getsockname()},
            {'app': self.app_in, 'qgc': self.qgc_in},
            wake=sl.wake_packet(self.wake), clock=self.clock)
        self.svc.step(0.01)                      # 링크 열기 + 첫 깨우기
        self.cli_app, self.cli_qgc = udp(), udp()
        self.fc = Enc(1, 1)
        self.gcs_app = Enc(255, 190)
        self.gcs_qgc = Enc(255, 191)
        self.alive('USB', 'ELRS')                # 두 링크 모두 「살아 있음」 으로 시작

    def alive(self, *kinds):
        """FC 하트비트를 그 링크로 내려보내 「살아 있음」 으로 만든다. 소비자 쪽은 비운다."""
        pkt = self.fc.heartbeat(22, MAV.MAV_AUTOPILOT_PX4, 0, 0, 3)
        for k in kinds:
            if k == 'USB':
                self.bridge.sendto(pkt, self.usb.sock.getsockname())
            else:
                self.backpack.sendto(pkt, self.elrs_addr())
        self.pump()
        for s in (self.tracker, self.app, self.qgc):
            self.drain(s)

    def tearDown(self):
        self.svc.close()
        for s in (self.bridge, self.backpack, self.tracker, self.app, self.qgc,
                  self.cli_app, self.cli_qgc):
            s.close()

    def pump(self, n=5):
        for _ in range(n):
            self.svc.step(0.02)

    def drain(self, sock, skip_wake=True):
        """받은 datagram 전부. 깨우기 패킷은 뺀다."""
        got = []
        while True:
            try:
                d, a = sock.recvfrom(4096)
            except (socket.timeout, BlockingIOError):
                return got
            if skip_wake and d == self.svc.wake:
                continue
            got.append((d, a))

    def elrs_addr(self):
        return ('127.0.0.1', self.elrs_port)

    def up(self, cli, dst, data):
        cli.sendto(data, dst)
        self.pump()


class TestDistribution(Rig):

    def test_elrs_downlink_goes_to_tracker_app_qgc(self):
        pkt = self.fc.heartbeat(22, MAV.MAV_AUTOPILOT_PX4, 0, 0, 3)
        self.backpack.sendto(pkt, self.elrs_addr())
        self.pump()
        for s in (self.tracker, self.app, self.qgc):
            self.assertEqual([d for d, _ in self.drain(s)], [pkt])

    def test_usb_downlink_goes_to_app_qgc_not_tracker(self):
        pkt = self.fc.heartbeat(22, MAV.MAV_AUTOPILOT_PX4, 0, 0, 3)
        self.bridge.sendto(pkt, self.usb.sock.getsockname())
        self.pump()
        self.assertEqual(self.drain(self.tracker), [])
        for s in (self.app, self.qgc):
            self.assertEqual([d for d, _ in self.drain(s)], [pkt])

    def test_downlink_comes_from_client_port(self):
        # QGC 가 14571 을 피어로 배우도록 하행은 상행 소켓에서 나간다
        pkt = self.fc.heartbeat(0, 0, 0, 0, 0)
        self.bridge.sendto(pkt, self.usb.sock.getsockname())
        self.pump()
        self.assertEqual(self.drain(self.qgc)[0][1][1], self.qgc_in[1])
        self.assertEqual(self.drain(self.app), [(pkt, self.app_in)])

    def test_stranger_on_link_is_ignored(self):
        other = udp()
        try:
            other.sendto(b'xx', self.usb.sock.getsockname())
            self.pump()
            self.assertEqual(self.drain(self.app), [])
        finally:
            other.close()

    def test_heartbeat_uplink_goes_to_both_links(self):
        hb = self.gcs_app.heartbeat(MAV.MAV_TYPE_GCS, MAV.MAV_AUTOPILOT_INVALID, 0, 0, 0)
        self.up(self.cli_app, self.app_in, hb)
        self.assertEqual([d for d, _ in self.drain(self.bridge)], [hb])
        self.assertEqual([d for d, _ in self.drain(self.backpack)], [hb])

        hb2 = self.gcs_qgc.heartbeat(MAV.MAV_TYPE_GCS, MAV.MAV_AUTOPILOT_INVALID, 0, 0, 0)
        self.up(self.cli_qgc, self.qgc_in, hb2)
        self.assertEqual([d for d, _ in self.drain(self.bridge)], [hb2])
        self.assertEqual([d for d, _ in self.drain(self.backpack)], [hb2])

    def test_non_mavlink_uplink_passes(self):
        self.up(self.cli_app, self.app_in, b'\x00hello')
        self.assertEqual(b''.join(d for d, _ in self.drain(self.bridge)), b'\x00hello')

    def test_elrs_disappears_and_returns(self):
        self.ap['addr'] = None
        self.elrs.watch()
        self.pump(1)
        self.assertFalse(self.elrs.active)
        hb = self.gcs_app.heartbeat(MAV.MAV_TYPE_GCS, 8, 0, 0, 0)
        self.up(self.cli_app, self.app_in, hb)
        self.assertEqual([d for d, _ in self.drain(self.bridge)], [hb])
        self.assertEqual(self.drain(self.backpack), [])

        self.ap['addr'] = '10.0.0.101'
        self.elrs.watch()
        self.pump(1)
        self.assertTrue(self.elrs.active)
        pkt = self.fc.heartbeat(0, 0, 0, 0, 0)
        self.backpack.sendto(pkt, self.elrs_addr())
        self.pump()
        self.assertEqual([d for d, _ in self.drain(self.tracker)], [pkt])


def types(datagrams):
    p = sl._parser()
    return [m.get_type() if m is not None else raw
            for d, _ in datagrams for m, raw in sl.frames(p, d)]


class TestSelect(Rig):

    def test_auto_prefers_usb_for_commands(self):
        self.assertEqual(self.svc.state()['active'], 'USB')
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_list(1, 1))
        self.assertEqual(types(self.drain(self.bridge)), ['MISSION_REQUEST_LIST'])
        self.assertEqual(self.drain(self.backpack), [])

    def test_mixed_datagram_split(self):
        hb = self.gcs_app.heartbeat(MAV.MAV_TYPE_GCS, 8, 0, 0, 0)
        req = self.gcs_app.mission_request_list(1, 1)
        self.up(self.cli_app, self.app_in, hb + req)
        self.assertEqual([d for d, _ in self.drain(self.bridge)], [hb + req])   # 순서 그대로
        self.assertEqual([d for d, _ in self.drain(self.backpack)], [hb])

    def test_auto_falls_back_to_elrs_when_usb_silent(self):
        self.clock.t += sl.ALIVE_SEC + 0.5
        self.alive('ELRS')
        st = self.svc.state()
        self.assertEqual(st['active'], 'ELRS')
        self.assertFalse(st['links']['USB']['up'])
        self.assertTrue(st['links']['ELRS']['up'])
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_list(1, 1))
        self.assertEqual(types(self.drain(self.backpack)), ['MISSION_REQUEST_LIST'])
        self.assertEqual(self.drain(self.bridge), [])
        # USB 가 돌아오면 다시 USB
        self.alive('USB')
        self.assertEqual(self.svc.state()['active'], 'USB')

    def test_pinned_elrs_while_both_alive(self):
        self.svc.select('ELRS')
        self.up(self.cli_qgc, self.qgc_in, self.gcs_qgc.mission_request_list(1, 1))
        self.assertEqual(types(self.drain(self.backpack)), ['MISSION_REQUEST_LIST'])
        self.assertEqual(self.drain(self.bridge), [])

    def test_pinned_dead_link_drops_commands(self):
        self.svc.select('USB')
        self.clock.t += sl.ALIVE_SEC + 0.5
        self.alive('ELRS')
        st = self.svc.state()
        self.assertEqual((st['mode'], st['active']), ('USB', None))
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_list(1, 1) + b'\x00x')
        self.assertEqual(self.drain(self.bridge), [])
        self.assertEqual(self.drain(self.backpack), [])         # ELRS 로 몰래 우회하지 않는다
        self.assertEqual(self.svc.stats['nolink'], 2)
        self.assertFalse(self.svc.lock.held())                  # 안 나간 프레임은 잠금을 안 잡는다
        # 하트비트는 그래도 양쪽으로 (USB 소켓은 열려 있다)
        hb = self.gcs_app.heartbeat(MAV.MAV_TYPE_GCS, 8, 0, 0, 0)
        self.up(self.cli_app, self.app_in, hb)
        self.assertEqual([d for d, _ in self.drain(self.bridge)], [hb])
        self.assertEqual([d for d, _ in self.drain(self.backpack)], [hb])

    def test_rtl_goes_out_with_no_downlink(self):
        # 하행이 끊겨 선택 링크가 없어도 RTL 은 활성 링크 전부로 나간다
        self.clock.t += sl.ALIVE_SEC + 0.5
        self.assertIsNone(self.svc.state()['active'])
        rtl = self.gcs_app.command_long(1, 1, MAV.MAV_CMD_NAV_RETURN_TO_LAUNCH, 0, 0, 0, 0, 0, 0, 0, 0)
        self.up(self.cli_app, self.app_in, rtl)
        self.assertEqual([d for d, _ in self.drain(self.bridge)], [rtl])
        self.assertEqual([d for d, _ in self.drain(self.backpack)], [rtl])

    def test_elrs_gone_is_not_up(self):
        self.ap['addr'] = None
        self.elrs.watch()
        self.pump(1)
        st = self.svc.state()
        self.assertEqual(st['links']['ELRS'], {'up': False, 'open': False, 'age': None})
        self.assertEqual(st['active'], 'USB')

    def test_pinned_dead_5s_falls_back_then_returns(self):
        self.svc.select('USB')
        self.clock.t += sl.FALLBACK_SEC + 0.5
        self.alive('ELRS')
        st = self.svc.state()
        self.assertEqual((st['mode'], st['active'], st['fallback']), ('USB', 'ELRS', True))
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_list(1, 1))
        self.assertEqual(types(self.drain(self.backpack)), ['MISSION_REQUEST_LIST'])
        self.assertEqual(self.drain(self.bridge), [])
        self.alive('USB')                                        # 고정한 USB 가 살아나면 되돌아온다
        st = self.svc.state()
        self.assertEqual((st['mode'], st['active'], st['fallback']), ('USB', 'USB', False))

    def test_state_shape_and_bad_mode(self):
        self.clock.t += 1.25
        st = self.svc.state()
        self.assertEqual(st, {'mode': 'auto', 'active': 'USB', 'fallback': False,
                              'links': {'USB': {'up': True, 'open': True, 'age': 1.2},
                                        'ELRS': {'up': True, 'open': True, 'age': 1.2}}})
        for bad in ('usb', 'Pi', None, ''):
            with self.assertRaises(ValueError):
                self.svc.select(bad)
        self.assertEqual(self.svc.mode, 'auto')


class TestControlHttp(Rig):

    def setUp(self):
        super().setUp()
        self.ctl = sl.make_ctl_server(self.svc, ('127.0.0.1', 0))
        threading.Thread(target=self.ctl.serve_forever, daemon=True).start()
        self.base = 'http://127.0.0.1:%d' % self.ctl.server_address[1]

    def tearDown(self):
        self.ctl.shutdown()
        self.ctl.server_close()
        super().tearDown()

    def req(self, path, body=None, headers=None):
        if headers is None:
            headers = {'Content-Type': 'application/json', 'X-SHADEX': '1'}
        r = urllib.request.Request(self.base + path, data=body, headers=headers,
                                   method='POST' if body is not None else 'GET')
        try:
            with urllib.request.urlopen(r, timeout=3) as f:
                return f.status, json.loads(f.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_post_guard(self):
        # 백엔드 말고 브라우저(남의 페이지)가 보내는 쓰기는 거부한다
        for h in ({'Content-Type': 'application/json', 'Origin': 'https://evil.example'},
                  {'Content-Type': 'text/plain', 'Origin': 'null'},
                  {'Content-Type': 'application/json', 'Host': 'evil.example:4590'}):
            self.assertEqual(self.req('/select', b'{"mode":"ELRS"}', h)[0], 403)
        # 헤더 없이 보내는 옛 백엔드 사본은 그대로 된다
        self.assertEqual(self.req('/select', b'{"mode":"auto"}', {'Content-Type': 'application/json'})[0], 200)

    def test_state_and_select(self):
        code, d = self.req('/state')
        self.assertEqual((code, d['mode'], d['active']), (200, 'auto', 'USB'))
        code, d = self.req('/select', b'{"mode":"ELRS"}')
        self.assertEqual((code, d['mode'], d['active']), (200, 'ELRS', 'ELRS'))
        self.assertEqual(self.svc.mode, 'ELRS')
        for bad in (b'{"mode":"x"}', b'{}', b'nope', b'[1]'):
            self.assertEqual(self.req('/select', bad)[0], 400)
        self.assertEqual(self.svc.mode, 'ELRS')
        self.assertEqual(self.req('/nope')[0], 404)
        self.assertEqual(self.req('/state', b'{}')[0], 404)


class TestWake(Rig):

    def test_wake_sent_on_both_links_and_not_gcs(self):
        self.clock.t += 2
        self.pump(1)
        for s in (self.bridge, self.backpack):
            got = [d for d, _ in self.drain(s, skip_wake=False)]
            self.assertTrue(got, 'wake not received')
            p = sl._parser()
            msgs = [m for d in got for m, _ in sl.frames(p, d)]
            self.assertTrue(msgs)
            for m in msgs:
                self.assertEqual(m.get_type(), 'HEARTBEAT')
                self.assertNotEqual(m.type, MAV.MAV_TYPE_GCS)
                self.assertEqual(m.type, MAV.MAV_TYPE_GENERIC)
                self.assertEqual(m.autopilot, MAV.MAV_AUTOPILOT_INVALID)
                self.assertEqual((m.get_srcSystem(), m.get_srcComponent()), (250, 191))

    def test_wake_rate_is_1hz(self):
        self.drain(self.bridge, skip_wake=False)
        self.pump(5)                              # 시계가 안 움직이면 더 안 보낸다
        self.assertEqual(self.drain(self.bridge, skip_wake=False), [])
        self.clock.t += 1.0
        self.pump(1)
        self.assertEqual(len(self.drain(self.bridge, skip_wake=False)), 1)

    def test_raw_and_off(self):
        self.assertEqual(sl.wake_packet('raw'), b'\x00')
        self.assertEqual([m for m, _ in sl.frames(sl._parser(), b'\x00')], [None])
        self.assertIsNone(sl.wake_packet('off'))
        with self.assertRaises(ValueError):
            sl.wake_packet('gcs')


class TestWakeOff(Rig):
    wake = 'off'

    def test_nothing_sent(self):
        self.clock.t += 5
        self.pump(2)
        self.assertEqual(self.drain(self.bridge, skip_wake=False), [])
        self.assertEqual(self.drain(self.backpack, skip_wake=False), [])


class TestMissionLock(Rig):

    def bridge_mission(self):
        p = sl._parser()
        return [m.get_type() for d, _ in self.drain(self.bridge)
                for m, _ in sl.frames(p, d) if m is not None]

    def test_lock_blocks_other_client_until_fc_ack(self):
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_list(1, 1))
        self.assertEqual(self.bridge_mission(), ['MISSION_REQUEST_LIST'])

        self.up(self.cli_qgc, self.qgc_in, self.gcs_qgc.mission_count(1, 1, 3))
        self.assertEqual(self.bridge_mission(), [])
        self.assertEqual(self.svc.stats['dropped'], 1)

        # 미션이 아닌 프레임은 잠금 중에도 통과한다 (QGC 하트비트)
        hb = self.gcs_qgc.heartbeat(MAV.MAV_TYPE_GCS, 8, 0, 0, 0)
        self.up(self.cli_qgc, self.qgc_in, hb)
        self.assertEqual(self.bridge_mission(), ['HEARTBEAT'])

        # 한 datagram 에 섞여 와도 미션 프레임만 빠진다
        mixed = self.gcs_qgc.mission_request_list(1, 1) + self.gcs_qgc.heartbeat(6, 8, 0, 0, 0)
        self.up(self.cli_qgc, self.qgc_in, mixed)
        self.assertEqual(self.bridge_mission(), ['HEARTBEAT'])

        # 잠금을 쥔 쪽은 계속 통과
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_int(1, 1, 0))
        self.assertEqual(self.bridge_mission(), ['MISSION_REQUEST_INT'])

        # FC 의 MISSION_ACK (ELRS 쪽에서 와도 된다) → 해제
        self.backpack.sendto(self.fc.mission_ack(255, 191, 0), self.elrs_addr())
        self.pump()
        self.assertFalse(self.svc.lock.held())
        self.up(self.cli_qgc, self.qgc_in, self.gcs_qgc.mission_count(1, 1, 3))
        self.assertEqual(self.bridge_mission(), ['MISSION_COUNT'])
        self.assertEqual(self.svc.lock.owner, 'qgc')

    def test_lock_released_after_timeout(self):
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_list(1, 1))
        self.clock.t += 9.0
        self.up(self.cli_qgc, self.qgc_in, self.gcs_qgc.mission_count(1, 1, 3))
        self.assertTrue(self.svc.lock.held())
        self.drain(self.bridge)
        self.clock.t += 1.5                       # 마지막 미션 프레임 뒤 10초 넘음
        self.alive('USB')                         # 시계를 10초 넘게 돌렸으니 링크도 다시 살린다
        self.up(self.cli_qgc, self.qgc_in, self.gcs_qgc.mission_count(1, 1, 3))
        self.assertEqual(self.bridge_mission(), ['MISSION_COUNT'])
        self.assertEqual(self.svc.lock.owner, 'qgc')

    def test_holder_ack_releases_download(self):
        # 다운로드는 FC 가 ACK 를 안 보낸다 — 받는 쪽(잠금을 쥔 클라이언트)이 보낸다
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_request_list(1, 1))
        self.up(self.cli_app, self.app_in, self.gcs_app.mission_ack(1, 1, 0))
        self.assertFalse(self.svc.lock.held())
        self.drain(self.bridge)
        self.up(self.cli_qgc, self.qgc_in, self.gcs_qgc.mission_request_list(1, 1))
        self.assertEqual(self.bridge_mission(), ['MISSION_REQUEST_LIST'])

    def test_other_mission_frames_without_lock_pass(self):
        self.up(self.cli_qgc, self.qgc_in, self.gcs_qgc.mission_set_current(1, 1, 0))
        self.assertEqual(self.bridge_mission(), ['MISSION_SET_CURRENT'])
        self.assertFalse(self.svc.lock.held())


class TestMavLive(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import mav_live
        cls.ml = mav_live

    def test_link_kind_port_rule(self):
        k = self.ml._link_kind
        self.assertEqual(k(('127.0.0.1', 40000), 14552), 'ELRS')
        self.assertEqual(k(('127.0.0.1', 14550), 14551), 'USB')
        self.assertEqual(k(('100.117.47.105', 14550), 14551), 'USB')
        self.assertEqual(k(('10.0.0.1', 14550), 14550), 'ELRS')    # 기존 규칙 유지
        self.assertEqual(k(('10.0.0.1', 14550)), 'ELRS')
        self.assertEqual(k(('127.0.0.1', 1)), 'USB')
        self.assertIsNone(k(None, 14552))
        self.assertEqual(k(('127.0.0.1', 40000), 14553), 'LTE')

    def test_usb_priority(self):
        # 2026-10-16 사용자 결정 — 둘 다 살아 있으면 USB (링크 서비스 auto 와 같다)
        self.assertEqual(self.ml.LINK_PRIORITY, ('USB', 'LTE', 'ELRS'))
        st = self.ml.State()
        st.touch(('10.0.0.1', 14555), 1, 'ELRS')
        st.touch(('127.0.0.1', 14550), 1, 'USB')
        self.assertEqual(st.active_link(), 'USB')

    def _decode(self, frame):
        p = self.ml.mavlink2.MAVLink(None)
        return p.parse_buffer(frame)[0]

    def test_mission_current_v2_fields(self):
        m = MAV.MAVLink_mission_current_message(1, 3, 2, 1)
        f = m.pack(MAV.MAVLink(None, srcSystem=1, srcComponent=1))
        st = self.ml.State()
        self.ml.handle(self._decode(f), st)
        self.assertEqual(st.d['wp_seq'], 1)
        self.assertEqual(st.d['wp_total'], 3)
        self.assertEqual(st.d['mis_state'], 2)
        self.assertEqual(st.d['mis_mode'], 1)

    def test_mission_current_v1_skips_extensions(self):
        m = MAV.MAVLink_mission_current_message(2, 3, 2, 1)
        f = m.pack(MAV.MAVLink(None, srcSystem=1, srcComponent=1), force_mavlink1=True)
        self.assertEqual(f[0], 0xFE)
        st = self.ml.State()
        self.ml.handle(self._decode(f), st)
        self.assertEqual(st.d['wp_seq'], 2)
        for k in ('wp_total', 'mis_state', 'mis_mode'):
            self.assertNotIn(k, st.d)


if __name__ == '__main__':
    unittest.main()


class TestPiStamp(unittest.TestCase):
    """LTE 상행에는 보낸 시각이 붙고, Pi5 브리지의 StaleGate 가 그것을 떼어 원래 바이트를 돌려준다."""

    def test_stamp_roundtrip(self):
        import importlib.util
        here = os.path.dirname(os.path.abspath(__file__))
        spec = importlib.util.spec_from_file_location(
            'mav_bridge', os.path.join(here, '..', '..', 'shade-bridge', 'mav_bridge.py'))
        B = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(B)
        self.assertEqual(sl.STAMP_MAGIC, B.STAMP_MAGIC)
        pi_in = udp()
        link = sl.PiLink(pi_in.getsockname(), bind=('127.0.0.1', 0), clock=lambda: 1000.0)
        try:
            link.send(b'\xfdframe')
            data, _ = pi_in.recvfrom(4096)
            self.assertEqual(B.StaleGate().check(data, 1000.05), (b'\xfdframe', False))
        finally:
            link.close(); pi_in.close()


class TestSurvivesException(Rig):
    """프레임 처리 중 예외가 나도 서비스는 다음 프레임(하트비트)을 계속 넘긴다 (2026-11-18)."""

    def test_uplink_exception_then_heartbeat_still_flows(self):
        orig = self.svc._uplink
        calls = []

        def boom(who, data):
            calls.append(data)
            if len(calls) == 1:
                raise RuntimeError('bad frame')
            return orig(who, data)
        self.svc._uplink = boom
        app = udp()
        try:
            app.sendto(b'\xfejunk', self.app_in)
            self.svc.step(0.2)
            self.assertEqual(self.svc.stats.get('errors'), 1)
            app.sendto(b'\xfejunk2', self.app_in)
            self.svc.step(0.2)
            self.assertEqual(len(calls), 2)                    # 두 번째 프레임도 처리했다
        finally:
            app.close()
