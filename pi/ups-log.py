#!/usr/bin/env python3
"""기체 Pi5 상태 기록 — 1초마다 UPS 전압·잔량·외부 전원, CPU 온도·사용률, RAM 사용률을 날짜별 CSV 로 남긴다.

    /var/log/shade-ups/YYYY-MM-DD.csv   (KST 날짜, 지난 날은 .csv.gz 로 압축, KEEP_DAYS 지나면 지운다)

열: time(KST) · volt(UPS 셀 V) · pct(잔량 %) · ext(외부 전원 1/0, GPIO6) · state · cpu_c · cpu_pct · ram_pct
    · ext5v (Pi5 입력 5 V = UPS 승압 출력, PMIC EXT5V_V, 2026-11-17 추가, 맨 뒤 열)
state: bat = 외부 전원 없음(배터리로 동작) · full = 외부 전원 + 4.15 V 이상 · chg = 외부 전원 + 충전 중

⚠️ 잔량(pct)은 칩 추정이라 틀어질 때가 있다(2026-11-06 두 번) — 판단은 전압으로 한다.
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
FULL_V = 4.15
HEADER_OLD = 'time,volt,pct,ext,state,cpu_c,cpu_pct,ram_pct'
HEADER = HEADER_OLD + ',ext5v'


def gauge_word(fd, reg):
    os.write(fd, bytes([reg]))
    b = os.read(fd, 2)
    return (b[0] << 8) | b[1]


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


def housekeep(today):
    """지난 날 CSV 를 압축하고 KEEP_DAYS 지난 것을 지운다."""
    cut = (datetime.now(KST) - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
    for n in os.listdir(LOG_DIR):
        day = n[:10]
        p = os.path.join(LOG_DIR, n)
        if day < cut:
            os.remove(p)
        elif n.endswith('.csv') and day != today:
            with open(p, 'rb') as src, gzip.open(p + '.gz', 'wb') as dst:
                shutil.copyfileobj(src, dst)
            os.remove(p)


def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    subprocess.run(['pinctrl', 'set', PLD_PIN, 'ip', 'pn'], capture_output=True)
    fd = os.open(I2C_DEV, os.O_RDWR)
    fcntl.ioctl(fd, I2C_SLAVE, GAUGE)
    day, out = None, None
    prev = cpu_times()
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
            if not new:                    # a day file started before the ext5v column: new header, old rows keep an empty ext5v
                with open(path) as fh:
                    lines = fh.read().splitlines()
                if lines and lines[0] == HEADER_OLD:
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
        ext = ext_power()
        cur = cpu_times()
        dt, di = cur[0] - prev[0], cur[1] - prev[1]
        prev = cur
        cpu = 100.0 * (1 - di / dt) if dt else 0.0
        state = '' if ext is None else 'bat' if ext == 0 else 'full' if volt and volt >= FULL_V else 'chg'
        f = lambda v, p: '' if v is None else ('%.' + str(p) + 'f') % v
        out.write('%s,%s,%s,%s,%s,%.1f,%.1f,%.1f,%s\n' % (
            now.strftime('%H:%M:%S'), f(volt, 3), f(pct, 1), '' if ext is None else ext, state,
            cpu_temp(), cpu, ram_pct(), f(ext5v(), 3)))


if __name__ == '__main__':
    main()
