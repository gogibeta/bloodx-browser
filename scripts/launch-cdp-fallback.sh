#!/bin/sh
# BloodX OPTIONAL external CDP fallback launcher.
#
# The BloodX engine itself is native Blood (engine/ crate) and needs no
# external browser. Run this only if you want the CDP fallback for https
# transport (until native TLS lands), JS execution, media, and challenge
# pages. Any CDP endpoint works; this launches a coherent Chromium-class
# fallback: screen matches the sealed BloodX profile (1920x1080), no
# AutomationControlled webdriver tell, TZ from BLOODX_TIMEZONE, optional
# BLOODX_PROFILE_DIR, BLOODX_PROXY, and BLOODX_HEADED=1.
set -eu

export TZ="${BLOODX_TIMEZONE:-${MOLIPANDA_TIMEZONE:-America/New_York}}"
export BLOODX_CDP_FALLBACK="${BLOODX_CDP_FALLBACK:-127.0.0.1:9223}"
export BLOODX_STEALTH_CDP="$BLOODX_CDP_FALLBACK"
export MOLIPANDA_TIER3_CDP="$BLOODX_CDP_FALLBACK"

PORT="${BLOODX_CDP_FALLBACK##*:}"
HOST="${BLOODX_CDP_FALLBACK%:*}"
[ "$HOST" = "$PORT" ] && PORT="9223" && HOST="127.0.0.1"

if [ -n "${BLOODX_PROFILE_DIR:-}" ]; then
  PROFILE_DIR="$BLOODX_PROFILE_DIR"
elif [ -n "${MOLIPANDA_PROFILE_DIR:-}" ]; then
  PROFILE_DIR="$MOLIPANDA_PROFILE_DIR"
elif [ -d /data/bloodx ] && [ -w /data/bloodx ]; then
  PROFILE_DIR="/data/bloodx/fallback-profile"
else
  PROFILE_DIR="${TMPDIR:-/tmp}/bloodx-fallback-profile"
fi
mkdir -p "$PROFILE_DIR"

CHROME_BIN="${BLOODX_CHROME_BIN:-}"
if [ -z "$CHROME_BIN" ]; then
  for cand in chromium chromium-browser google-chrome google-chrome-stable; do
    if command -v "$cand" >/dev/null 2>&1; then
      CHROME_BIN="$cand"
      break
    fi
  done
fi
if [ -z "$CHROME_BIN" ]; then
  echo "error: no Chromium/Chrome binary found (set BLOODX_CHROME_BIN)" >&2
  exit 1
fi

PROXY="${BLOODX_PROXY:-${MOLIPANDA_PROXY:-}}"
EXTRA_ARGS=""
if [ "${BLOODX_HEADED:-0}" != "1" ]; then
  EXTRA_ARGS="--headless=new --ozone-platform=headless"
fi

echo "bloodx cdp fallback: bin=$CHROME_BIN endpoint=$HOST:$PORT profile=$PROFILE_DIR tz=$TZ proxy=${PROXY:-none}"
if [ -n "$PROXY" ]; then
  "$CHROME_BIN" $EXTRA_ARGS --no-sandbox --disable-gpu --disable-dev-shm-usage \
    --disable-blink-features=AutomationControlled \
    --remote-debugging-address="$HOST" --remote-debugging-port="$PORT" \
    --user-data-dir="$PROFILE_DIR" \
    --proxy-server="$PROXY" --proxy-bypass-list="127.0.0.1;localhost" \
    --noerrdialogs --no-first-run \
    --ozone-override-screen-size=1920,1080 --window-size=1920,1080 \
    --use-angle=swiftshader-webgl --lang=en-US about:blank &
else
  "$CHROME_BIN" $EXTRA_ARGS --no-sandbox --disable-gpu --disable-dev-shm-usage \
    --disable-blink-features=AutomationControlled \
    --remote-debugging-address="$HOST" --remote-debugging-port="$PORT" \
    --user-data-dir="$PROFILE_DIR" \
    --noerrdialogs --no-first-run \
    --ozone-override-screen-size=1920,1080 --window-size=1920,1080 \
    --use-angle=swiftshader-webgl --lang=en-US about:blank &
fi
wait
