#!/bin/bash
# LTE 우선 — LTE 로 인터넷이 되면 와이파이를 끄고, LTE 가 1분 이상 끊기면 와이파이를 켠다.
# LTE 확인은 동글(enx*) 에 묶은 ping 이다. 와이파이가 기본 경로여도 LTE 만 따로 본다.
# 시동 중이거나 시동 상태를 모르면(트래커가 FC 를 못 봄) 와이파이를 켜지도 끄지도 않는다 — 비행 중 LTE 는
# 4~9초씩 멈췄다 풀리는데(2026-11-27), 그때마다 wlan0 을 켜고 끄면 Tailscale 이 경로를 다시 잡고
# wlan0 의 Osmo Nano 영상(dji-osmo)도 끊긴다. wlan0 이 Nano 에 붙어 있으면 지상에서도 내리지 않는다.
TARGET=${LTE_CHECK_IP:-1.1.1.1}
TRACKER=${LTE_TRACKER:-http://127.0.0.1:4400}
DOWN_S=60       # LTE 가 이만큼 끊기면 와이파이를 켠다
UP_N=3          # LTE ping 이 연속 이만큼 되면 와이파이를 끈다

wifi=unknown
ok=0
last_ok=$(date +%s)

# 시동 꺼짐이 확인될 때만 참 (트래커가 FC 를 보고 있고 armed=false).
disarmed() {
  [ "$(curl -s -m 0.8 "$TRACKER/api/state?track=0" | jq -r 'if .live then (.d.armed // false | tostring) else "unknown" end' 2>/dev/null)" = false ]
}
on_camera() {   # wlan0 이 Osmo Nano AP(192.168.2.0/24) 에 붙어 있다
  ip -4 addr show wlan0 2>/dev/null | grep -q 'inet 192\.168\.2\.'
}

wifi_on() {
  ip link set wlan0 up
  systemctl start netplan-wpa-wlan0.service
  wifi=on
  logger -t lte-failover "LTE ${DOWN_S}s+ down - wifi on"
}
wifi_off() {
  if on_camera; then
    wifi=off
    logger -t lte-failover "LTE up - wlan0 is on the Osmo Nano, left up"
    return
  fi
  systemctl stop netplan-wpa-wlan0.service
  ip link set wlan0 down
  wifi=off
  logger -t lte-failover "LTE up - wifi off"
}

while true; do
  dev=$(ls /sys/class/net | grep '^enx' | head -1)
  if [ -n "$dev" ] && ping -I "$dev" -c1 -W1 -q "$TARGET" >/dev/null 2>&1; then
    ok=$((ok + 1))
    last_ok=$(date +%s)
  else
    ok=0
  fi
  if [ $ok -ge $UP_N ] && [ "$wifi" != off ]; then
    disarmed && wifi_off
  elif [ $(( $(date +%s) - last_ok )) -ge $DOWN_S ] && [ "$wifi" != on ]; then
    disarmed && wifi_on
  fi
  sleep 1
done
