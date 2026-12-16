#!/usr/bin/env bash
# 서버에서 실행한다:  ssh ku@<서버> 'cd ~/SHADE01 && ./web/deploy/deploy.sh'
#
# 🔴 kill / fuser -k 를 쓰지 마라. 유닛이 Restart=always 라 kill 해도 곧 되살아난다.
#    반드시 systemctl 로만 다룬다.
set -euo pipefail

cd "$(dirname "$0")/../.."          # 리포 루트
# 공개 주소로 묻는 healthcheck 에 Cloudflare Access 서비스 토큰 헤더를 붙인다 — 토큰이 없으면 그냥 curl
# shellcheck source=../../tools/access/cf-access.sh
. tools/access/cf-access.sh
OLD=$(git rev-parse --short HEAD)

git fetch --quiet
git pull --ff-only
NEW=$(git rev-parse --short HEAD)
if [ "$OLD" = "$NEW" ]; then
  echo "변화 없음 ($NEW)"
else
  echo "$OLD → $NEW"
fi

# 파서나 추출기가 바뀌면 캐시 지문이 달라져 서버가 알아서 다시 굽는다.
sudo systemctl restart lab-shade01
# 재생 백엔드(mav_live.py, :4401)는 파이썬이라 자기 코드를 다시 읽지 않는다 —
# web/live/ 를 고쳤으면 이것도 재시작해야 웹 재생에 반영된다 (2026-09-06).
systemctl --user restart shade-playback 2>/dev/null || echo "shade-playback 유닛 없음 — web/live/README 'Lab server playback service'"
sleep 2
systemctl is-active lab-shade01
systemctl --user is-active shade-playback 2>/dev/null || true

# 🔴 곧바로 물으면 502 가 난다. 파서를 고친 배포에서는 캐시를 통째로 다시 굽느라
#    listen 까지 시간이 걸린다 (실측: 로그 67개에 약 7초). 그동안은 터널이
#    붙을 곳이 없어 502 다 — 실패가 아니라 아직 준비 중인 것이다.
echo -n "healthcheck "
for i in $(seq 1 20); do
  code=$(cf_access_curl -s -o /dev/null -w '%{http_code}' "https://shade01.shade-signals.com/api/health" || true)
  [ "$code" = "200" ] && break
  echo -n "."
  sleep 3
done
echo " $code"
[ "$code" = "200" ] || {
  echo "❌ 60초 안에 200 이 안 나왔다"
  systemctl status lab-shade01 --no-pager -n 10 || true
  tail -20 /home/ku/shade01-data/server.log || true
  exit 1
}
cf_access_curl -s https://shade01.shade-signals.com/api/health
echo
