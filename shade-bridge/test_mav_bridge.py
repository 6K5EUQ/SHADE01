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


def test_batch_packs_whole_frames_only():
    """묶어 보내기 — 데이터그램마다 온전한 프레임만 (프레임이 데이터그램 경계에 걸려 잘리지 않는다)."""
    f = B.PeerFilter(set())                          # 거를 것 없어도 프레임으로 가른다
    stream = b''.join(hb(False) + att() + odo() for _ in range(60))
    segs = []
    for i in range(0, len(stream), 333):             # 시리얼 읽기 조각은 프레임과 무관하다
        segs += f.segments(stream[i:i + 333])
    grams = B.pack(segs)
    assert len(grams) > 1 and all(len(g) <= B.PEER_BATCH_MAX for g in grams)
    assert b''.join(grams) == stream
    for g in grams:                                  # 데이터그램 하나만으로 다 풀린다
        p = M.MAVLink(None)
        p.robust_parsing = True
        msgs = p.parse_buffer(g) or []
        assert msgs and all(m.get_type() != 'BAD_DATA' for m in msgs)
    assert sum(len(ids(g)) for g in grams) == 180


def test_pack_long_garbage_still_split():
    assert [len(g) for g in B.pack([b'\x00' * 2500, b'\x01' * 10], 1200)] == [1200, 1200, 110]


def ftp():
    return mav.file_transfer_protocol_encode(0, 250, 190, bytes(251)).pack(mav)


def test_ftp_reply_goes_aside_armed_or_not():
    """FC 의 FTP 응답(110)은 일반 peer 흐름에서 빠져 따로 모인다 — 요청한 peer 에게만 보낸다."""
    f = B.PeerFilter(set())
    assert ids(f.feed(hb(False) + ftp() + att() + ftp())) == [0, 30]
    assert [ids(s) for s in f.ftp] == [[110], [110]]
    f.ftp.clear()
    assert ids(f.feed(hb(True) + ftp())) == [0] and len(f.ftp) == 1


def test_msgids_of_datagram():
    assert B.msgids(hb(False) + ftp()) == [0, 110]
    assert B.msgids(b'\x00\x01' + att()) == [30]
