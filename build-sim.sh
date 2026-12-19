#!/bin/bash
# Build the QEMU target and its libraries separately from the Swift app.
set -euo pipefail
cd "$(dirname "$0")"
dest="$PWD/.build"
mkdir -p "$dest"
archive="${SIM_SOURCE:-$dest/SimulatorSource.tar.gz}"
if [[ ! -f "$archive" && -z "${SIM_SOURCE:-}" ]]; then
    curl -fL --retry 3 -o "$archive" https://github.com/huajiaoshu520/NinebotStudio-Mac/releases/download/v0.1.0/SimulatorSource.tar.gz
fi
test "$(shasum -a 256 "$archive" | cut -d' ' -f1)" = a573f6cb4e1f17f389384069e1303f6f7be57a578a3446c67494c2041c9c8ac4 || { echo '模拟器源码校验失败' >&2; exit 1; }
temp=$(mktemp -d /private/tmp/studio-sim.XXXXXXXX)
trap 'rm -rf "$temp"' EXIT
tar -xzf "$archive" -C "$temp"
(
    cd "$temp"
    export PATH="/opt/homebrew/opt/python@3.14/bin:$PATH"
    bash build-local.sh
    /usr/bin/python3 package-local.py
)
mkdir -p "$dest/sim"
cp "$temp"/build-mac14/sim/{qemu-system-arm,*.dylib} "$dest/sim/"
if [[ ! "$archive" -ef "$dest/SimulatorSource.tar.gz" ]]; then cp "$archive" "$dest/SimulatorSource.tar.gz"; fi
