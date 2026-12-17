# RemoteSL MkII Extended · v1.0

[Download v1.0 / 下载安装包](https://github.com/plasticore/RemoteSL-MkII-Extended/releases/tag/v1.0) · [MIT License](LICENSE)

First public release v1.0 uses script build v3.4. 首次公开发行版 v1.0 对应脚本内部版本 v3.4。

[English user guide](docs/en.md) · [中文使用手册](docs/zh-CN.md) · [Live 13 接口研究](docs/StepSequencer.md)

Ableton Live control surface for the Novation ReMOTE 25 SL MkII. Mix eight tracks, launch clips, sequence MIDI notes and learn plug-in parameters with persistent Favorites. The script can open, launch and stop Live 13 native Step Sequencer clips. Direct step editing works on MIDI notes clips only.

适用于 Novation ReMOTE 25 SL MkII 的 Ableton Live 控制脚本。支持八轨混音、片段启动、MIDI 音符步进编辑和可保存的插件收藏页。Live 13 原生 SQ 支持查看、启动和停止，逐步编辑请使用普通 MIDI 音符 Clip。

## Install · 安装

Copy the entire `RemoteSL_MkII_Extended` directory to your User Library’s `Remote Scripts` folder. Restart Live and assign Port 2 for input and output. Select the Ableton template. Double-tap encoder Row Select for Device Mapping.

将整个脚本文件夹放入用户库的 `Remote Scripts`，重启 Live。控制表面输入输出都选端口 2，琴上使用 Ableton 模板。双击编码器 Row Select 进入设备映射。

## Development · 开发

From the repository root on Apple Silicon macOS, rebuild the optional Speed Dial and keybed helper and run offline tests. The helper reads local MIDI and USB input. The core script depends on Live’s bundled RemoteSL modules.

以下命令从仓库根目录运行，先在 Apple Silicon Mac 上编译可选的 Speed Dial 与琴键读取程序，再执行离线测试。核心脚本依赖 Live 自带的 RemoteSL 模块。

```sh
clang -O2 speed-dial-macos.c -framework CoreFoundation -framework CoreMIDI -framework IOKit -o RemoteSL_MkII_Extended/speed-dial-macos
cd RemoteSL_MkII_Extended
python3 ../test_offline.py
```

Live 13.0b29 loaded v3.4 and detected the keyboard. Offline tests use simulated objects and cannot verify physical feedback. See the manuals for compatibility and rollback.

已确认 Live 13.0b29 加载脚本并识别键盘。离线测试使用模拟对象，无法验证面板反馈。兼容性与回滚步骤见手册。
