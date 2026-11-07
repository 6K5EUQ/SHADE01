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
