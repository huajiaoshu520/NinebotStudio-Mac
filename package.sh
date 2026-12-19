#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
app="$PWD/dist/TFT Studio.app"
codesign --verify --deep --strict "$app"
stage=$(mktemp -d "$PWD/.build/pack.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
folder="$stage/TFT Studio Mac"
mkdir -p "$folder"
cp 使用说明.md .build/SimulatorSource.tar.gz "$folder/"
ditto --noextattr --norsrc "$app" "$folder/TFT Studio.app"
if find "$folder" \( -iname '*.bin' -o -iname '*.img' -o -iname '*.raw' -o -iname '*.tftproj' \) | grep -q .; then
    echo '检测到固件或本地工程，已停止打包。' >&2
    exit 1
fi
ditto -c -k --norsrc --noextattr --keepParent "$folder" "$stage/app.zip"
unzip -tq "$stage/app.zip"
ditto -xk "$stage/app.zip" "$stage/check"
codesign --verify --deep --strict "$stage/check/TFT Studio Mac/TFT Studio.app"
target=dist/TFT_Studio_0.1.0_Mac_arm64.zip
mv "$stage/app.zip" "$target"
shasum -a 256 "$target"
