#!/usr/bin/env python3
"""기체 Pi5 상태 기록 — 1초마다 UPS 전압·잔량·외부 전원, CPU 온도·사용률, RAM 사용률을 날짜별 CSV 로 남긴다.

    /var/log/shade-ups/YYYY-MM-DD.csv   (KST 날짜, 지난 날은 .csv.gz 로 압축, KEEP_DAYS 지나면 지운다)

열: time(KST) · volt(UPS 셀 V) · pct(잔량 %) · ext(외부 전원 1/0, GPIO6) · state · cpu_c · cpu_pct · ram_pct
    · ext5v (Pi5 입력 5 V, PMIC EXT5V_V, 2026-11-17)
    · load1 (1분 부하) · throttled (vcgencmd get_throttled, 0x0=정상, 저전압·과열 스로틀 비트) · disk_gb (녹화 파티션 여유 GB) — 2026-11-28 추가, 맨 뒤 세 열
state: bat = 외부 전원 없음(배터리로 동작) · chg = 외부 전원 + 충전 중 · hold = 외부 전원 + 충전 꺼 둠 (CHG_OFF_PCT 도달)
       (2026-11-30 까지는 full = 외부 전원 + 4.15 V 이상 — 충전 중에도 4.20 V 라 틀린 표시였다)

pct 는 칩(MAX17040) 잔량이다. 충전 중엔 충전기가 셀을 4.20 V 에 붙잡아 전압으로는 잔량을 알 수 없다 — 2026-11-30 실측:
4.199 V 고정인 동안 칩은 23→87% 로 고르게 올랐고, 배터리 1시간에 91→61% 로 고르게 내려갔다.
⚠️ Pi 가 완전히 꺼졌다 켜지면 칩이 전압으로 다시 추정해 한 번 튈 수 있다 (11/30 17:40→17:49 61→26%).
충전 제어 (X1202 GPIO16, 풀업 = 충전 끔 · 풀다운 = 충전 — Geekworm x120x 코드 기준): 실내에서 늘 꽂혀 있어 셀 수명 때문에
칩 잔량이 CHG_OFF_PCT 이상이면 끄고 CHG_ON_PCT 아래로 내려오면 다시 켠다 (공식 스크립트와 같은 판단). 만충이 필요하면 CHG_OFF_PCT 를 올린다.
🔴 I2C 와 GPIO 를 쓰므로 root 로 돈다 (pi/ups-log.service).
"""
import fcntl
import gzip
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
LOG_DIR = os.environ.get('UPS_LOG_DIR', '/var/log/shade-ups')
KEEP_DAYS = 7
I2C_DEV, GAUGE = '/dev/i2c-1', 0x36       # MAX17040 계열 잔량 칩
I2C_SLAVE = 0x0703
PLD_PIN = '6'                              # 외부 전원 감지 (high = 있음)
CHG_PIN = '16'                             # 충전 제어 (풀업 = 끔, 풀다운 = 켬)
CHG_OFF_PCT, CHG_ON_PCT = 90, 80           # 이 잔량 이상이면 충전 끔, 아래로 내려오면 다시 켬
REC_DIR = os.path.expanduser('~shade01/shade-cam/rec')   # 녹화 파티션 여유 공간을 재는 기준
HEADER_OLD = 'time,volt,pct,ext,state,cpu_c,cpu_pct,ram_pct'
HEADER = HEADER_OLD + ',ext5v,load1,throttled,disk_gb'   # load1·throttled·disk_gb 는 2026-11-28 추가(맨 뒤)


def gauge_word(fd, reg):
    os.write(fd, bytes([reg]))
    b = os.read(fd, 2)
    return (b[0] << 8) | b[1]


def set_charge(on):
    subprocess.run(['pinctrl', 'set', CHG_PIN, 'ip', 'pd' if on else 'pu'], capture_output=True)


def ext_power():
    try:
        out = subprocess.run(['pinctrl', 'lev', PLD_PIN], capture_output=True, text=True, timeout=2).stdout.strip()
        return int(out) if out in ('0', '1') else None
    except Exception:
        return None


def ext5v():
    # Pi5 PMIC ADC: the 5 V the UPS boost feeds the Pi (and through it every USB port)
    try:
        out = subprocess.run(['vcgencmd', 'pmic_read_adc', 'EXT5V_V'], capture_output=True, text=True, timeout=1).stdout
        return float(out.rsplit('=', 1)[1].strip().rstrip('V'))
    except Exception:
        return None


def cpu_times():
    f = open('/proc/stat').readline().split()[1:]
    v = [int(x) for x in f]
    return sum(v), v[3] + v[4]            # 전체, idle+iowait


def ram_pct():
    m = {}
    for line in open('/proc/meminfo'):
        k, v = line.split(':', 1)
        m[k] = int(v.split()[0])
    return 100.0 * (1 - m['MemAvailable'] / m['MemTotal'])


def cpu_temp():
    return int(open('/sys/class/thermal/thermal_zone0/temp').read()) / 1000


def load1():
    try:
        return float(open('/proc/loadavg').read().split()[0])     # 1분 부하 평균
    except Exception:
        return None


def throttled():
    # vcgencmd get_throttled 비트: 저전압(0x1)·과열(0x8) 등 스로틀, 비트가 섰던 적(상위 16비트)까지. 0x0 = 정상.
    try:
        out = subprocess.run(['vcgencmd', 'get_throttled'], capture_output=True, text=True, timeout=1).stdout
        return out.split('=', 1)[1].strip()
    except Exception:
        return None


def disk_free_gb():
    # 녹화가 쌓이는 파티션의 남은 공간(GB) — 차면 녹화가 멈춘다.
    for path in (REC_DIR, '/'):
        try:
            s = os.statvfs(path)
            return s.f_bavail * s.f_frsize / 1e9
        except OSError:
            continue
    return None


def housekeep(today):
    """지난 날 CSV 를 압축하고 KEEP_DAYS 지난 것을 지운다."""
    cut = (datetime.now(KST) - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
    for n in os.listdir(LOG_DIR):
        day = n[:10]
        p = os.path.join(LOG_DIR, n)
        if day < cut:
            os.remove(p)
        elif n.endswith('.csv') and day < today:   # 과거 날짜만 (시계가 과거로 틀어진 부팅에 오늘·미래 파일을 건드리지 않게)
            gz = p + '.gz'
            # 같은 날 .gz 를 덮어쓰지 않는다 — 이어붙인다(멀티 멤버 gzip, zcat 이 이어 읽는다). 하루 두 번 부팅해도 안 지워진다.
            with open(p, 'rb') as src, gzip.open(gz, 'ab' if os.path.exists(gz) else 'wb') as dst:
                shutil.copyfileobj(src, dst)
            os.remove(p)


def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    subprocess.run(['pinctrl', 'set', PLD_PIN, 'ip', 'pn'], capture_output=True)
    fd = os.open(I2C_DEV, os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE, GAUGE)
    day, out = None, None
    prev = cpu_times()
    charging = True
    set_charge(charging)
    nxt = time.monotonic()
    while True:
        nxt += 1.0
        time.sleep(max(0.0, nxt - time.monotonic()))
        now = datetime.now(KST)
        if now.strftime('%Y-%m-%d') != day:
            if out:
                out.close()
            day = now.strftime('%Y-%m-%d')
            housekeep(day)
            path = os.path.join(LOG_DIR, day + '.csv')
            new = not os.path.exists(path)
            if not new:                    # a day file started with fewer columns: new header, old rows keep the new columns empty
                with open(path) as fh:
                    lines = fh.read().splitlines()
                if lines and lines[0] != HEADER and HEADER.startswith(lines[0] + ','):
                    lines[0] = HEADER
                    with open(path + '.tmp', 'w') as fh:
                        fh.write('\n'.join(lines) + '\n')
                    os.replace(path + '.tmp', path)
            out = open(path, 'a', buffering=1)
            if new:
                out.write(HEADER + '\n')
        try:
            volt = (gauge_word(fd, 0x02) >> 4) * 1.25 / 1000
            pct = gauge_word(fd, 0x04) / 256
        except OSError:
            volt = pct = None
        if pct is not None and (charging and pct >= CHG_OFF_PCT or not charging and pct < CHG_ON_PCT):
            charging = not charging
            set_charge(charging)
        ext = ext_power()
        cur = cpu_times()
        dt, di = cur[0] - prev[0], cur[1] - prev[1]
        prev = cur
        cpu = 100.0 * (1 - di / dt) if dt else 0.0
        state = '' if ext is None else 'bat' if ext == 0 else 'chg' if charging else 'hold'
        f = lambda v, p: '' if v is None else ('%.' + str(p) + 'f') % v
        out.write('%s,%s,%s,%s,%s,%.1f,%.1f,%.1f,%s,%s,%s,%s\n' % (
            now.strftime('%H:%M:%S'), f(volt, 3), f(pct, 1), '' if ext is None else ext, state,
            cpu_temp(), cpu, ram_pct(), f(ext5v(), 3),
            f(load1(), 2), throttled() or '', f(disk_free_gb(), 1)))


if __name__ == '__main__':
    main()
