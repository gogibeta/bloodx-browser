#!/bin/sh
# BloodX OPTIONAL external CDP fallback launcher.
#
# The BloodX engine itself is native Blood (engine/ crate) and needs no
# external browser. Run this only if you want the CDP fallback for https
# transport (until native TLS lands), JS execution, media, and challenge
# pages. Any CDP endpoint works; this launches a coherent Chromium-class
# fallback: screen matches the sealed BloodX profile (1920x1080), no
# AutomationControlled webdriver tell, TZ from BLOODX_TIMEZONE.
set -eu
export TZ="${BLOODX_TIMEZONE:-${MOLIPANDA_TIMEZONE:-America/New_York}}"
export BLOODX_CDP_FALLBACK="${BLOODX_CDP_FALLBACK:-127.0.0.1:9223}"
# Legacy aliases for pre-rename tooling.
export BLOODX_STEALTH_CDP="$BLOODX_CDP_FALLBACK"
export MOLIPANDA_TIER3_CDP="$BLOODX_CDP_FALLBACK"
echo "bloodx cdp fallback: BLOODX_CDP_FALLBACK=$BLOODX_CDP_FALLBACK TZ=$TZ"
chromium --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage \
  --disable-blink-features=AutomationControlled \
  --remote-debugging-address=127.0.0.1 --remote-debugging-port=9223 \
  --user-data-dir=/data/bloodx/fallback-profile \
  --noerrdialogs --no-first-run --ozone-platform=headless \
  --ozone-override-screen-size=1920,1080 --window-size=1920,1080 \
  --use-angle=swiftshader-webgl --lang=en-US about:blank &
wait
