"""이 기체(SHADE01) FC 만 연다 — 모든 FC 도구가 이것을 거친다.

🔴 /dev/ttyACM0 을 그대로 잡지 마라. 다른 기체 FC 가 같은 PC 에 꽂히면 그것이
   ttyACM0 이 된다 — 그 기체에 재부팅·미션·파라미터가 들어간다.
   실측: QGC tlog 에 다른 기체(ArduPilot 쿼드, autopilot=3 type=2)가 sysid 1
   로 같이 남아 있다. sysid 로는 못 가른다.

by-id 링크 **그 자체**를 넘긴다. 풀어서 ttyACMn 으로 넘기면 뽑고 다시 꽂을
때 다른 FC 가 그 번호를 받아 열린다.

포트만으로는 모자란다 — 같은 6C 를 쓰는 다른 기체일 수 있다. 첫 하트비트를
check_heartbeat() 로 반드시 본다. 사용자가 포트를 직접 줘도 마찬가지다.
표준 라이브러리만 쓴다.
"""
import glob

BY_ID = '/dev/serial/by-id/usb-Auterion*v6C*-if00'

AUTOPILOT_PX4 = 12
TYPE_VTOL = 22            # QGC tlog 실측 (1,1,12,22) — 2026-08-17~24

NO_PORT = '이 기체 FC(Pixhawk 6C) 가 없다 — ls /dev/serial/by-id/'

# FC 가 아닌 하트비트. GCS·짐벌·ADSB·컴패니언은 판정 대상이 아니다
# (pymavlink probably_vehicle_heartbeat 와 같은 기준).
_AUTOPILOT_INVALID = 8
_NOT_VEHICLE = (6, 18, 26, 27)


class NotThisFC(SystemExit):
    """다른 FC 다. SystemExit 이라 안 잡으면 메시지를 찍고 exit 1."""


def find_port():
    """by-id 링크 경로. 없거나 둘 이상이면 None — 어느 것인지 모른다.

    🔴 부트로더 이름(`usb-Auterion_PX4_BL_FMU_v6C.x`)은 뺀다. FC 는 켜질 때마다 4초쯤
       이 이름으로 먼저 잡혔다가 `PX4_FMU_v6C.x` 로 바뀐다 — 그때 열면 곧 사라질 경로를 쥔다.
    """
    hits = sorted(h for h in glob.glob(BY_ID) if '_BL_' not in h)
    return hits[0] if len(hits) == 1 else None


def is_vehicle(hb):
    """판정할 하트비트인가. GCS·주변기기는 건너뛴다."""
    return hb.autopilot != _AUTOPILOT_INVALID and hb.type not in _NOT_VEHICLE


def check_heartbeat(hb):
    """이 기체 FC 면 None, 아니면 사유."""
    if hb.autopilot == AUTOPILOT_PX4 and hb.type == TYPE_VTOL:
        return None
    return '이 기체 FC 가 아니다 (autopilot=%d type=%d)' % (hb.autopilot, hb.type)


def open_link(device, baud):
    """시리얼 또는 브리지 UDP("udpout:<주소>:14550"). UDP 는 GCS 하트비트를 내는 별도 sysid(250)로 붙는다 —
    앱(255)과 섞이지 않게."""
    from pymavlink import mavutil
    if device.startswith('udp'):
        return mavutil.mavlink_connection(device, source_system=250, source_component=190)
    return mavutil.mavlink_connection(device, baud=baud)


def wait_fc_heartbeat(m, timeout):
    """pymavlink 연결에서 FC 하트비트 하나. 없으면 None, 다른 FC 면 NotThisFC."""
    import time
    # 🔴 udpout 은 먼저 말을 걸어야 브리지가 peer 로 등록하고 하행을 준다
    udp = type(m).__name__ == 'mavudp'
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if udp:
                m.mav.heartbeat_send(6, 8, 0, 0, 0)        # MAV_TYPE_GCS, MAV_AUTOPILOT_INVALID
            hb = m.recv_match(type='HEARTBEAT', blocking=True, timeout=0.5 if udp else 2)
        except TypeError:
            continue          # pymavlink 2.4.49 인스턴스 필드 버그
        if hb is None or not is_vehicle(hb):
            continue
        err = check_heartbeat(hb)
        if err:
            try:
                m.close()
            except Exception:
                pass
            raise NotThisFC('🔴 ' + err + ' — 중단')
        return hb
    return None


def fc_usb_unplugs(lines):
    """커널 로그 줄(journalctl -k -o short-unix)에서 이 FC 의 USB 가 빠진 시각(unix 초) 목록.

    🔴 부팅 후 USB 를 빼면 미션이 dataman timeout 으로 안 돈다 (OPERATIONS.md 「미션 실패 — USB 분리」).
       FC 가 켜진 시각보다 뒤에 빠졌으면 그 부팅은 미션을 못 믿는다.
    부트로더(`PX4 BL FMU`)는 켜질 때마다 4초쯤 잡혔다 빠지므로 뺀다 — 앱 펌웨어(`PX4 FMU v6C`)만 센다.
    """
    prod, out = {}, []
    for ln in lines:
        parts = ln.split(None, 1)
        if len(parts) < 2:
            continue
        try:
            t = float(parts[0])
        except ValueError:
            continue
        msg = parts[1]
        i = msg.find('usb ')
        if i < 0:
            continue
        rest = msg[i + 4:]
        path, _, what = rest.partition(': ')
        if what.startswith('Product: '):
            prod[path] = what[len('Product: '):].strip()
        elif what.startswith('USB disconnect'):
            p = prod.pop(path, '')
            if 'PX4' in p and 'FMU' in p and ' BL ' not in ' %s ' % p and '_BL_' not in p:
                out.append(t)
    return out


def local_fc_unplugs():
    """이 PC 의 이번 부팅 커널 로그에서 fc_usb_unplugs(). 못 읽으면 [] (adm 그룹이 아니면 못 읽는다)."""
    import subprocess
    try:
        r = subprocess.run(['journalctl', '-k', '-b', '-o', 'short-unix', '--no-pager'],
                           capture_output=True, text=True, timeout=5)
        return fc_usb_unplugs(r.stdout.splitlines())
    except Exception:
        return []
