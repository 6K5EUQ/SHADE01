#!/bin/bash
# LTE 우선 — LTE 로 인터넷이 되면 와이파이를 끄고, LTE 가 5초 이상 끊기면 와이파이를 켠다.
# LTE 확인은 동글(enx*) 에 묶은 ping 이다. 와이파이가 기본 경로여도 LTE 만 따로 본다.
TARGET=${LTE_CHECK_IP:-1.1.1.1}
DOWN_S=5        # LTE 가 이만큼 끊기면 와이파이를 켠다
UP_N=3          # LTE ping 이 연속 이만큼 되면 와이파이를 끈다

wifi=unknown
ok=0
last_ok=$(date +%s)

wifi_on() {
  ip link set wlan0 up
  systemctl start netplan-wpa-wlan0.service
  wifi=on
  logger -t lte-failover "LTE ${DOWN_S}s+ down - wifi on"
}
wifi_off() {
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
    wifi_off
  elif [ $(( $(date +%s) - last_ok )) -ge $DOWN_S ] && [ "$wifi" != on ]; then
    wifi_on
  fi
  sleep 1
done
