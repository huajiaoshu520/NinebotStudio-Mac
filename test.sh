#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
app="$root/dist/TFT Studio.app"
codesign --verify --strict --deep "$app"
"$app/Contents/Resources/runtime/bin/python3" -B -s "$root/tests/smoke.py" "$@"
