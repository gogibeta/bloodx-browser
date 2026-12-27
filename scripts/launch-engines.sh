#!/bin/sh
# Coherent engine launch (moli-1 verified): screen matches sealed profile
# 1920x1080, no AutomationControlled webdriver tell, TZ from GeoIP.
set -eu
export TZ="${MOLIPANDA_TIMEZONE:-America/New_York}"
# Tier1 Lightpanda (honest UA: engine ignores UA override, see README)
lightpanda serve --host 127.0.0.1 --port 9222 --cdp-allow-timezone-override &
# Tier3 Chromium
chromium --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage \
  --disable-blink-features=AutomationControlled \
  --remote-debugging-address=127.0.0.1 --remote-debugging-port=9223 \
  --user-data-dir=/data/molipanda-blood-v030/chrome-profile \
  --noerrdialogs --no-first-run --ozone-platform=headless \
  --ozone-override-screen-size=1920,1080 --window-size=1920,1080 \
  --use-angle=swiftshader-webgl --lang=en-US about:blank &
wait
