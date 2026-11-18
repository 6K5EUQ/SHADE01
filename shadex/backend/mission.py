"""SHADEX 미션 API — 다운로드·검사·업로드·되읽기·자동 기록.

설계 정본은 shadex/DESIGN.md 「SHADEX 백엔드」 미션 API·자동 기록.
로직은 tools/fc/missionlib.py (mission_push.py 와 같은 코드)를 쓴다.

연결 (환경변수 SHADEX_MAV):
    link (기본)         shadex-link 경유 — 받기 127.0.0.1:14560 바인딩, 보내기 127.0.0.1:14561
    udpout:<주소>:<포트>  링크 서비스 없이 브리지·백팩에 직접

🔴 업로드는 시동 꺼짐에서만. 시동은 이 연결에서 받은 이 FC(autopilot=12, type=22)
   하트비트의 SAFETY_ARMED 비트로 본다. 5초 안에 하트비트가 없으면 거부한다.
"""
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get('SHADE01_ROOT') or Path(__file__).resolve().parents[2]).expanduser()   # SHADE01 — missions/·tools/fc
sys.path.insert(1, str(ROOT / 'tools' / 'fc'))
import missionlib as ml  # noqa: E402

KST = timezone(timedelta(hours=9))
LINK_IN = ('127.0.0.1', 14560)       # shadex-link → 백엔드 (하행)
LINK_OUT = ('127.0.0.1', 14561)      # 백엔드 → shadex-link (상행)
HB_TIMEOUT = 5.0
ITEM_TIMEOUT = 3.0                   # ELRS 를 생각한 항목별 대기. 놓치면 다시 요청한다
RETRIES = 3
PUSH_INTERVAL = 60.0
# 트래커(web/live/mav_live.py fc_mission)가 읽어 웹 중계에 싣는다 — 앱이 FC 에서 읽거나 올린 미션.
FC_MISSION_FILE = Path(os.environ.get('SHADEX_FC_MISSION')
                       or Path.home() / '.cache' / 'shadex' / 'fc_mission.json')
NAME_RE = re.compile(r'[^\W_][\w.-]{0,63}')
NUM_RE = re.compile(r'^(\d+)-')
# 미션 세팅의 FC 값 — 이름: (최소, 최대). 둘 다 float. 순항 속도 상한은 MPC_XY_VEL_MAX(8) 이다.
FC_PARAMS = {'RTL_RETURN_ALT': (5.0, 120.0), 'MPC_XY_CRUISE': (1.0, 8.0)}
PITOT_PARAM = 'SENS_DPRES_OFF'
PITOT_START_S = 8.0                  # 보정 시작 응답을 기다리는 시간
PITOT_TIMEOUT = 90.0                 # FC 쪽 제한(측정 30초 + 불기 약 30초)보다 넉넉히
DEF_ALT_KEY = 'shadexDefaultAlt'     # .plan mission 안 — 편집기에서 새 지점의 고도


def _git_run(args, cwd, timeout=30):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    p = subprocess.run(['git'] + args, cwd=str(cwd), capture_output=True, text=True,
                       timeout=timeout, env=env)
    return p.returncode, (p.stdout + p.stderr).strip()


def publish_fc_mission(items, path=None):
    """FC 에 지금 있는 미션을 트래커에 알린다. items 는 api 항목(dict) 목록."""
    f = Path(path or FC_MISSION_FILE)
    f.parent.mkdir(parents=True, exist_ok=True)
    # 고도·프레임까지 — 웹 미션 탭이 웨이포인트의 지면 위 높이를 계산한다
    rows = [[it['lat'], it['lon'], it['seq'], it['cmd'], it.get('alt'), it.get('frame')] for it in items
            if isinstance(it.get('lat'), (int, float)) and isinstance(it.get('lon'), (int, float))]
    tmp = f.with_name(f.name + '.%d.tmp' % os.getpid())
    tmp.write_text(json.dumps({'at': time.time(), 'items': rows}), encoding='utf-8')
    os.replace(tmp, f)


def insert_changelog_row(path, row):
    """FC_CHANGELOG.md 「변경 이력」 표의 첫 데이터 행 위(구분선 바로 아래)에 row 를 넣는다."""
    lines = Path(path).read_text(encoding='utf-8').split('\n')
    try:
        h = next(i for i, l in enumerate(lines) if l.strip() == '## 변경 이력')
        sep = next(i for i in range(h + 1, len(lines)) if lines[i].startswith('|---'))
    except StopIteration:
        raise RuntimeError('FC_CHANGELOG.md 에 「## 변경 이력」 표가 없다')
    lines.insert(sep + 1, row)
    Path(path).write_text('\n'.join(lines), encoding='utf-8')


def plan_write(path, plan, default_alt=None):
    """api_to_plan_items 결과를 .plan 으로. default_alt 가 있으면 mission 안에 둔다."""
    d = ml.to_plan([ml._Item(i, it) for i, it in enumerate(plan)])
    if ml._is_num(default_alt) and default_alt > 0:
        d['mission'][DEF_ALT_KEY] = default_alt
    Path(path).write_text(json.dumps(d, indent=4) + '\n', encoding='utf-8')


def plan_info(path):
    """저장 목록 한 줄의 요약 — 항목 수·총 거리(m)·최고 고도(m)·저장 날짜(MM-DD)."""
    items = ml.load_plan(path)
    pts = [it['params'][4:7] for it in items if it['command'] != ml.SPEED
           and it['params'][4] and it['params'][5]]
    k = 111320.0   # 위도 1도 (m)
    dist = sum(math.hypot((c - a) * k, (e - b) * k * math.cos(math.radians(a)))
               for (a, b, _), (c, e, _) in zip(pts, pts[1:]))
    alts = [z for _, _, z in pts if isinstance(z, (int, float))]
    at = datetime.fromtimestamp(Path(path).stat().st_mtime, KST).strftime('%m-%d')
    return {'count': len(items), 'dist': round(dist), 'alt_max': max(alts) if alts else None, 'at': at}


def _same_msgs(a, b):
    """두 MISSION_ITEM_INT 목록이 같은 미션인가 (compare_diffs 와 같은 반올림)."""
    key = lambda x: (x.command, 'rel' if x.frame in ml.REL_FRAMES else x.frame, x.x, x.y, round(x.z, 2), round(x.param1, 3), round(x.param2, 3))
    return len(a) == len(b) and all(key(p) == key(q) for p, q in zip(a, b))


class PushQueue:
    """커밋 뒤 git push. 실패하면 interval 초마다 다시 한다. pending = 아직 안 올라간 커밋 수."""

    def __init__(self, repo, run=_git_run, interval=PUSH_INTERVAL):
        self.repo = repo
        self.run = run
        self.interval = interval
        self.pending = 0
        self._lock = threading.Lock()
        self._thread = None

    def _push(self):
        try:
            rc, out = self.run(['push'], self.repo, 60)
        except Exception as e:
            rc, out = 1, str(e)
        if rc != 0:
            print('git push 실패 (대기 %d): %s' % (self.pending, out[-200:]), file=sys.stderr)
        return rc == 0

    def add(self):
        """커밋 하나가 생겼다. 바로 한 번 밀어 보고 'done' 또는 'pending'."""
        with self._lock:
            self.pending += 1
        if self._push():
            with self._lock:
                self.pending = 0
            return 'done'
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, daemon=True)
                self._thread.start()
        return 'pending'

    def _loop(self):
        while True:
            time.sleep(self.interval)
            if self._push():
                with self._lock:
                    self.pending = 0
                    self._thread = None
                return


class MissionService:
    def __init__(self, repo=ROOT, mav=None, link_in=LINK_IN, link_out=LINK_OUT,
                 backup_dir=None, tracker='http://127.0.0.1:4400', hostname=None,
                 git=_git_run, push_interval=PUSH_INTERVAL, hb_timeout=HB_TIMEOUT,
                 item_timeout=ITEM_TIMEOUT, retries=RETRIES, yaw_unspecified=True,
                 publish=None):
        self.repo = Path(repo)
        self.mav = mav or os.environ.get('SHADEX_MAV', 'link')
        self.link_in = link_in
        self.link_out = link_out
        self.backup_dir = Path(backup_dir) if backup_dir else Path.home() / 'fc-backup'
        self.tracker = tracker.rstrip('/')
        self.hostname = hostname or socket.gethostname()
        self.git = git
        self.push = PushQueue(self.repo, git, push_interval)
        self.hb_timeout = hb_timeout
        self.item_timeout = item_timeout
        self.retries = retries
        # p4 null → NaN (기수는 MPC_YAW_MODE 대로). missionlib._param 주석.
        self.yaw_unspecified = yaw_unspecified
        self._op = threading.Lock()   # FC 와 미션을 주고받는 일은 한 번에 하나
        self.publish = publish        # publish_fc_mission — 읽기·올리기 결과를 트래커에 알린다
        self._pitot = {'state': 'idle'}

    @property
    def missions_dir(self):
        return self.repo / 'missions'

    # ── 연결 ──
    def _open(self):
        if self.mav == 'link':
            return ml.open_udp('udpin:%s:%d' % self.link_in, self.hb_timeout,
                               reply_to=self.link_out)
        if self.mav.startswith('udpout:'):
            return ml.open_udp(self.mav, self.hb_timeout)
        raise ml.MissionError('SHADEX_MAV 는 link 또는 udpout:<주소>:<포트>: %s' % self.mav)

    def link_kind(self):
        if self.mav != 'link':
            return 'direct'
        try:
            with urllib.request.urlopen(self.tracker + '/api/state?track=0', timeout=2) as r:
                k = json.loads(r.read()).get('link')
        except Exception:
            k = None
        # 트래커가 모르면 'link' — 링크 서비스는 어느 링크로 갔는지 알려 주지 않는다.
        return k if k in ('USB', 'LTE', 'ELRS') else 'link'

    def _dl(self, m):
        return ml.download(m, self.item_timeout, self.retries, log=ml._quiet)

    # ── API ──
    def get_mission(self):
        if not self._op.acquire(blocking=False):
            return 409, {'ok': False, 'error': 'busy'}
        try:
            try:
                m, _ = self._open()
            except ml.NoHeartbeat:
                return 503, {'ok': False, 'error': 'no heartbeat'}
            try:
                got = self._dl(m)
            finally:
                m.close()
            items = ml.msgs_to_api(got)
            self._publish(items)
            return 200, {'ok': True, 'items': items, 'count': len(items),
                         'link': self.link_kind(), 'at': time.time()}
        except Exception as e:
            return 502, {'ok': False, 'error': str(e)}
        finally:
            self._op.release()

    def _publish(self, items):
        if not self.publish:
            return
        try:
            self.publish(items)
        except Exception as e:   # 알리기가 실패해도 읽기·올리기 결과는 그대로 돌려준다
            print('fc mission publish 실패: %s' % e, file=sys.stderr)

    def check(self, items):
        errors, warnings = ml.check_api(items)
        return 200, {'ok': not errors, 'errors': errors, 'warnings': warnings}

    def upload(self, items, name=None, default_alt=None):
        if name is not None and not self._valid_name(name):
            return 400, {'ok': False, 'error': 'bad name'}
        if not self._op.acquire(blocking=False):
            return 409, {'ok': False, 'error': 'busy'}
        try:
            return self._upload(items, name, default_alt)
        finally:
            self._op.release()

    def _upload(self, items, name, default_alt=None):
        # 1. 시동 확인
        try:
            m, hb = self._open()
        except ml.NoHeartbeat:
            return 503, {'ok': False, 'error': 'no heartbeat'}
        except Exception as e:
            return 502, {'ok': False, 'error': str(e)}
        try:
            if ml.is_armed(hb):
                return 409, {'ok': False, 'error': 'armed'}
            # 2. 검사
            errors, warnings = ml.check_api(items)
            if errors:
                return 400, {'ok': False, 'error': 'check failed', 'errors': errors,
                             'warnings': warnings}
            plan = ml.api_to_plan_items(items)
            # 3. 이전 미션 — 되돌릴 근거. 못 받으면 올리지 않는다.
            try:
                prev = self._dl(m)
            except ml.MissionError as e:
                return 502, {'ok': False, 'error': '이전 미션을 못 받았다: %s' % e}
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            bak = self.backup_dir / ('mission-%s.plan'
                                     % datetime.now(KST).strftime('%Y%m%d-%H%M%S'))
            bak.write_text(ml.plan_text(prev), encoding='utf-8')
            # 받는 사이 시동이 걸렸을 수 있다 — 쓰기 직전에 마지막 하트비트를 다시 본다.
            last = ml.last_fc_heartbeat(m)
            if last is not None and ml.is_armed(last):
                return 409, {'ok': False, 'error': 'armed'}
            # 4. 업로드 → 5. 같은 연결로 되읽기. 업로드가 실패해도(마지막 ACK 를 잃었을 수 있다) 되읽어 본다.
            try:
                ml.upload(m, plan, self.item_timeout, self.retries,
                          yaw_unspecified=self.yaw_unspecified, log=ml._quiet)
                up_err = None
            except ml.MissionError as e:
                up_err = e
            back = None
            try:
                back = self._dl(m)
                diffs = ml.compare_diffs(plan, back, self.yaw_unspecified)
                self._publish(ml.msgs_to_api(back))
            except ml.MissionError as e:
                diffs = ['되읽기 실패: %s' % e]
        finally:
            m.close()
        if up_err is not None and diffs:
            if back is not None and _same_msgs(prev, back):
                # FC 는 이전 미션 그대로 — 바뀐 것이 없다
                return 502, {'ok': False, 'error': str(up_err), 'backup': str(bak)}
            # 새 미션이 들어갔는지 모른다 — 시도를 기록해 둔다 (미확인)
            res = {'ok': False, 'error': str(up_err), 'unverified': True, 'diffs': diffs, 'backup': str(bak),
                   'note': 'FC 에 새 미션이 들어갔을 수 있다 — 미션을 다시 읽어 확인해라'}
            res.update(self._record(plan, name, len(prev), None, default_alt))
            return 502, res
        # 6. 기록 (업로드 응답을 잃었어도 되읽기가 새 미션과 같으면 성공이다)
        res = {'ok': True, 'readback_ok': not diffs, 'diffs': diffs, 'prev_count': len(prev),
               'backup': str(bak), 'warnings': warnings}
        res.update(self._record(plan, name, len(prev), not diffs, default_alt))
        return 200, res

    def _record(self, plan, name, prev_n, same, default_alt=None):
        if name:
            try:
                self.missions_dir.mkdir(exist_ok=True)
                plan_write(self.missions_dir / (name + '.plan'), plan, default_alt)
            except Exception as e:
                return {'commit': None, 'push': 'failed', 'record_error': str(e)}
        row = ('| %s | `%s` | %s (SHADEX) | 미션 `%s` | %d개 → **%d개** | '
               'SHADEX 업로드, 되읽기 %s |'
               % (datetime.now(KST).strftime('%Y-%m-%d %H:%M'), self.hostname,
                  self.link_kind(), name or '이름 없음', prev_n, len(plan),
                  '일치' if same else '불일치' if same is False else '실패 — **미확인** (응답 못 받음)'))
        return self._commit(row, 'fc: mission upload %s (SHADEX)%s' % (name or 'unnamed', '' if same is not None
                                                                         else ' - unverified'),
                            paths=('missions/%s.plan' % name,) if name else ())

    def _commit(self, row, msg, paths=()):
        """FC_CHANGELOG 표에 row 를 넣고 커밋 → push 대기열. 커밋에는 여기서 바꾼 경로만 들어간다
        (index 에 다른 것이 올라가 있어도)."""
        files = ['FC_CHANGELOG.md', *paths]
        try:
            insert_changelog_row(self.repo / 'FC_CHANGELOG.md', row)
            for args in (['add', '--', *files], ['commit', '-m', msg, '--', *files]):
                rc, out = self.git(args, self.repo)
                if rc != 0:
                    raise RuntimeError('git %s: %s' % (args[0], out[-300:]))
            rc, out = self.git(['rev-parse', '--short', 'HEAD'], self.repo)
            commit = out.strip() if rc == 0 else None
        except Exception as e:
            return {'commit': None, 'push': 'failed', 'record_error': str(e)}
        return {'commit': commit, 'push': self.push.add()}

    # ── missions/ ──
    @staticmethod
    def _valid_name(name):
        return isinstance(name, str) and NAME_RE.fullmatch(name) is not None

    def list_missions(self):
        out = []
        for f in sorted(self.missions_dir.glob('*.plan')):
            if not NUM_RE.match(f.name):
                continue
            try:
                info = plan_info(f)
            except Exception:
                info = {'count': None}
            out.append(dict(info, name=f.stem))
        return 200, out

    def load_mission(self, name):
        if not self._valid_name(name):
            return 400, {'ok': False, 'error': 'bad name'}
        f = self.missions_dir / (name + '.plan')
        if not f.is_file():
            return 404, {'ok': False, 'error': 'not found'}
        try:
            items = ml.plan_items_to_api(ml.load_plan(f))
            default_alt = json.loads(f.read_text(encoding='utf-8'))['mission'].get(DEF_ALT_KEY)
        except Exception as e:
            return 500, {'ok': False, 'error': str(e)}
        return 200, {'ok': True, 'name': name, 'items': items, 'default_alt': default_alt}

    def save_mission(self, name, items, default_alt=None):
        if not self._valid_name(name):
            return 400, {'ok': False, 'error': 'bad name'}
        errors, _ = ml.validate_api(items)
        if errors or not items:
            return 400, {'ok': False, 'error': 'bad items', 'errors': errors or ['항목이 없다']}
        self.missions_dir.mkdir(exist_ok=True)
        if not (self.missions_dir / (name + '.plan')).is_file():
            nums = [int(NUM_RE.match(f.name).group(1))
                    for f in self.missions_dir.glob('*.plan') if NUM_RE.match(f.name)]
            name = '%02d-%s' % (max(nums, default=0) + 1, NUM_RE.sub('', name) or name)
        plan_write(self.missions_dir / (name + '.plan'), ml.api_to_plan_items(items), default_alt)
        return 200, {'ok': True, 'name': name}

    def delete_mission(self, name):
        if not self._valid_name(name):
            return 400, {'ok': False, 'error': 'bad name'}
        f = self.missions_dir / (name + '.plan')
        if not f.is_file():
            return 404, {'ok': False, 'error': 'not found'}
        f.unlink()
        return 200, {'ok': True}

    def rename_mission(self, name, to):
        """번호는 그대로, 뒤 이름만 바꾼다."""
        mt = NUM_RE.match(name) if self._valid_name(name) else None
        body = NUM_RE.sub('', to) if isinstance(to, str) else ''
        if not mt or not self._valid_name(body):
            return 400, {'ok': False, 'error': 'bad name'}
        f, new = self.missions_dir / (name + '.plan'), mt.group(0) + body
        if not f.is_file():
            return 404, {'ok': False, 'error': 'not found'}
        if (self.missions_dir / (new + '.plan')).exists():
            return 409, {'ok': False, 'error': 'exists'}
        f.rename(self.missions_dir / (new + '.plan'))
        return 200, {'ok': True, 'name': new}

    # ── FC 세팅 (FC_PARAMS) ──
    def get_params(self):
        if not self._op.acquire(blocking=False):
            return 409, {'ok': False, 'error': 'busy'}
        try:
            try:
                m, _ = self._open()
            except ml.NoHeartbeat:
                return 503, {'ok': False, 'error': 'no heartbeat'}
            try:
                vals = {n: ml.read_param(m, n, self.item_timeout, self.retries) for n in FC_PARAMS}
            finally:
                m.close()
            return 200, {'ok': True, 'values': vals}
        except Exception as e:
            return 502, {'ok': False, 'error': str(e)}
        finally:
            self._op.release()

    def set_params(self, values):
        if not isinstance(values, dict) or not values:
            return 400, {'ok': False, 'error': 'need {"values":{...}}'}
        for n, v in values.items():
            lim = FC_PARAMS.get(n)
            if lim is None:
                return 400, {'ok': False, 'error': '허용 안 된 파라미터: %s' % n}
            if not ml._is_num(v) or not lim[0] <= v <= lim[1]:
                return 400, {'ok': False, 'error': '%s 는 %g~%g' % (n, lim[0], lim[1])}
        if not self._op.acquire(blocking=False):
            return 409, {'ok': False, 'error': 'busy'}
        try:
            return self._set_params(values)
        finally:
            self._op.release()

    def _set_params(self, values):
        try:
            m, hb = self._open()
        except ml.NoHeartbeat:
            return 503, {'ok': False, 'error': 'no heartbeat'}
        except Exception as e:
            return 502, {'ok': False, 'error': str(e)}
        changed = {}
        try:
            if ml.is_armed(hb):
                return 409, {'ok': False, 'error': 'armed'}
            try:
                prev = {n: ml.read_param(m, n, self.item_timeout, self.retries) for n in values}
                last = ml.last_fc_heartbeat(m)
                if last is not None and ml.is_armed(last):
                    return 409, {'ok': False, 'error': 'armed'}
                for n, v in values.items():
                    if abs(prev[n] - v) > 1e-4:
                        try:
                            ml.set_param(m, n, v, self.item_timeout, self.retries)
                        except ml.MissionError:
                            # 쓰기 응답(PARAM_VALUE)만 잃었을 수 있다 — 되읽어 바뀌었으면 들어간 것이다
                            try:
                                got = ml.read_param(m, n, self.item_timeout, self.retries)
                            except ml.MissionError:
                                got = None
                            if got is None or abs(got - prev[n]) <= 1e-4:
                                raise
                            changed[n] = (prev[n], got)
                            continue
                        changed[n] = (prev[n], v)
                if not changed:
                    return 200, {'ok': True, 'values': prev, 'changed': []}
                ml.save_params(m, self.item_timeout, self.retries)
                back = {n: ml.read_param(m, n, self.item_timeout, self.retries) for n in values}
            except ml.MissionError as e:
                # 일부만 들어갔을 수 있다 — 들어간 것은 기록한다
                if changed:
                    self._params_record(changed, False)
                return 502, {'ok': False, 'error': str(e), 'changed': sorted(changed)}
        finally:
            m.close()
        same = all(abs(back[n] - values[n]) <= 1e-4 for n in values)
        res = {'ok': True, 'values': back, 'changed': sorted(changed), 'readback_ok': same}
        res.update(self._params_record(changed, same))
        return 200, res

    # ── 피토 보정 ── FC 표준 절차(MAV_CMD_PREFLIGHT_CALIBRATION param6=2). 🔴 FC 값을 바꾼다.
    #    FC 는 실패·불기 시간 초과면 SENS_DPRES_OFF 를 0 으로 지운다 — 이전 값으로 되돌린다.
    def pitot_state(self):
        return 200, dict(self._pitot)

    def pitot_start(self):
        if not self._op.acquire(blocking=False):
            return 409, {'ok': False, 'error': 'busy'}
        self._pitot = {'state': 'start'}
        threading.Thread(target=self._pitot_run, daemon=True).start()
        return 200, dict(self._pitot)

    def _pitot_run(self):
        st = self._pitot
        try:
            m, hb = self._open()
            try:
                self._pitot_do(m, hb, st)
            finally:
                m.close()
        except Exception as e:
            st.update(state='failed', error=str(e) or 'error')
        finally:
            self._op.release()

    def _pitot_do(self, m, hb, st):
        if ml.is_armed(hb):
            st.update(state='failed', error='armed', restored=True)
            return
        prev = ml.read_param(m, PITOT_PARAM, self.item_timeout, self.retries)
        last = ml.last_fc_heartbeat(m)
        if last is not None and ml.is_armed(last):
            st.update(state='failed', error='armed', restored=True)
            return
        st['prev'] = prev
        m.mav.command_long_send(m.target_system, m.target_component, ml.MAV.MAV_CMD_PREFLIGHT_CALIBRATION, 0,
                                0, 0, 0, 0, 0, 2, 0)
        t0, started, end = time.monotonic(), False, None
        while end is None:
            now = time.monotonic() - t0
            if now > (PITOT_TIMEOUT if started else PITOT_START_S):
                end = 'timeout'
                break
            msg = ml._recv(m, ['STATUSTEXT', 'SCALED_PRESSURE', 'COMMAND_ACK'], 0.3)
            if msg is None:
                continue
            t = msg.get_type()
            if t == 'SCALED_PRESSURE':
                if msg.temperature_press_diff:
                    st['temp'] = round(msg.temperature_press_diff / 100, 1)
            elif t == 'COMMAND_ACK':
                if (msg.command == ml.MAV.MAV_CMD_PREFLIGHT_CALIBRATION and not started
                        and msg.result not in (ml.MAV.MAV_RESULT_ACCEPTED, ml.MAV.MAV_RESULT_IN_PROGRESS)):
                    end = 'denied'
            else:
                end, started = self._pitot_text(str(msg.text), st, started)
        if end == 'done':
            time.sleep(0.5)                  # FC 가 값을 쓰고 저장할 틈
            new = ml.read_param(m, PITOT_PARAM, self.item_timeout, self.retries)
            st.update(state='done', new=new)
            self._pitot_record(prev, new, st.get('temp'))
            return
        restored = not started or self._pitot_restore(m, prev)
        st.update(state='failed', error=end, restored=restored)

    @staticmethod
    def _pitot_text(text, st, started):
        """STATUSTEXT 한 줄 → (끝난 이유 또는 None, 시작됐나). 문구는 PX4 airspeed_calibration.cpp."""
        if 'calibration started' in text:
            st['state'] = 'measure'
            return None, True
        if 'calibration done' in text:
            return 'done', started
        if 'calibration failed' in text or 'calibration cancelled' in text:
            return 'failed', started
        if 'Blow into front' in text:
            st['state'] = 'blow'
        p = re.search(r'progress <(\d+)>', text)
        if p:
            st['progress'] = int(p.group(1))
        p = re.search(r'got (-?\d+)', text)
        if p:
            st['pressure'] = int(p.group(1))
        return None, started

    def _pitot_restore(self, m, prev):
        try:
            cur = ml.read_param(m, PITOT_PARAM, self.item_timeout, self.retries)
            if abs(cur - prev) > 1e-4:
                ml.set_param(m, PITOT_PARAM, prev, self.item_timeout, self.retries)
                ml.save_params(m, self.item_timeout, self.retries)
            return abs(ml.read_param(m, PITOT_PARAM, self.item_timeout, self.retries) - prev) <= 1e-4
        except ml.MissionError:
            return False

    def _pitot_record(self, prev, new, temp):
        """FC_CHANGELOG 에 한 줄 — 커밋·푸시는 안 한다 (사용자 결정, 2026-11-09)."""
        fmt = lambda v: ('%.4f' % v).rstrip('0').rstrip('.')
        try:
            insert_changelog_row(self.repo / 'FC_CHANGELOG.md', '| %s | `%s` | %s (SHADEX) | `%s` | `%s` → **`%s`** | 피토 보정%s |' % (
                datetime.now(KST).strftime('%Y-%m-%d %H:%M'), self.hostname, self.link_kind(), PITOT_PARAM,
                fmt(prev), fmt(new), ', 센서 %.1f °C' % temp if temp is not None else ''))
        except (OSError, RuntimeError) as e:
            self._pitot['log_error'] = str(e)

    def _params_record(self, changed, same):
        fmt = lambda v: ('%.2f' % v).rstrip('0').rstrip('.')
        row = ('| %s | `%s` | %s (SHADEX) | %s | %s | SHADEX 미션 세팅, 저장·되읽기 %s |'
               % (datetime.now(KST).strftime('%Y-%m-%d %H:%M'), self.hostname, self.link_kind(),
                  ' · '.join('`%s`' % n for n in changed),
                  ' / '.join('`%s` → **`%s`**' % (fmt(a), fmt(b)) for a, b in changed.values()),
                  '일치' if same else '불일치'))
        return self._commit(row, 'fc: %s (SHADEX)' % ', '.join(
            '%s %s -> %s' % (n, fmt(a), fmt(b)) for n, (a, b) in changed.items()), paths=())
