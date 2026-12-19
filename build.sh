#!/bin/bash
# Use a pinned release only for third-party dependencies. Compile the editor itself here.
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(uname -m)" == arm64 ]] || { echo '需要 Apple 芯片 Mac' >&2; exit 1; }
mkdir -p .build dist
work=$(mktemp -d "$PWD/.build/app.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
if [[ -n "${FFMPEG:-}" ]]; then
    ffmpeg="$FFMPEG"
    [[ -x "$ffmpeg" ]] || { echo 'FFMPEG 必须指向可执行文件' >&2; exit 1; }
    [[ -x .build/sim/qemu-system-arm ]] || ./build-sim.sh
    native="$PWD/.build/sim"
else
    name=TFT_Studio_0.1.0_Mac_arm64.zip
    archive="${STUDIO_DEPS_ZIP:-$PWD/.build/$name}"
    if [[ ! -f "$archive" && -z "${STUDIO_DEPS_ZIP:-}" ]]; then
        curl -fL --retry 3 -o "$work/$name" "https://github.com/huajiaoshu520/NinebotStudio-Mac/releases/download/v0.1.0/$name"
        mv "$work/$name" "$archive"
    fi
    test "$(shasum -a 256 "$archive" | cut -d' ' -f1)" = 5b8ba33e7695385adf8539290d89976690da75794d4988f267c1844faca768f2 || { echo '依赖包校验失败' >&2; exit 1; }
    ditto -xk "$archive" "$work/package"
    dep="$work/package/TFT Studio Mac"
    res="$dep/TFT Studio.app/Contents/Resources"
    ffmpeg="$res/ffmpeg"
    native="$res/sim"
    if [[ -x .build/sim/qemu-system-arm ]]; then native="$PWD/.build/sim"; fi
    cp "$dep/SimulatorSource.tar.gz" .build/
fi
[[ -x runtime/bin/python3 ]] || ./runtime.sh
app="$work/TFT Studio.app"
res="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$res/sim" "$res/web"
cp Info.plist "$app/Contents/"
cp background.py boot.py layout.py simulator.py studio.py "$res/"
cp web/{app.js,index.html,park.png,stock.png,style.css} "$res/web/"
cp -R sim/{Licenses,*.txt,*.md,*.ttf,*.py} "$res/sim/"
cp "$native"/{qemu-system-arm,*.dylib} "$res/sim/"
cp "$ffmpeg" "$res/ffmpeg"
codesign -fs - --timestamp=none "$res/ffmpeg"
"$res/ffmpeg" -L >"$res/FFmpeg-LICENSE.txt" 2>&1
ditto --norsrc --noextattr runtime "$res/runtime"
swift icon.swift
iconutil -c icns Studio.iconset -o "$res/Studio.icns"
swiftc -O NinebotTEA.swift codec.swift -o "$res/codec"
swiftc -O -swift-version 5 main.swift -framework AppKit -framework WebKit -o "$app/Contents/MacOS/TFTStudio"
codesign -fs - --timestamp=none "$app"
codesign --verify --deep --strict "$app"
"$res/sim/qemu-system-arm" --version
target="dist/TFT Studio.app"
if [[ -e "$target" ]]; then mv "$target" "$work/last.app"; fi
mv "$app" "$target"
echo "$PWD/$target"
