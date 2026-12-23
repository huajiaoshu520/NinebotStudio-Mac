# NinebotStudio-Mac

TFT Studio 是一款在 Apple 芯片 Mac 上运行的九号 TFT 仪表编辑器。可拖动组件、替换主屏背景与开机画面，并用本机 QEMU 预览。应用不连接车辆，不含车辆固件。

[下载 Mac 应用](https://github.com/huajiaoshu520/NinebotStudio-Mac/releases/download/v0.1.3/TFT_Studio_0.1.3_Mac_arm64.zip) · [使用说明](使用说明.md) · [发行页](https://github.com/huajiaoshu520/NinebotStudio-Mac/releases/tag/v0.1.3)

## 0.1.3 支持 TFT 2.6.2

可单独打开原厂 0262.bin，也可同时选择 2.5.15、2.5.17 和 2.6.2，共用一套设计。多版本工程可在开机画面页和 QEMU 页切换版本。建议先加入全部版本，再选择开机素材，以便直接从原图或视频生成各版动画。如果后加入其他版本，程序会用工程中已有片段转换，可能损失画质或时长。

2.6.2 使用独立的资源位置表和开机视频格式。含 2.6.2 的工程请用 0.1.3 或更新版本打开。仅验证所测原厂完整包和模拟显示，未验证实车或车型兼容性。

## 0.1.2 预览校正

画布和 QEMU 使用专用数字字体，修复车速偏低、充电数字重叠和压住百分号的问题。时间、功率、电量、续航和里程等读数也已校正。预览字体不会写入导出的 BIN。

车速原厂位置现为画布坐标 (322, 184)，导出时不再默认上移 26 像素。打开 0.1.1 工程会保留已保存的画布坐标，重新导出的车速位移会按新基准计算。0.1.0 工程保留原有手动位移。建议另存工程并用 0.1.2 或更新版本打开。

## 车速与 P/R/H

在组件布局上方切换「车速」与「P / R / H」。车速数字和挡位大字可以分别拖动。新导入的原厂 BIN 保留原厂车速位置，默认将 P/R/H 左移 2 像素。预览和导出使用同一套坐标。选择「还原全部原厂位置」可以取消所有位置调整。

## 适用范围

- 需要 Apple 芯片和 macOS 27.3 或更高版本。应用使用本地签名，未经 Apple 公证。
- 自行导入受支持的原厂 TFT 2.5.15、2.5.17 或 2.6.2 完整 BIN。程序会核对组件和布局。暂不支持改版 BIN、拆分包或 3.5.15。
- 可编辑 20 组组件、主屏背景和 445 项图片资源。开机图片或视频按原厂规格转换，2.5.x 为 30 帧，2.6.2 为 22 帧。
- 可保存 `.tftproj` 工程并导出单个 BIN 或多版本 ZIP。工程记录素材及原厂文件路径，分享前请检查个人信息。
- QEMU 使用模拟数据与预览字库。模拟结果不能保证实车兼容性。

## 从源码构建

在 Apple 芯片 Mac 上安装 Xcode 命令行工具、Homebrew 和 Python 3.14。以下命令在仓库根目录执行。

```sh
brew install python@3.14
./build.sh
open "dist/TFT Studio.app"
```

默认构建会从本仓库 v0.1.0 下载并校验安装包，取出 FFmpeg、模拟器及其动态库和配套源码。Swift 应用、资源处理工具和 Python 运行环境在本机构建。已下载应用时可指定本地安装包。

```sh
STUDIO_DEPS_ZIP="$HOME/Downloads/TFT_Studio_0.1.0_Mac_arm64.zip" ./build.sh
```

### 独立编译模拟器

使用下面的方式可从源码构建 QEMU 和依赖库，无需下载 Mac 应用。自行提供独立的 Apple Silicon FFmpeg 可执行文件，需包含 libx264，发布版使用 7.1。依赖 Homebrew 动态库的 FFmpeg 不适合分发到其他 Mac。

```sh
brew install python@3.14 meson ninja cmake pkg-config
./build-sim.sh
FFMPEG="/path/to/ffmpeg" ./build.sh
./package.sh
```

`build-sim.sh` 使用 [SimulatorSource.tar.gz](https://github.com/huajiaoshu520/NinebotStudio-Mac/releases/download/v0.1.0/SimulatorSource.tar.gz) 中的 QEMU、GLib、pixman、PCRE2 和构建脚本。可通过 `SIM_SOURCE` 指定同一源码包的本地路径。构建后优先使用 `.build/sim` 下的本机版本。打包结果在 `dist/`。

### 测试

准备三份受支持的原厂 BIN，运行以下命令。测试使用临时目录，不会覆盖输入文件。第二条会打开应用窗口，测试拖动、撤销、素材替换、保存、导出与三版模拟器预览。

```sh
./test.sh "/path/to/2.5.15.bin" "/path/to/2.5.17.bin" "/path/to/0262.bin"
/usr/bin/python3 tests/gui.py "/path/to/2.5.15.bin" "/path/to/2.5.17.bin" "/path/to/0262.bin"
```

## 源码目录

| 文件 | 内容 |
| --- | --- |
| `main.swift`、`web/` | AppKit 窗口、WebKit 交互、组件画布 |
| `studio.py`、`layout.py` | 工程、组件布局、导入与导出 |
| `background.py`、`boot.py` | 主屏背景、开机动画转换 |
| `codec.swift`、`NinebotTEA.swift` | 兼容现有容器格式的读写工具，沿用 [NinebotDebug-iOS](https://github.com/huajiaoshu520/NinebotDebug-iOS) 的实现 |
| `simulator.py`、`sim/` | QEMU 预览、控制器和预览字体 |

第三方组件的来源与许可见 [模拟器说明](sim/NOTICE.md)、[许可目录](sim/Licenses/) 和 [字体许可](sim/Preview-OFL.txt)。运行时与 FFmpeg 许可随应用打包。
