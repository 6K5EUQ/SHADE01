#!/usr/bin/env bash
# SHADEX 를 소스에서 직접 실행한다 (BEWEX 방식). `git pull` 이 곧 업데이트다.
# GUI 아이콘 실행은 로그인 셸(nvm)을 안 읽으므로 node 경로를 여기서 찾는다.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/app"

if ! command -v node >/dev/null 2>&1; then
  NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
  node_bin=""
  if [ -s "$NVM_DIR/alias/default" ]; then
    ver="$(cat "$NVM_DIR/alias/default")"
    cand="$(ls -d "$NVM_DIR/versions/node/v${ver}"* 2>/dev/null | sort -V | tail -1 || true)"
    [ -n "$cand" ] && node_bin="$cand/bin"
  fi
  if [ -z "$node_bin" ]; then
    cand="$(ls -d "$NVM_DIR"/versions/node/v* 2>/dev/null | sort -V | tail -1 || true)"
    [ -n "$cand" ] && node_bin="$cand/bin"
  fi
  [ -n "$node_bin" ] && export PATH="$node_bin:$PATH"
fi

if ! command -v node >/dev/null 2>&1; then
  echo "실패: node를 찾을 수 없습니다. Node.js(또는 nvm)를 설치하세요." >&2
  exit 1
fi

cd "$APP"
# Claude Code·VS Code 터미널은 ELECTRON_RUN_AS_NODE=1 을 물려준다 — 그대로면 electron 이 창 없이 node 로 돈다.
unset ELECTRON_RUN_AS_NODE

if [ ! -x node_modules/.bin/electron ]; then
  echo "의존성 설치 중... (npm ci)"
  npm ci || npm install
fi

exec node_modules/.bin/electron main.js "$@"
