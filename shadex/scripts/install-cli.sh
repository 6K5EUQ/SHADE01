#!/usr/bin/env bash
# `shadex` 명령을 ~/.local/bin 에 심볼릭 링크로 건다 — 저장소 소스를 직접 실행하므로 `git pull` 이 곧 업데이트다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$HOME/.local/bin"

chmod +x "$ROOT/scripts/shadex"
mkdir -p "$BIN"
ln -sfn "$ROOT/scripts/shadex" "$BIN/shadex"

echo "shadex → $ROOT/scripts/shadex"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "PATH 에 $BIN 이 없다 — ~/.profile 에 추가하라" ;; esac
