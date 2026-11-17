"""연습 탭 조종 입력 — 조종기(EdgeTX)를 이 PC 에 USB 조이스틱으로 꽂은 것을 /dev/input/js* 로 직접 읽는다.

브라우저 Gamepad API 는 축을 한 번 움직이기 전까지 0(=1500)으로 보여 시동·모드 스위치 위치를 모른다.
리눅스 조이스틱 장치는 열자마자 JS_EVENT_INIT 으로 현재 값을 다 준다 — 그래서 백엔드가 읽는다.
축 0~7 = CH1~8, 버튼 0~ = CH9~ (EdgeTX Classic). 값은 ELRS 와 같은 988~2012 µs 로 편다.
"""
import glob
import os
import struct
import threading
import time

EV_FMT, EV_SIZE = 'IhBB', 8
JS_BUTTON, JS_AXIS = 0x01, 0x02
N_CH = 16


def find_dev():
    by_id = sorted(p for p in glob.glob('/dev/input/by-id/*-joystick') if '-event-' not in p)   # event* 는 다른 형식
    pref = [p for p in by_id if 'radiomaster' in p.lower() or 'edgetx' in p.lower() or 'opentx' in p.lower()]
    for p in pref + by_id + sorted(glob.glob('/dev/input/js*')):
        if os.path.exists(p):
            return p
    return None


class Pad:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.axes, self.buttons, self.name, self.t = {}, {}, None, None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            dev = find_dev()
            if not dev:
                time.sleep(1)
                continue
            try:
                with open(dev, 'rb', buffering=0) as f:
                    with self.lock:
                        self.axes, self.buttons, self.name = {}, {}, os.path.basename(os.path.realpath(dev))
                    while True:
                        b = f.read(EV_SIZE)
                        if len(b) < EV_SIZE:
                            break
                        _, v, ty, n = struct.unpack(EV_FMT, b)
                        with self.lock:
                            if ty & JS_AXIS:
                                self.axes[n] = v
                            elif ty & JS_BUTTON:
                                self.buttons[n] = v
                            self.t = self.clock()
            except OSError:
                pass
            with self.lock:
                self.axes, self.buttons, self.name, self.t = {}, {}, None, None
            time.sleep(0.5)

    def state(self):
        with self.lock:
            if self.name is None or not self.axes:
                return {'ch': None}
            ch = []
            for i in range(N_CH):
                if i < 8:
                    v = self.axes.get(i, 0)
                    ch.append(round(1500 + 512 * max(-1.0, min(1.0, v / 32767))))
                else:
                    ch.append(2012 if self.buttons.get(i - 8) else 988)
            return {'ch': ch, 'dev': self.name}
