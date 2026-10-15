#!/usr/bin/env bash
# SHADEX 를 앱 메뉴·바탕화면 아이콘으로 설치한다 (BEWEX 방식).
# 아이콘은 이 저장소의 소스를 직접 실행한다(scripts/shadex-run.sh) — `git pull` 이 곧 업데이트다.
set -euo pipefail
# 사용: install-desktop.sh            rim3 (기체와 양방향)
#       install-desktop.sh --viewer   ku·gram (rim3 가 보내 주는 것을 보기만)
ROLE=master
[ "${1:-}" = "--viewer" ] && ROLE=viewer

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$ROOT/.." && pwd)"
RUNNER="$ROOT/scripts/shadex-run.sh"
APPS_DIR="$HOME/.local/share/applications"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"

chmod +x "$RUNNER"

# 아이콘: web/public 의 png 중 가장 큰 것
ICON="$(ls -S "$REPO"/web/public/*.png 2>/dev/null | head -1 || true)"

mkdir -p "$APPS_DIR"
DESKTOP_FILE="$APPS_DIR/shadex.desktop"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=SHADEX$([ "$ROLE" = viewer ] && echo ' (보기)')
Comment=SHADE01 지상국
Exec=env SHADEX_ROLE=$ROLE $RUNNER
Path=$ROOT
Icon=$ICON
Terminal=false
Categories=Utility;
StartupNotify=true
EOF
chmod +x "$DESKTOP_FILE"

if [ -d "$DESKTOP_DIR" ]; then
  cp -f "$DESKTOP_FILE" "$DESKTOP_DIR/shadex.desktop"
  chmod +x "$DESKTOP_DIR/shadex.desktop"
  gio set "$DESKTOP_DIR/shadex.desktop" metadata::trusted true 2>/dev/null || true
fi

echo "SHADEX 설치 완료"
echo "  실행명령 : $RUNNER"
echo "  앱 메뉴  : $DESKTOP_FILE"
[ -d "$DESKTOP_DIR" ] && echo "  바탕화면 : $DESKTOP_DIR/shadex.desktop"
echo "아이콘이 '실행 안 됨'으로 나오면: 우클릭 → '실행 허용(Allow Launching)'"
