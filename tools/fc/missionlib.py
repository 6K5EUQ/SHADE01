"""미션 라이브러리 — MISSION 프로토콜 다운로드·검사·업로드·되읽기 대조.

mission_push.py(CLI)와 SHADEX 백엔드가 같이 쓴다. 여기서는 sys.exit 하지 않고
MissionError 를 던진다 — CLI 는 그 메시지로 sys.exit 해서 출력이 예전과 같다.

연결은 두 가지:
    open_serial()  — by-id 직결 (fcport). CLI 가 쓴다.
    open_udp()     — UDP. 응답을 기다리기 전에 GCS 가 **아닌** 하트비트
                     (sysid 250 / comp 190, MAV_TYPE_GENERIC)를 먼저 보내 피어로 등록한다.
                     브리지·백팩은 먼저 말을 건 곳에만 답한다 (preflight.py connect() 와 같은 이유).
                     🔴 MAV_TYPE_GCS 를 보내면 안 된다 — PX4 가 지상국 연결로 센다.
                     GCS 하트비트는 SHADEX 앱만 보낸다 (shadex/DESIGN.md).

ELRS 처럼 느리고 잃는 링크를 위해 항목마다 timeout 을 두고 retries 번까지 다시 요청한다.
"""
import collections
import json
import math
import time

from pymavlink import mavutil
from fcport import NO_PORT, check_heartbeat, find_port, is_vehicle, wait_fc_heartbeat

# 🔴 pymavlink 우회. mavutil.add_message() 는 인스턴스 필드가 있는 메시지를
#    저장할 때 messages[mtype]._instances 가 None 이면 터진다:
#
#      TypeError: 'NoneType' object does not support item assignment
#      (mavutil.py:98)
#
#    같은 타입이 인스턴스 없이 먼저 들어온 뒤 인스턴스 버전이 오면 그렇게 된다.
#    이 기체에서는 실제로 발생한다 — 미션을 읽는 도중 터져서 받다 만다.
#    라이브러리를 고치지 않고 여기서 막는다 (venv 는 되돌려지는 자리다).
_orig_add_message = mavutil.add_message


def _safe_add_message(messages, mtype, msg):
    try:
        return _orig_add_message(messages, mtype, msg)
    except TypeError:
        # _instances 가 비어 있으면 만들어 주고 한 번만 다시 시도한다.
        cur = messages.get(mtype)
        if cur is not None and getattr(cur, '_instances', None) is None:
            cur._instances = {}
            return _orig_add_message(messages, mtype, msg)
        messages[mtype] = msg
        return None


mavutil.add_message = _safe_add_message

MAV = mavutil.mavlink
MISSION = MAV.MAV_MISSION_TYPE_MISSION

# 미션에 들어오면 안 되는 명령. 쿼드 전용 동안 84·85·3000 이 여기 있었다 —
# 2026-11-16 고정익 비행을 열며 비웠다 (FC_CHANGELOG 같은 날 절).
FORBIDDEN = {}

NAME = {16: 'WAYPOINT', 17: 'LOITER_UNLIM', 18: 'LOITER_TURNS', 19: 'LOITER_TIME',
        20: 'RTL', 21: 'LAND', 22: 'TAKEOFF', 84: 'VTOL_TAKEOFF', 85: 'VTOL_LAND',
        177: 'DO_JUMP', 178: 'DO_CHANGE_SPEED', 189: 'DO_LAND_START',
        3000: 'DO_VTOL_TRANSITION'}

# SHADEX 편집기가 허용하는 명령 (DESIGN.md 「미션 탭」). CLI 검사는 이것으로 막지 않는다.
ALLOWED = (22, 16, 19, 21, 178, 84, 85)
# 선회·호버(19) 반경 p3 — 고정익 선회 반경 NAV_LOITER_RAD(80) 보다 작으면 못 돈다. 0·없음 = 80
TURN_R_MIN, TURN_R_MAX = 80.0, 500.0
# 홈 기준 상대고도 프레임 (GLOBAL_RELATIVE_ALT, 그 _INT 판).
RELATIVE_FRAMES = (3, 6)
# 위치 없는 명령은 MAV_FRAME_MISSION(2) 으로 보낸다 — PX4 는 전역 프레임의 DO_CHANGE_SPEED 를 거부한다.
SPEED = 178
MISSION_FRAME = 2

# MISSION_ITEM_INT 는 위경도를 1e7 배 정수로 싣는다.
SCALE = 1e7
LOITER_TIME = 19
# 상대고도 frame — 3(GLOBAL_RELATIVE_ALT)과 6(…_INT)은 같은 뜻. 앱이 새 점을 3 으로 만들고 PX4 는 되읽을 때 6 으로 답한다
REL_FRAMES = (3, 6)

# 깨우기 하트비트의 출처. 앱의 GCS 하트비트(sysid 255)와 별개다.
WAKE_SYSID = 250
WAKE_COMPID = 190


class MissionError(Exception):
    """미션 작업 실패. 메시지는 사람이 읽는 한국어다."""


class NoHeartbeat(MissionError):
    pass


def _quiet(*a, **k):
    pass


# ── .plan ──────────────────────────────────────────────────────────────
def load_plan(path):
    d = json.load(open(path))
    if d.get('fileType') != 'Plan':
        raise MissionError('%s: QGC .plan 이 아니다' % path)
    return d['mission']['items']


def check_items(items, allowed=None):
    """(errors, warnings, summary). errors 가 비면 통과.

    근거는 PX4 FeasibilityChecker.cpp — 아래 주석에 함수명을 적어 둔다.
    allowed 를 주면 그 밖의 명령도 오류다 (SHADEX). CLI 는 주지 않는다.
    """
    errors, warnings = [], []
    if not items:
        return ['항목이 없다'], [], None

    for i, it in enumerate(items):
        c = it['command']
        if c in FORBIDDEN:
            errors.append('%d번 항목: %s' % (i, FORBIDDEN[c]))
        elif allowed is not None and c not in allowed:
            errors.append('%d번 항목: 명령 %s 는 허용 안 됨 (%s 만)'
                          % (i, c, '·'.join(str(a) for a in allowed)))

    # checkLandPatternValidity(): 착륙으로 시작하면 거부한다.
    if items[0]['command'] in (21, 85):
        errors.append('미션이 착륙으로 시작한다')

    # checkTakeoffLandAvailable(), MIS_TKO_LAND_REQ=2 → 착륙이 있어야 한다.
    has_land = any(it['command'] in (21, 85) for it in items)
    if not has_land:
        errors.append('착륙 항목이 없다 — MIS_TKO_LAND_REQ=2 면 FC 가 거부한다')

    has_tko = items[0]['command'] in (22, 84)
    if not has_tko:
        warnings.append('첫 항목이 이륙이 아니다')
    summary = '이륙 %s / 착륙 %s / 항목 %d개' % (
        '있음' if has_tko else '없음', '있음' if has_land else '없음', len(items))
    return errors, warnings, summary


def check(items):
    """펌웨어가 거부할 구성을 미리 잡는다. 통과하면 True. (CLI 출력)"""
    if not items:
        print('  🔴 항목이 없다')
        return False
    errors, _, summary = check_items(items)
    for e in errors:
        # 착륙 없음은 예전부터 🟡 로 찍었다 (그래도 실패다).
        print('  %s %s' % ('🟡' if e.startswith('착륙 항목이 없다') else '🔴', e))
    print('  ' + summary)
    return not errors


def describe(items):
    for i, it in enumerate(items):
        p = it['params']
        extra = ''
        if it['command'] == 19:
            extra = '  체류 %.0fs' % (p[0] or 0)
        print('  %d  %-12s(%4d)  alt=%-6s %.7f,%.7f%s'
              % (i, NAME.get(it['command'], '?'), it['command'], p[6],
                 p[4] or 0, p[5] or 0, extra))


def to_plan(items):
    """받은 MISSION_ITEM_INT 를 .plan 모양으로 되돌린다 (백업용)."""
    out = []
    for i, it in enumerate(items):
        out.append(collections.OrderedDict([
            ("autoContinue", bool(it.seq is not None and it.autocontinue)),
            ("command", it.command),
            ("doJumpId", i + 1),
            ("frame", it.frame),
            ("params", [it.param1, it.param2, it.param3, it.param4,
                        it.x / SCALE, it.y / SCALE, it.z]),
            ("type", "SimpleItem"),
        ]))
    return collections.OrderedDict([
        ("fileType", "Plan"),
        ("geoFence", collections.OrderedDict([("circles", []), ("polygons", []), ("version", 2)])),
        ("groundStation", "QGroundControl"),
        ("mission", collections.OrderedDict([
            ("cruiseSpeed", 15), ("firmwareType", 12), ("globalPlanAltitudeMode", 1),
            ("hoverSpeed", 5), ("items", out),
            ("plannedHomePosition", [out[0]['params'][4], out[0]['params'][5],
                                     out[0]['params'][6]] if out else [0, 0, 0]),
            ("vehicleType", 20), ("version", 2),
        ])),
        ("rallyPoints", collections.OrderedDict([("points", []), ("version", 2)])),
        ("version", 1),
    ])


def plan_text(items):
    """to_plan 결과를 파일에 쓸 문자열로 (mission_push backup 과 같은 모양)."""
    return json.dumps(to_plan(items), indent=4) + '\n'


# ── SHADEX 항목 표현 ↔ .plan 항목 ──────────────────────────────────────
# api: {"seq","cmd","frame","lat","lon","alt","params":[p1,p2,p3,p4]}  (null = 지정 안 함)
# plan: {"command","frame","autoContinue","params":[p1,p2,p3,p4,lat,lon,alt]}
class _Item:
    """to_plan 이 받는 MISSION_ITEM_INT 흉내 (저장용)."""

    def __init__(self, seq, it):
        p = it['params']
        self.seq = seq
        self.autocontinue = 1 if it.get('autoContinue', True) else 0
        self.command = it['command']
        self.frame = it['frame']
        self.param1, self.param2, self.param3, self.param4 = p[0], p[1], p[2], p[3]
        self.x = int(round(float(p[4]) * SCALE))
        self.y = int(round(float(p[5]) * SCALE))
        self.z = float(p[6])


def _num(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def api_to_plan_items(items):
    """검증된 api 항목 → .plan 항목."""
    out = []
    for it in items:
        p = list(it.get('params') or [])
        p = (p + [None] * 4)[:4]
        out.append({'autoContinue': True, 'command': int(it['cmd']),
                    'frame': int(it.get('frame', 3)),
                    'params': p + [float(it['lat']), float(it['lon']), float(it['alt'])]})
    return out


def plan_items_to_api(items):
    return [{'seq': i, 'cmd': it['command'], 'frame': it['frame'],
             'lat': _num(it['params'][4]), 'lon': _num(it['params'][5]),
             'alt': _num(it['params'][6]),
             'params': [_num(v) for v in it['params'][:4]]}
            for i, it in enumerate(items)]


def msgs_to_api(msgs):
    return [{'seq': i, 'cmd': g.command, 'frame': g.frame,
             'lat': g.x / SCALE, 'lon': g.y / SCALE, 'alt': _num(g.z),
             'params': [_num(g.param1), _num(g.param2), _num(g.param3), _num(g.param4)]}
            for i, g in enumerate(msgs)]


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate_api(items):
    """api 항목의 모양을 본다. (errors, warnings). 펌웨어 규칙은 check_items 가 본다."""
    if not isinstance(items, list):
        return ['items 가 목록이 아니다'], []
    errors, warnings = [], []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            errors.append('%d번 항목: 객체가 아니다' % i)
            continue
        if not isinstance(it.get('cmd'), int) or isinstance(it.get('cmd'), bool):
            errors.append('%d번 항목: cmd 가 정수가 아니다' % i)
        fr = it.get('frame', 3)
        if it.get('cmd') == SPEED:
            if fr != MISSION_FRAME:
                errors.append('%d번 항목: 속도 항목은 frame 2 만 (%s)' % (i, fr))
        elif fr not in RELATIVE_FRAMES:
            errors.append('%d번 항목: frame %s — 상대고도(3·6)만' % (i, fr))
        lat, lon, alt = it.get('lat'), it.get('lon'), it.get('alt')
        if not (_is_num(lat) and -90 <= lat <= 90 and _is_num(lon) and -180 <= lon <= 180):
            errors.append('%d번 항목: 위경도가 잘못됐다 (%s, %s)' % (i, lat, lon))
        if not _is_num(alt):
            errors.append('%d번 항목: 고도가 잘못됐다 (%s)' % (i, alt))
        p = it.get('params', [])
        if not isinstance(p, list) or len(p) > 4 or \
                any(v is not None and not _is_num(v) for v in p):
            errors.append('%d번 항목: params 는 숫자·null 최대 4개' % i)
            continue
        if it.get('cmd') == SPEED and not (len(p) > 1 and _is_num(p[1]) and p[1] > 0):
            errors.append('%d번 항목: 속도(p2)가 0 이하다' % i)
        if it.get('cmd') == 19 and not (p and _is_num(p[0]) and p[0] > 0):
            warnings.append('%d번 항목: LOITER_TIME 체류 초(p1)가 0 이하다' % i)
        r = p[2] if len(p) > 2 else None
        if it.get('cmd') == 19 and _is_num(r) and r != 0 and not TURN_R_MIN <= abs(r) <= TURN_R_MAX:
            errors.append('%d번 항목: 선회 반경(p3) %s m — %g~%g m 만' % (i, r, TURN_R_MIN, TURN_R_MAX))
        if it.get('cmd') in (22, 84, 16, 19) and _is_num(alt) and alt <= 0:
            warnings.append('%d번 항목: 고도 %s m' % (i, alt))
    return errors, warnings


def check_api(items):
    """POST /api/mission/check 의 본문. (errors, warnings)"""
    errors, warnings = validate_api(items)
    if errors:
        return errors, warnings
    e2, w2, _ = check_items(api_to_plan_items(items), allowed=ALLOWED)
    return errors + e2, warnings + w2


# ── 연결 ───────────────────────────────────────────────────────────────
def open_serial(dev=None, baud=115200, log=print):
    """by-id 로 이 기체 FC 만 연다. 다른 기체면 fcport.NotThisFC."""
    dev = dev or find_port()
    if dev is None:
        raise MissionError(NO_PORT)
    m = mavutil.mavlink_connection(dev, baud=baud)
    log('하트비트 대기...', flush=True)
    if not wait_fc_heartbeat(m, 30):
        raise NoHeartbeat('하트비트 없음 — FC 가 안 붙었거나 포트를 다른 게 쥐고 있다')
    return m


def send_wake(m):
    """GCS 아닌 하트비트. 브리지·백팩·shadex-link 가 이 송신자를 피어로 배운다."""
    m.mav.heartbeat_send(MAV.MAV_TYPE_GENERIC, MAV.MAV_AUTOPILOT_INVALID, 0, 0,
                         MAV.MAV_STATE_UNINIT)


def open_udp(spec, hb_timeout=5.0, reply_to=None):
    """UDP 로 연다. (m, hb) 를 돌려준다. hb_timeout 안에 이 FC 하트비트가 없으면 NoHeartbeat.

    spec: 'udpout:host:port' (브리지·백팩에 직접) 또는 'udpin:host:port' (받기 바인딩).
    reply_to: udpin 일 때 보낼 곳 (host, port). shadex-link 는 받기 14560·보내기 14561 이
              달라서, 첫 패킷을 받기 전에 보낼 곳을 미리 박아 둔다.
    """
    m = mavutil.mavlink_connection(spec, source_system=WAKE_SYSID,
                                   source_component=WAKE_COMPID)
    if reply_to is not None:
        m.clients.add(tuple(reply_to))
        m.clients_last_alive[tuple(reply_to)] = time.time()
    m._wake = True
    m._last_wake = 0.0
    m._fc_hb = None
    t0 = time.time()
    try:
        while time.time() - t0 < hb_timeout:
            _maybe_wake(m, force=True)
            hb = m.recv_match(type='HEARTBEAT', blocking=True, timeout=0.5)
            if hb is None or not is_vehicle(hb):
                continue
            err = check_heartbeat(hb)
            if err:
                raise MissionError('🔴 ' + err + ' — 중단')
            m.target_system = hb.get_srcSystem()
            m.target_component = hb.get_srcComponent()
            m._fc_hb = hb
            return m, hb
    except BaseException:
        m.close()
        raise
    m.close()
    raise NoHeartbeat('no heartbeat')


def _maybe_wake(m, force=False):
    if not getattr(m, '_wake', False):
        return
    now = time.time()
    if force and now - m._last_wake < 0.5:
        return
    if force or now - m._last_wake >= 1.0:
        m._last_wake = now
        try:
            send_wake(m)
        except Exception:
            pass


def is_armed(hb):
    return bool(hb.base_mode & MAV.MAV_MODE_FLAG_SAFETY_ARMED)


def last_fc_heartbeat(m):
    return getattr(m, '_fc_hb', None)


def _recv(m, types, timeout, want=None):
    """이 FC(target_system)가 보낸 types 중 want(msg) 를 만족하는 첫 메시지. 없으면 None.

    지나가는 FC 하트비트는 m._fc_hb 로 남긴다 (업로드 직전 시동 판정용).
    """
    types = set(types)
    deadline = time.time() + timeout
    while True:
        left = deadline - time.time()
        if left <= 0:
            return None
        _maybe_wake(m)
        msg = m.recv_match(blocking=True, timeout=min(left, 0.5))
        if msg is None:
            continue
        t = msg.get_type()
        if t == 'HEARTBEAT':
            if msg.get_srcSystem() == m.target_system and is_vehicle(msg):
                m._fc_hb = msg
        if t not in types:
            continue
        if m.target_system and msg.get_srcSystem() != m.target_system:
            continue
        if want is None or want(msg):
            return msg


# ── MISSION 프로토콜 ────────────────────────────────────────────────────
def download(m, timeout=10, retries=0, log=print):
    """FC 의 현재 미션을 전량 받는다. 읽기 전용."""
    cnt = None
    for _ in range(retries + 1):
        m.mav.mission_request_list_send(m.target_system, m.target_component, MISSION)
        cnt = _recv(m, ['MISSION_COUNT'], timeout,
                    lambda x: getattr(x, 'mission_type', 0) == MISSION)
        if cnt is not None:
            break
    if cnt is None:
        raise MissionError('MISSION_COUNT 가 안 온다')
    n = cnt.count
    log('FC 미션 항목: %d개' % n)
    out = []
    for i in range(n):
        it = None
        for _ in range(retries + 1):
            m.mav.mission_request_int_send(m.target_system, m.target_component, i, MISSION)
            it = _recv(m, ['MISSION_ITEM_INT'], timeout, lambda x, i=i: x.seq == i)
            if it is not None:
                break
        if it is None:
            raise MissionError('%d번 항목이 안 온다' % i)
        out.append(it)
    if n:
        m.mav.mission_ack_send(m.target_system, m.target_component,
                               MAV.MAV_MISSION_ACCEPTED, MISSION)
    return out


def _param(v, i, yaw_unspecified):
    # None 은 "지정 안 함" 이다. p1~p3 은 0 으로 보낸다.
    # 🔴 p4(yaw)를 0 으로 보내면 PX4 는 「북쪽을 봐라」로 읽고 MPC_YAW_MODE 를 무시한다
    #    (FlightTaskAuto: 유한한 yaw 가 있으면 그대로 쓴다). NaN 이어야 MPC_YAW_MODE 대로
    #    웨이포인트를 향한다 — 그래서 기본은 p4 만 NaN (yaw_unspecified=True).
    if v is None:
        return float('nan') if (i == 3 and yaw_unspecified) else 0.0
    return float(v)


def upload(m, items, timeout=10, retries=0, yaw_unspecified=True, log=print):
    """.plan 항목을 FC 로 올린다. 🔴 여기서만 FC 에 쓴다.

    FC 가 항목을 요청하면 보낸다. timeout 동안 아무 요청도 없으면 마지막으로 보낸 것
    (아직 없으면 MISSION_COUNT)을 다시 보낸다 — retries 번까지.
    """
    n = len(items)
    f = lambda v: 0.0 if v is None else float(v)

    def send_count():
        m.mav.mission_count_send(m.target_system, m.target_component, n, MISSION)

    def send_item(i):
        it = items[i]
        p = list(it['params'])
        # 🔴 LOITER_TIME(19) 의 p4 는 PX4 가 기수 각도로 쓴다(mavlink_mission.cpp: yaw = radians(param4)) — 0 이면 「북쪽을 봐라」.
        #    그런데 FC 는 되읽을 때 그 칸에 loiter_exit_xtrack(0)을 돌려줘서, FC 에서 읽어 고친 미션은 늘 0 이 된다
        #    (2026-11-17 16:12 미션: 남남서로 가며 기수 북쪽). 우리는 xtrack 을 안 쓰니 늘 「지정 안 함」으로 보낸다.
        if it['command'] == LOITER_TIME:
            p[3] = None
        m.mav.mission_item_int_send(
            m.target_system, m.target_component, i, it['frame'], it['command'],
            1 if i == 0 else 0, 1 if it.get('autoContinue', True) else 0,
            _param(p[0], 0, yaw_unspecified), _param(p[1], 1, yaw_unspecified),
            _param(p[2], 2, yaw_unspecified), _param(p[3], 3, yaw_unspecified),
            int(round(f(p[4]) * SCALE)), int(round(f(p[5]) * SCALE)), f(p[6]), MISSION)

    send_count()
    resend = send_count
    sent = set()
    misses = 0
    deadline = time.time() + 60 + n * timeout * retries
    while time.time() < deadline:
        # 다 보낸 뒤에는 ACK 를 기다린다 — 예전처럼 두 배를 준다.
        wait = timeout * 2 if len(sent) >= n else timeout
        req = _recv(m, ['MISSION_REQUEST', 'MISSION_REQUEST_INT', 'MISSION_ACK'], wait,
                    lambda x: getattr(x, 'mission_type', 0) == MISSION)
        if req is None:
            misses += 1
            if misses > retries:
                if len(sent) >= n:
                    raise MissionError('MISSION_ACK 가 안 온다 — 올라갔는지 확실하지 않다. '
                                       'backup 으로 확인해라')
                raise MissionError('FC 가 항목을 요청하지 않는다')
            resend()
            continue
        misses = 0
        if req.get_type() == 'MISSION_ACK':
            if len(sent) < n:
                raise MissionError('FC 가 중간에 ACK 를 보냈다: type=%d' % req.type)
            if req.type != MAV.MAV_MISSION_ACCEPTED:
                raise MissionError('🔴 FC 가 거부했다: MAV_MISSION_ACK type=%d' % req.type)
            log('FC ACCEPTED')
            return
        i = req.seq
        if not 0 <= i < n:
            continue
        send_item(i)
        sent.add(i)
        resend = (lambda i=i: send_item(i))
    raise MissionError('FC 가 항목을 요청하지 않는다')


def compare_diffs(sent, got, yaw_unspecified=True):
    """올린 것과 되읽은 것의 차이 목록. 비면 같다. CRC 가 없으니 이것이 유일한 확인이다."""
    if len(sent) != len(got):
        return ['개수가 다르다: 보낸 %d, 받은 %d' % (len(sent), len(got))]
    diffs = []
    for i, (s, g) in enumerate(zip(sent, got)):
        p = s['params']
        f = lambda v: 0.0 if v is None else float(v)
        checks = [
            ('command', s['command'], g.command),
            ('frame', 'rel' if s['frame'] in REL_FRAMES else s['frame'], 'rel' if g.frame in REL_FRAMES else g.frame),
            ('param1', round(f(p[0]), 3), round(g.param1, 3)),
        ]
        if s['command'] == SPEED:
            checks.append(('param2', round(f(p[1]), 3), round(g.param2, 3)))
        checks += [
            ('lat', int(round(f(p[4]) * SCALE)), g.x),
            ('lon', int(round(f(p[5]) * SCALE)), g.y),
            ('alt', round(f(p[6]), 2), round(g.z, 2)),
        ]
        for name, a, b in checks:
            if a != b:
                diffs.append('%d번 %s: 보낸 %s ≠ 받은 %s' % (i, name, a, b))
        # 선회 반경·정지 반경·기수·자동 진행 (2026-11-18) — PX4 가 되돌려 주는 칸만 본다 (mavlink_mission.cpp
        # format_mavlink_mission_item). 기수는 PX4 가 0~360 으로 감아 두니 각도로, NaN(지정 안 함)은 NaN 끼리 같다.
        for k in READBACK_PARAMS.get(s['command'], ()):
            b = getattr(g, 'param%d' % (k + 1), None)
            if b is None:
                continue
            a = _param(p[k], k, yaw_unspecified)
            if k == 3:
                same = (math.isnan(a) and math.isnan(b)) or (
                    not math.isnan(a) and not math.isnan(b) and abs((a - b + 180) % 360 - 180) < 0.1)
                name = '기수'
            else:
                same = round(a, 2) == round(b, 2)
                name = '반경' if (s['command'], k) in RADIUS_PARAMS else 'param%d' % (k + 1)
            if not same:
                diffs.append('%d번 %s: 보낸 %s ≠ 받은 %s' % (i, name, a, b))
        ac = getattr(g, 'autocontinue', None)
        if ac is not None and int(bool(s.get('autoContinue', True))) != int(ac):
            diffs.append('%d번 자동 진행: 보낸 %d ≠ 받은 %d' % (i, int(bool(s.get('autoContinue', True))), ac))
    return diffs


# 되읽기에서 더 보는 칸 (0 부터) — PX4 v1.17 이 그 명령에 대해 저장해 되돌려 주는 것만.
# LOITER_TIME(19) p4 는 xtrack 으로 돌아오고 우리는 늘 NaN 으로 보내므로 안 본다.
READBACK_PARAMS = {
    16: (1, 3),        # WAYPOINT: 도달 반경 · 기수
    17: (2, 3),        # LOITER_UNLIM: 선회 반경 · 기수
    19: (2,),          # LOITER_TIME: 선회 반경
    31: (1,),          # LOITER_TO_ALT: 선회 반경
    21: (3,), 22: (3,), 84: (3,), 85: (3,),   # LAND·TAKEOFF·VTOL_TAKEOFF·VTOL_LAND: 기수
}
RADIUS_PARAMS = {(17, 2), (19, 2), (31, 1)}


def compare(sent, got):
    """CLI 출력판. 같으면 True."""
    diffs = compare_diffs(sent, got)
    if len(sent) != len(got):
        print('🔴 ' + diffs[0])
        return False
    for d in diffs:
        print('  🔴 ' + d)
    return not diffs


# ── 파라미터 (SHADEX 미션 세팅) ─────────────────────────────────────────
# float 파라미터만 다룬다. int 파라미터는 float 비트로 오가므로(FC_CHANGELOG 「지켜야 할 것」) 여기서 쓰지 마라.
def _pid(msg):
    v = msg.param_id
    return (v.decode('ascii', 'ignore') if isinstance(v, bytes) else v).rstrip('\x00')


def read_param(m, name, timeout=3, retries=0):
    """FC 파라미터 하나를 읽는다 (float)."""
    for _ in range(retries + 1):
        m.mav.param_request_read_send(m.target_system, m.target_component, name.encode(), -1)
        v = _recv(m, ['PARAM_VALUE'], timeout, lambda x: _pid(x) == name)
        if v is not None:
            return float(v.param_value)
    raise MissionError('%s 를 못 읽었다' % name)


def set_param(m, name, value, timeout=3, retries=0):
    """PARAM_SET 후 FC 가 돌려준 값. 🔴 FC 에 쓴다."""
    for _ in range(retries + 1):
        m.mav.param_set_send(m.target_system, m.target_component, name.encode(), float(value),
                             MAV.MAV_PARAM_TYPE_REAL32)
        v = _recv(m, ['PARAM_VALUE'], timeout, lambda x: _pid(x) == name)
        if v is not None:
            return float(v.param_value)
    raise MissionError('%s 쓰기 응답이 없다' % name)


def save_params(m, timeout=3, retries=0):
    """MAV_CMD_PREFLIGHT_STORAGE(param1=1) — 저장 안 하면 재부팅 때 사라진다."""
    cmd = MAV.MAV_CMD_PREFLIGHT_STORAGE
    for _ in range(retries + 1):
        m.mav.command_long_send(m.target_system, m.target_component, cmd, 0, 1, 0, 0, 0, 0, 0, 0)
        a = _recv(m, ['COMMAND_ACK'], timeout, lambda x: x.command == cmd)
        if a is not None:
            if a.result != MAV.MAV_RESULT_ACCEPTED:
                raise MissionError('저장 거부: result=%d' % a.result)
            return
    raise MissionError('저장 응답이 없다')
