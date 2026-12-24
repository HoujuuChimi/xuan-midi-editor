# Xuan MIDI Editor（弦）

**Xuan MIDI Editor（弦）** 是一款使用 Python + PyQt6 开发的桌面 MIDI 编辑器，采用钢琴卷帘作为主要编辑界面，支持多轨 MIDI 编辑、控制器自动化、Tempo Map、FluidSynth 软件音源，以及 MIDI 设备选择和外部键盘录音。

> **当前版本：V0.8.1（开发候选版）**  
> 本版本重点完善标准 MIDI 导入/导出兼容性、事件通道与顺序保留、变拍号时间轴、偏好设置，以及钢琴卷帘十字定位辅助线。GitHub Actions 包含 Qt offscreen GUI 冒烟测试；真实 Windows 桌面显示、音频设备及外部 MIDI 键盘仍需用户环境验证。

界面目前以中文为主。

## 功能概览

### MIDI 工程与钢琴卷帘

- 新建、打开和保存标准 MIDI 工程。
- 多轨音符编辑，支持音符创建、删除、移动、调整长度和力度。
- 支持复制、剪切、粘贴、全选、快速复制和多音符批量操作。
- 支持框选删除、拖动复制、撤销与重做。
- 可调整垂直缩放，并自动适应当前音符音域。
- 左侧钢琴键盘支持按键试听和短暂按键高亮。
- 增加 Vocaloid 风格十字定位线：未选中音符时跟随鼠标指示时间和音高；选中音符后固定到该音符的起点与音高位置。
- 十字线绘制在钢琴卷帘最上层，不是可命中图元，不会拦截音符点击、拖动和缩放；可在偏好设置中选择鼠标离开时隐藏。
- 支持轨道颜色、轨道排序、轨道乐器与 MIDI 通道设置，以及静音、独奏等轨道控制。

### Tempo Map 与控制器编辑

- 支持包含多个速度事件的 Tempo Map，并可在时间轴上编辑速度标记。
- 控制器编辑轨道支持：
  - Velocity（音符力度）
  - CC1（调制）
  - CC7（音量）
  - CC10（声像）
  - CC11（表情）
  - Pitch Bend（弯音）
  - Sustain Pedal（延音踏板）
- 控制器事件支持创建、移动、删除，并接入撤销/重做。
- 控制器数据通过标准 MIDI 控制器和弯音事件保存、加载。
- 时间轴、小节/拍位置和节拍器支持多个 Time Signature 变化。
- 控制器网格跟随变拍号；支持网格透明度、音符强调色和音名显示等偏好设置。

### MIDI 文件兼容性（V0.8.1）

- 保留每个音符和控制器事件的 MIDI Channel，支持单个来源轨道混合多个通道。
- 保留中途 Program Change、Bank Select（CC0/CC32）和未提供专属编辑界面的原始 MIDI 消息。
- 保留任意 CC、Aftertouch、Polyphonic Key Pressure、SysEx、歌词、Marker、Key Signature 等原始消息。
- 保留 Note Off release velocity，以及同一 Tick 内导入事件的原始顺序。
- 保留多个 Tempo 和 Time Signature 变化；导入/导出时采用 PPQ/Ticks per Beat 时间轴。
- CC7/CC10 默认值与自动化事件分开处理，避免把后段数值误写为起始值。
- 当前无法安全转换 MIDI Type 2 和 SMPTE 时间码格式；导入时会明确提示，而不是静默错读。

### 播放与音源

- 支持普通 MIDI 输出与 FluidSynth 软件合成器两种播放后端。
- 支持 GM 乐器选择与试听。
- FluidSynth 支持用户选择 SF2/SF3 SoundFont，并提供混响和合唱效果设置。
- 支持多轨播放、轨道静音/独奏、播放头定位、暂停与继续。
- 播放速度倍率可独立于工程 BPM 和 Tempo Map 调整，不会改写工程速度事件。

### MIDI 设备与录音（V0.8.0 起）

- 枚举、刷新并选择 MIDI 输入设备和 MIDI 输出设备。
- 接收外部 MIDI 键盘的 Note On / Note Off 消息。
- 支持实时监听外部键盘输入。
- 支持录音预备拍与按当前量化网格量化音符起点、终点。
- 录音音符写入录音开始时选定的目标轨道；一次录音作为一个撤销操作。
- 支持 0.5× 至 2.0× 播放速度倍率。

## 环境要求

当前主要开发和目标环境：

- Windows 10/11 x64
- 64 位 Python 3.11
- 可用的 MIDI 设备及其 Windows 驱动（使用外部 MIDI 输入/输出时）

项目依赖列在 `requirements.txt`：

- PyQt6
- mido
- python-rtmidi
- pygame
- pyFluidSynth

其他操作系统可能需要根据其 MIDI 后端和音频运行库自行调整；当前 Windows 打包脚本仅面向 Windows x64。

## 安装与运行

建议在项目根目录中创建独立虚拟环境。

**PowerShell：**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

如果 PowerShell 阻止执行虚拟环境激活脚本，也可以使用命令提示符：

```bat
py -3.11 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

## MIDI 设备设置

启动程序后，使用工具栏中的设备选择控件刷新并选择 MIDI 输入、输出端口。具体设备是否出现，取决于操作系统、设备驱动以及 `python-rtmidi` 所使用的 MIDI 后端。

- MIDI 输入设备用于接收外部键盘消息和录音。
- MIDI 输出设备用于普通 MIDI 输出后端。
- 当播放后端切换为 FluidSynth 时，声音由软件合成器产生，不会通过所选的硬件 MIDI 输出端口发出。
- 没有外部 MIDI 键盘时，仍可使用普通工程编辑功能；录音功能需要可用的 MIDI 输入端口。

当前实时录音主要处理外部键盘的 Note On / Note Off 音符消息；输入端的 CC、Pitch Bend 等控制器消息尚不纳入实时录音。

## FluidSynth 与 SoundFont（可选）

普通 MIDI 输出不要求配置 FluidSynth。使用 FluidSynth 软件音源时，需要额外准备：

1. 与 Python 架构匹配的 FluidSynth Windows x64 动态库及其依赖 DLL。
2. 一份可用的 SF2 或 SF3 SoundFont。

项目预留以下目录：

- `runtime/fluidsynth/`：放置 FluidSynth DLL 及该发行包所需的依赖 DLL。
- `soundfonts/`：可放置默认音源 `GeneralUser-GS.sf2`，也可以在程序偏好设置中选择其他文件。

**当前源码包不包含 FluidSynth DLL，也不包含 `GeneralUser-GS.sf2`。** 请从各自上游来源取得文件，并在重新分发前核对对应版本的许可证、署名和再分发条件。目录中的 README 提供了上游来源提示。

## 运行自动化测试

在已安装项目依赖的环境中，从项目根目录运行：

```powershell
python -m unittest discover -s tests -v
python -m compileall -q .
```

当前测试覆盖控制器 MIDI 往返、录音量化与播放倍率、多通道与原始 MIDI 事件兼容性，以及 Qt offscreen GUI 冒烟测试（主窗口初始化、音符标签图元、十字定位线跟随/选中/离开隐藏/命中测试、纵向缩放与播放状态）。GitHub Actions 在 Python 3.11 下运行 Ruff F821、compileall 和 unittest。自动化 GUI 测试不能代替 Windows 桌面实际显示效果、真实音频输出、MIDI 驱动和外部硬件测试。

## 构建 Windows 版本

项目包含 PyInstaller onedir 构建配置和辅助脚本。请先阅读 [`BUILD_WINDOWS.md`](BUILD_WINDOWS.md)，按其中要求准备 Windows x64 环境、FluidSynth 运行库和（可选的）SoundFont。

安装构建依赖：

```powershell
python -m pip install -r requirements-build.txt
```

准备好所需二进制资源后，执行：

```powershell
python build_windows.py --clean
python check_release.py
```

如需构建不附带默认 SoundFont 的版本，可使用：

```powershell
python build_windows.py --allow-missing-soundfont --clean
```

构建脚本要求在 Windows x64 环境运行。PyInstaller 输出为文件夹式（onedir）程序，分发时应整体分发 `dist/XuanMIDIEditor/`，不要只复制 EXE 文件。

**请注意：仓库提供的是构建脚本，不代表已经有经过干净 Windows 环境验收的预编译 EXE。**

## 当前限制与已知事项

- V0.8.0 引入的外部 MIDI 键盘录音、设备枚举和实际输出仍需要在不同 MIDI 设备、驱动及 Windows 环境中进一步验证。
- 当前实时录音仅处理 Note On / Note Off，不录制输入端的 CC、Pitch Bend 等控制器消息。
- 没有附带 FluidSynth DLL 或默认 SoundFont；FluidSynth 需要用户自行准备运行库和音色文件。
- 普通 MIDI 输出设备选择与 FluidSynth 软件合成器是两条不同的输出路径。
- 项目当前没有提供已完成全面硬件验收的免安装 Windows 发行包。
- MIDI Type 2（独立序列）和 SMPTE 时间码时间基准暂不支持；请先转换为 Type 0/1、PPQ 时间基准后再导入。

## 反馈与问题报告

欢迎通过 GitHub Issues 报告问题或提出建议。提交问题时，请尽量附上：

- Windows 版本与 Python 版本。
- 编辑器版本（例如 V0.8.1）。
- 使用的播放后端（MIDI 或 FluidSynth）。
- MIDI 设备名称、驱动信息，以及可重复的操作步骤。
- 相关错误信息或终端输出。

请勿在公开 Issue 中上传包含个人隐私或未经授权传播内容的 MIDI 工程文件。

## 许可证

本项目自身代码采用 **GNU General Public License v3.0（GPL-3.0）**，完整文本见项目根目录 [`LICENSE`](LICENSE)。

项目依赖和可选资源可能采用不同许可证。使用或重新分发第三方组件时，请同时阅读 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 及 `licenses/` 目录中的相应许可文件。尤其是 PyQt6/Qt、FluidSynth 运行库和 GeneralUser GS SoundFont，应根据实际使用的版本核对许可证与再分发要求。

---

**项目版本：V0.8.1（开发候选版）**  
**项目状态：持续开发中**
