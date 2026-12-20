# TFT Studio 本地模拟器

预览使用独立的 Apple Silicon 进程，读取用户导入的镜像。虚拟仪表不接入车辆，不联网，关闭时丢弃模拟器内部的写入。预览的时间、电量、胎压和车速来自模拟数据。

## 运行环境

需要 Apple Silicon Mac。TFT Studio 带有独立 Python 运行环境。模拟器桥接脚本只使用 Python 标准库，也可以通过开发机的 `/usr/bin/python3` 单独运行。本地测试使用 macOS 27.3，随附模拟器动态库通过相对路径加载。

## 开源组件

- QEMU 10.1.2 及 BES2003 TFT 机型来自 [Margele/qemu](https://github.com/Margele/qemu/tree/3ad5c25afdfe5f385bbb6c9a857be0ac85e7bc69)，按 GPL v2 发布。精简构建使用 ARM TCG，停用图形前端、网络后端和预编译 BIOS。
- 随附 GLib 2.82.5、proxy-libintl 0.4、PCRE2 10.45、pixman 0.46.4 及 QEMU 构建所需的 libfdt、SoftFloat。许可与版权声明见 `Licenses` 和相应源文件。
- 预览字体 TFT Preview 和 TFT Digits 由 [Noto Sans SC](https://github.com/google/fonts/tree/a85815a42757630ce188fdad368c2dfc444d4773/ofl/notosanssc) 裁剪生成，遵循 SIL Open Font License 1.1，见 `Preview-OFL.txt`。预览字库每 em 为 1000 单位。0.1.2 将 hhea 的 ascent 和 descent 分别由 1160、−288 改为 1040、−408，保持行高与字宽，校正外部字体数字的基线。车速与充电大数字使用单独校准基线和字距的 TFT Digits。SegwayNumber.ttf 仅为模拟器内的查找名称。字体度量和字符覆盖可能与实车不同。

对应的模拟器及动态库源码和重建脚本在配套的 `SimulatorSource.tar.gz`。替换动态库时需按本机要求重新签名。
