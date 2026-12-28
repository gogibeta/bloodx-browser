#!/usr/bin/env bash
set -euo pipefail
exec clang-19 --target=aarch64-linux-gnu \
  -B/usr/lib/gcc-cross/aarch64-linux-gnu/12 \
  -L/usr/lib/gcc-cross/aarch64-linux-gnu/12 \
  -L/usr/aarch64-linux-gnu/lib "$@"
