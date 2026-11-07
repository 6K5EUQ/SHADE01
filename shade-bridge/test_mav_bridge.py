"""브리지의 peer 필터 시험 — 시리얼·소켓 없이 바이트만."""
import os
import sys

from pymavlink.dialects.v20 import common as M

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mav_bridge as B  # noqa: E402

mav = M.MAVLink(None, srcSystem=1, srcComponent=1)


def hb(armed):
    return mav.heartbeat_encode(22, M.MAV_AUTOPILOT_PX4,
                                (M.MAV_MODE_FLAG_SAFETY_ARMED if armed else 0) | 1, 0, 4).pack(mav)


def att():
    return mav.attitude_encode(1, 0.1, 0.2, 0.3, 0, 0, 0).pack(mav)


def odo():
    return mav.altitude_encode(1, 1, 2, 3, 4, 5, 6).pack(mav)      # ALTITUDE(141) 를 「안 쓰는 것」 대표로


def ids(data):
    p = M.MAVLink(None)
    p.robust_parsing = True
    return [m.get_msgId() for m in p.parse_buffer(data) or [] if m.get_type() != 'BAD_DATA']


def test_ground_passes_everything_armed_drops():
    f = B.PeerFilter({141})
    assert ids(f.feed(hb(False) + att() + odo())) == [0, 30, 141]
    assert ids(f.feed(hb(True) + att() + odo())) == [0, 30]
    assert ids(f.feed(hb(False) + odo())) == [0, 141]


def test_split_chunks_and_garbage():
    f = B.PeerFilter({141})
    data = b'\x00\x01' + hb(True) + odo() + att()
    out = b''.join(f.feed(data[i:i + 7]) for i in range(0, len(data), 7))
    assert out[:2] == b'\x00\x01'
    assert ids(out) == [0, 30]


def test_other_component_heartbeat_does_not_disarm():
    f = B.PeerFilter({141})
    f.feed(hb(True))
    gimbal = M.MAVLink(None, srcSystem=1, srcComponent=154)
    other = gimbal.heartbeat_encode(M.MAV_TYPE_GIMBAL, M.MAV_AUTOPILOT_INVALID, 0, 0, 4).pack(gimbal)
    assert ids(f.feed(other + odo())) == [0]
