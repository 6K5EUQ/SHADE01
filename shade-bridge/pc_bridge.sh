#!/usr/bin/env bash
# FC 를 USB 로 직결한 PC 에서 실행한다. 스트림은 이 PC 의 트래커(→ 웹)로만 보낸다.
#
#   ./pc_bridge.sh
#
# raspb1 이 FC USB 를 잡고 있으면 이 스크립트는 쓰지 않는다 (FC USB 는 하나뿐).
# 펌웨어 작업 등으로 raspb1 USB 를 뽑고 PC 에 직결했을 때만 쓴다.

set -u

# 중계 대상. 자기 자신(브리지가 쥔 주소:포트)이 들어 있어도 mav_bridge.py 가 빼고 시작한다 —
# 안 빼면 FC 출력이 자기 소켓으로 돌아와 FC 로 되쓰인다. 목록은 내 Tailscale 주소를 찾는 데도 쓰인다.
# 🔴 다른 PC 의 QGC·트래커로는 안 보낸다 (2026-10-12). ku-dgs1·rim·gram 으로 같은
#    스트림을 복사하던 것이 LTE 동글 뒤에서 Tokyo 중계(DERP)를 타 상행 ~186 KB/s
#    (시간당 ~670 MB)를 먹었다. 웹(shade01.shade-signals.com)이 보는 창이고,
#    QGC 는 rim3 에서 직접 본다.
TARGETS=(
  127.0.0.1:14551        # 이 PC 의 라이브 트래킹 (./qgc live on 14551) → livepush → 웹
)

# 왜 14550 이 아니라 14551 인가 — 브리지 자신이 14550 을 쥔다 (rim3 에서 실제로 그랬다).
# 14551 은 전부 **읽기 전용 트래커**다 — 그쪽에서 FC 로 돌아오는 바이트가 없다.
# 🔴 그 단방향을 **브리지가 강제한다** (2026-09-17). mav_bridge.py 의
#    READONLY_PORTS 가 14551 에서 온 UDP 를 FC 로 안 보낸다. 허용 목록은
#    IP 기준이라 트래커가 같은 호스트에 있으면 그것만으로는 못 막는다.
# 받는 쪽이 없으면 커널이 조용히 버리므로, 트래커를 안 켠 PC 에도 무해하다.

BRIDGE="$(dirname "$0")/mav_bridge.py"

if [[ ! -f "$BRIDGE" ]]; then
  echo "mav_bridge.py 를 못 찾았다: $BRIDGE" >&2
  exit 1
fi

# FC 시리얼 — 이 기체의 FC(Pixhawk 6C)만 잡는다. USB id 로 고른다.
# 🔴 ttyACM0 을 그대로 잡지 마라 — 무엇이 꽂히든 잡아 그 텔레메트리가 이 기체의
#    라이브·기록·웹으로 섞인다.
# 🔴 찾은 경로를 MAV_SERIAL 로 박아 넘기지 마라. FC 는 켜질 때마다 부트로더 이름
#    (usb-Auterion_PX4_BL_FMU_v6C.x) 으로 먼저 잡혔다가 PX4_FMU_v6C.x 로 바뀐다.
#    박아 넘기면 브리지가 사라진 이름만 다시 열어 영영 못 붙는다 (2026-10-10).
#    MAV_SERIAL 을 안 주면 브리지가 열 때마다 by-id 패턴으로 다시 찾는다.
# 없으면 꽂힐 때까지 조용히 기다린다 (서비스가 재시작 루프를 돌지 않게).
PORT="${MAV_SERIAL:-}"
PROBE="$PORT"
waited=0
while [[ -z "$PROBE" ]]; do
  for p in /dev/serial/by-id/usb-Auterion*v6C*-if00; do
    [[ -e "$p" && "$p" != *_BL_* ]] && PROBE="$p" && break
  done
  if [[ -z "$PROBE" ]]; then
    [[ $waited -eq 0 ]] && echo "FC(Pixhawk 6C) 기다리는 중 — ls /dev/serial/by-id/" >&2
    waited=1
    sleep 3
  fi
done

if ! [[ -r "$PROBE" && -w "$PROBE" ]]; then
  echo "$PROBE 에 접근 권한이 없다. dialout 그룹에 들어가야 한다:" >&2
  echo "  sudo usermod -aG dialout \$USER   # 후 재로그인" >&2
  exit 1
fi

echo "FC: ${PORT:-$PROBE (열 때마다 by-id 패턴으로 다시 찾는다)}"
echo "중계 대상: ${TARGETS[*]}"
echo "종료: Ctrl-C"
echo

if [[ -n "$PORT" ]]; then export MAV_SERIAL="$PORT"; else unset MAV_SERIAL; fi
exec python3 "$BRIDGE" "${TARGETS[@]}"
