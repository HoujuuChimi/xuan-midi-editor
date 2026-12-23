# 第三方组件与资源声明

本项目使用以下第三方组件。实际发布时必须同时附带各组件对应版本的许可证文本；本文件是清单，不替代上游许可证。

| 组件 | 用途 | 上游项目 / 许可证 |
|---|---|---|
| Python | 运行环境 | https://www.python.org/ — PSF License |
| PyQt6 / Qt | GUI | https://www.riverbankcomputing.com/software/pyqt/ — PyQt 商业/GPL 许可；Qt 组件另受其相应许可约束。发布前必须确认许可适用性。 |
| mido | MIDI 文件读写 | https://github.com/mido/mido — MIT |
| python-rtmidi | MIDI 设备 I/O | https://github.com/SpotlightKid/python-rtmidi — MIT |
| pygame | 音频/多媒体支持 | https://github.com/pygame/pygame — LGPL 2.1+（含第三方依赖，按实际构建核对） |
| pyFluidSynth | FluidSynth Python 绑定 | https://github.com/nwhitehead/pyfluidsynth — LGPL 2.1+ |
| FluidSynth | 软件合成器 DLL | https://github.com/FluidSynth/fluidsynth — LGPL 2.1+；需随发布物提供适用许可证及必要声明。 |
| GeneralUser GS | 默认 GM SoundFont（可选） | https://github.com/mrbumpy409/GeneralUser-GS — 按上游随版本提供的 License v2.0 附带原文与署名。 |

## 发布者检查事项

- 不要将本项目的源码包视为已经包含上述所有第三方二进制文件。
- 对每次实际发布，记录 Python、PyQt6/Qt、FluidSynth、pyFluidSynth、pygame、mido、python-rtmidi 的确切版本。
- 将实际使用的 FluidSynth 发行包中的 LICENSE/COPYING、NOTICE 和依赖许可文件复制到发布目录 `licenses/`。
- 若重新分发 GeneralUser GS，必须从其官方发布源取得对应版本，并将该版本的完整许可文本和作者署名放入 `licenses/`。
- PyQt6/Qt 的分发许可需在发布前单独确认；本项目不提供法律意见。若不能确认可分发条件，不要把 PyQt/Qt 运行时打包后公开分发。
