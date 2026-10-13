#!/usr/bin/env python3
"""FC SD 의 /fs/microsd/etc/logging/logger_topics.txt 를 올리거나 지운다.

    push <파일>   — 올리고 새 연결로 되읽어 바이트 대조한다
    rm            — 지운다 (기본 토픽 세트로 돌아간다)

🔴 이 파일이 있으면 로거의 기본 토픽 세트를 **대체**한다 (logged_topics.cpp:533).
   dataman 시험이 끝나면 반드시 rm. 브리지·QGC 가 포트를 쥐면 붙지 못한다.
"""
import sys, time
from pymavlink import mavutil, mavftp
from fcport import NO_PORT, find_port, wait_fc_heartbeat

DIR = '/fs/microsd/etc/logging'
REMOTE = DIR + '/logger_topics.txt'


def connect():
    dev = find_port()
    if dev is None:
        sys.exit(NO_PORT)
    m = mavutil.mavlink_connection(dev, baud=115200)
    if not wait_fc_heartbeat(m, 30):
        sys.exit('하트비트 없음')
    hb = m.recv_match(type='HEARTBEAT', blocking=True, timeout=10)
    if hb.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED:
        sys.exit('🔴 ARM 상태다. 중단한다.')
    return m, mavftp.MAVFTP(m, target_system=m.target_system, target_component=m.target_component)


def main():
    mode = sys.argv[1]
    m, f = connect()
    if mode == 'rm':
        f.cmd_rm([REMOTE]); print('rm:', f.process_ftp_reply('RemoveFile', timeout=30))
        return
    local = sys.argv[2]
    f.cmd_mkdir([DIR]); print('mkdir:', f.process_ftp_reply('CreateDirectory', timeout=30))
    f.cmd_put([local, REMOTE]); print('put:', f.process_ftp_reply('CreateFile', timeout=60))
    m.close(); time.sleep(2)
    m, f = connect()
    back = local + '.readback'
    f.cmd_get([REMOTE, back], progress_callback=lambda x: None)
    f.process_ftp_reply('OpenFileRO', timeout=60)
    ok = open(back, 'rb').read() == open(local, 'rb').read()
    print('✅ 바이트 일치' if ok else '🔴 불일치')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
