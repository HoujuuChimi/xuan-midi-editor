# Xuan MIDI Editor — 开发路线与技术待办

> 本文件是项目的长期开发备忘录（Roadmap & Technical Debt），供开发者、协作者以及后续接手项目的 AI 阅读。它记录当前代码基线、已确认的功能缺口、优先级、实现约束和验收标准，避免因对话上下文丢失而重复调查或遗漏既定决策。
>
> **项目名称：** Xuan MIDI Editor（README 品牌说明可保留“弦”）  
> **当前开发版本：** V0.9.0（开发中；V0.8.1 已由用户完成 Windows 实机验收）  
> **文档版本：** 1.4  
> **记录日期：** 2026-12-28  
> **记录分支：** main  
> **V0.9.0 录音代码基线：** 90581a923d1e16d05ad2bdb4961b3952eb460043（2026-12-28）  
> **录音回归 CI：** [Python checks #64](https://github.com/HoujuuChimi/xuan-midi-editor/actions/runs/52324466943) — success；Python 3.11、Ruff F821、compileall、34/34 unittest 通过；#65 会验证随后提交的通道路由对话框容器修正。

---

## 1. 如何使用本文档

本文档是开发路线和待办事项的事实记录，不代表所有条目都已排期或承诺在某一版本完成。

状态标记：

- ✅ **已实现**：从当前源码中可以确认存在对应实现。
- 🟡 **部分实现**：有基础功能，但缺少重要场景、数据类型或交互能力。
- 🔴 **未实现 / 未接入**：当前源码未实现，或设置项虽然存在但未真正生效。
- 🔎 **需要实机验证**：代码路径存在，但仍需要真实 MIDI 设备、音频环境或 Windows GUI 环境确认。

给后续 AI / 开发者的工作规则：

1. 开始改代码前，先读取本文件、README、BUILD_WINDOWS.md、THIRD_PARTY_NOTICES.md，以及本轮相关源码。
2. 以 GitHub `main` 分支最新代码为准；本文档中的提交 SHA 只是本次盘点时的基线，不应覆盖更新的代码。
3. 不要把“源码存在”“模拟测试通过”描述成真实 Windows GUI、音频或 MIDI 硬件已经通过测试。
4. 每完成一项功能，应同步更新本文档状态、实现说明、测试结果和对应提交。
5. 修改 MIDI 数据模型时，必须考虑旧版本工程、标准 MIDI 导入导出和事件时间顺序，不要只让当前 UI 示例通过。
6. 优先修复数据丢失、设置无效、播放状态错误等可靠性问题，再扩展高级编辑功能。

---

## 2. 当前项目能力概览

### 2.1 已有基础功能

| 模块 | 当前状态 | 说明 |
|---|---|---|
| 标准 MIDI 新建、打开、保存 | ✅ | 使用 mido；保存为 MIDI Type 1；PPQ 时间基准；Type 2 / SMPTE 会明确拒绝 |
| MIDI 事件兼容性 | 🟡 | 保留多通道音符、Program/Bank、任意 CC、Aftertouch、SysEx、常见 Meta、release velocity 和来源事件顺序；暂不提供所有原始事件的专属编辑 UI |
| 多轨钢琴卷帘 | ✅ | 多轨、音符创建/移动/缩放/删除；增加顶层非交互式十字定位线，悬停跟随鼠标、选中音符后锚定音符起点/音高，可选鼠标离开隐藏；视图滚动及重绘时保持定位线锚点稳定 |
| 音符批量操作 | ✅ | 复制、剪切、粘贴、全选、快速复制、框选删除 |
| 力度编辑 | ✅ | 单音符、批量力度和 Velocity 控制轨道 |
| 撤销 / 重做 | ✅ | 基于 QUndoStack，主要音符、轨道、Tempo 和控制器操作已接入 |
| 水平 / 垂直缩放 | ✅ | Ctrl+滚轮缩放时间轴；Ctrl+Shift+滚轮缩放音高行 |
| 音域适应 | ✅ | 自动适应当前音符范围 |
| Tempo Map | ✅ | 多个 Tempo 事件、时间轴编辑、播放时按 Tempo Map 换算 |
| 控制器轨道 | 🟡 | Velocity、CC1、CC7、CC10、CC11、Pitch Bend、Sustain |
| 播放后端 | ✅ | 普通 MIDI 输出与 FluidSynth 软件合成器 |
| GM 乐器选择 | ✅ | 中英文乐器名、试听、应用到轨道 |
| FluidSynth 效果 | ✅ | SoundFont、混响、合唱和主音量设置 |
| 轨道管理 | ✅ | 轨道增删、排序、颜色、乐器、通道、音量、声像、Mute / Solo |
| MIDI 输入设备 | 🟡 | RtMidi 枚举、选择和输入回调已实现；真实设备驱动仍需实机验证 |
| 外部键盘实时监听 | 🟡 | Note On / Off、CC、Pitch Bend 与其他 Channel Message 可转发；停止监听时释放活动音符和 Sustain |
| 外部键盘录音 | 🟡 | Note/Release Velocity、CC1/7/10/11/64、Pitch Bend、Aftertouch、Poly Aftertouch 和原始 Channel Message；按输入 Channel 路由到工程轨道 |
| 录音预备拍 | 🟡 | 倒数逻辑存在；声音依赖 pygame 音频混音器可用 |
| 输入延迟补偿 | ✅ | 毫秒补偿按 Tempo Map 与播放倍率换算；正数向前、负数向后 |
| Punch In / Out | ✅ | Tick 区间内录音，Punch Out 到达时自动结束 |
| 循环录音 | ✅ | 可指定循环范围；每轮提交为独立 Take 撤销组 |
| Take 管理器 | 🔴 | Take 目前累积写入工程并可逐轮撤销；预览、切换、合并、删除 UI 未实现 |
| 播放速度倍率 | ✅ | 独立于工程 BPM / Tempo Map，当前 UI 提供 0.5×–2.0× |
| 自动保存 / 恢复 | ✅ | 定时写入恢复快照，并在启动时提示恢复 |
| 工程视图状态记忆 | ✅ | 按工程路径记忆水平/垂直视图 |

### 2.2 当前验证边界

- 普通 MIDI 编辑、播放、Tempo Map、控制器编辑等功能经过此前多轮 Windows 实机测试；各轮用户反馈以对应对话和 Git 历史为准。
- V0.8.1 已由用户完成 Windows 实机测试；V0.9.0 的输入通道路由、控制器录制、延迟补偿、Punch/循环和 Sustain 释放目前通过 Mock RtMidi + Qt offscreen 集成测试，仍未完成真实 MIDI 键盘/控制器、驱动和录音时序实机验证。
- V0.8.1 原有 16 项纯逻辑回归继续通过；新增 Qt offscreen GUI 测试后，Python 3.11 CI #44 已通过 Ruff F821、compileall 和 25 项 unittest（其中 9 项 Qt GUI 用例）。用例包括 Mock MIDI/音频端口下创建 MainWindow、音符标签生成、播放状态下纵向缩放，以及十字线鼠标跟随、选中音符锚定、多选焦点切换、离开/返回显隐、不拦截图元命中、滚动时静止鼠标位置保持、重绘后多选焦点保留。Ubuntu offscreen 测试不能代表 Windows 桌面渲染、DPI/显卡驱动、FluidSynth 真实音频或真实 MIDI 设备验证。
- 当前仓库包含自动化测试，但测试覆盖范围有限，不能替代完整 GUI、音频设备、RtMidi 和打包环境测试。
- 源码仓库不包含 FluidSynth DLL 和默认 GeneralUser-GS SoundFont；构建者需自行准备并核对许可证。
- 当前构建流程目标为 Windows x64 / Python 3.11 / PyInstaller onedir；仓库不等于已提供通过干净 Windows 环境验收的预编译 EXE。

---

### 2.3 2026-12-24：最近 Windows 崩溃反馈与修复

本轮用户在 Windows / Python 3.11 实机运行时反馈了多项问题。对应修复均已提交到 `main`，但尚未获得用户对最新代码的完整复测结果。

| 用户观察到的问题 | 原因与修复 | 提交 |
|---|---|---|
| 程序启动阶段 `AttributeError: 'MainWindow' object has no attribute 'piano_roll'` | `_create_actions()` 先于 `_create_central_ui()` 执行；原代码在连接 `toggle_snap_action` 时立即访问 `self.piano_roll.scene`。改为 lambda 延迟到动作触发时再访问，避免初始化阶段解引用尚未创建的钢琴卷帘。 | [`84e7c2d`](https://github.com/HoujuuChimi/xuan-midi-editor/commit/84e7c2dc97a62996d8776c896c3ea1a26141fb99) |
| 程序启动后打开/刷新工程时 `NameError: QGraphicsSimpleTextItem is not defined`；新增音符或重绘钢琴卷帘也可能触发同一图元创建路径 | `NoteItem` 创建音符标签时使用 `QGraphicsSimpleTextItem`，但 `piano_roll.py` 未导入该类。已补上导入；同时在 `set_vertical_zoom()` 中，当取整后的行高没有变化时跳过整轨重绘，避免无意义的图元销毁和重建。 | [`91115b5`](https://github.com/HoujuuChimi/xuan-midi-editor/commit/91115b56e476a8b59f5046c2dcaa8ff7edd422c7) |
| 默认纵向缩放启动后落到最小值，默认音域显示与缩放预期不符 | 初始视图逻辑此前为了把整个默认音域塞进视口，会把偏好设置的行高再次压缩。现改为直接依据 `vertical_zoom` 计算行高（限制在 8–30 px），并以默认音域中点定位视口；首次打开且没有历史视图的工程也使用同一规则，已有工程的历史视图仍优先恢复。 | [`0e1fbca`](https://github.com/HoujuuChimi/xuan-midi-editor/commit/0e1fbcaab3cd3d42506c10dbc278d7998e08c504) |

为降低同类漏导入问题再次进入主分支的概率，CI 已增加 `ruff check --select F821 .` 未定义名称检查，见 [`d943ff2`](https://github.com/HoujuuChimi/xuan-midi-editor/commit/d943ff248437209eb3d19ee58b7665bba2132149)。最新 CI #41 的 Ruff、compileall 和 24 项 unittest 全部通过；其中 Qt offscreen 用例已创建真实 `MainWindow`、创建音符图元并执行播放状态下的纵向缩放。该测试仍不覆盖 Windows 原生窗口系统、GPU 驱动和真实音频/MIDI 硬件。

**当前待确认：** 用户需在最新 `main` 源码上重新验证程序启动、打开 MIDI、创建/删除音符，以及播放期间连续调整纵向缩放；同时验证十字线在高 DPI、不同 Qt Style、实际 Windows 鼠标事件下的显示效果。offscreen GUI 测试不覆盖显卡驱动、DPI 缩放、窗口合成器或真实音频输出。

---

## 3. P0：MIDI 数据兼容性与完整性（V0.8.1 实现状态）

**核心数据路径已实现；等待用户 Windows 实机验收。**

V0.8.1 已对 MIDI 数据模型、保存/加载和播放队列进行改造。目标是：当前 UI 未提供专属编辑功能的 MIDI 消息，也能在普通编辑流程中被保留并重新导出。

### 3.1 已完成的模型与导入/导出行为

- MidiNote 保留绝对 Tick、MIDI Channel、Note On 来源顺序、Note Off 来源顺序和 Release Velocity。
- ControllerEvent 保留绝对 Tick、MIDI Channel、事件来源顺序和值；当前可视化控制器仍包括 CC1、CC7、CC10、CC11、CC64 和 Pitch Bend。
- RawMidiEvent 保留当前没有专属 UI 的原始 MIDI 消息：消息类型、绝对 Tick、轨道归属、来源顺序、Meta/Channel Message 参数。
- 保留轨道内混合 MIDI Channel，不再把所有音符和控制器强制改写为单一轨道通道。
- 保留歌曲中途的 Program Change、Bank Select（CC0/CC32）、任意 CC、Channel Pressure、Polyphonic Key Pressure、SysEx，以及 Lyrics、Text、Marker、Key Signature 等 Meta Message。
- Note On / Note Off 按 Channel + Pitch 配对；Note Off 的 release velocity 也保留。对于没有对应 Note On 的孤立 Note Off，不静默丢弃，而是作为原始消息保留。
- 对同一来源轨道内同一 Tick 的导入事件，保存其来源顺序；播放队列也使用对应顺序调度。
- 多 Tempo 事件和多 Time Signature 事件按 Tick 保留；时间签名变化已接入小节/拍位置、钢琴卷帘网格、上方标尺、控制器网格及节拍器。
- CC7 / CC10 的轨道基线值与自动化事件分离：只有 Tick 0 对应通道上真正存在的事件才覆盖基线，避免把歌曲后段数值写回 Tick 0。
- 播放定位 / 暂停恢复时，按 MIDI Channel 重建 Program、Bank、已知控制器与保留的原始状态事件。

### 3.2 明确的兼容性边界

以下内容应视为当前实现的已知限制，而不是静默兼容：

- **MIDI Type 2：** 各轨道代表独立序列，当前项目模型按同步的 Type 0 / Type 1 工程工作，因此导入时会明确报错，要求转换为 Type 0 或 Type 1。
- **SMPTE 时间码格式：** 当前播放时钟和编辑网格基于 PPQ/Ticks per Beat，SMPTE Division 不能安全解释为 PPQ；导入时会明确报错，要求转换时间基准。
- 全局 Tempo / Time Signature 在导出时规范化写入 Type 1 的全局/导引轨道；因此不是逐字节复制原始文件。
- 未支持的原始事件目前可以随工程保存/导出和在普通播放时发送，但尚未全部提供可视化编辑 UI。Seek 时只恢复可识别的持续通道状态，不重放历史 SysEx 或瞬时命令消息。
- 同 Tick 事件顺序尽量保留在来源轨道内部；跨来源轨道的全局 Meta 事件会规范化合并，若多个轨道在同一 Tick 定义冲突的 Tempo / Time Signature，当前按导入排序后的最后一个值作为全局值。

### 3.3 CC7 / CC10 初始值规则

- 轨道 volume / pan 作为默认基线。
- 导入的 Tick 0 CC7 / CC10 仍作为控制器事件保留，并用于对应通道的初始状态。
- 非 Tick 0 CC7 / CC10 只作为时间轴自动化，不得覆盖轨道默认值。
- 保存时仅在对应通道缺少 Tick 0 控制器事件时写入轨道基线。
- seek 时默认值、结构化控制器事件与原始 CC 状态按 Tick / 来源顺序归并，避免恢复状态顺序错误。

### 3.4 V0.8.1 自动化回归覆盖

新增：tests/test_midi_compatibility_roundtrip.py

目前覆盖：

- 同一 MIDI Track 中混合多个 Channel 的音符。
- 多个 Program Change 和 Bank Select。
- 任意 CC、Aftertouch、Polyphonic Key Pressure、Pitch Bend、SysEx。
- Lyrics、Marker 和孤立 Note Off 保留。
- Note Off release velocity。
- 同 Tick 多条控制器、Program、Note 事件的来源顺序。
- 多 Tempo / Time Signature Map 的读写和小节/拍换算。
- 新建轨道采用用户设置的默认 MIDI Channel。
- MIDI Type 2 与 SMPTE 时间码被明确拒绝。

继续完善时，应补充更多真实 MIDI 文件样本，特别是不同 DAW 导出的 Bank / RPN / NRPN / SysEx，以及重叠同音高 Note On/Off 情形。

---

## 4. P0：偏好设置有效性修复（V0.8.1 实现状态）

**主要设置已接入；GUI 交互仍需实机验收。**

V0.8.1 已把此前部分“设置窗口可修改，但运行逻辑没有读取”的项目接入，或从设置中移除。

### 4.1 已接入的设置

| 设置项 | 当前实现 |
|---|---|
| show_note_names | 钢琴卷帘音符图元和左侧键盘按设置显示音名 |
| show_c_octave_lines | 控制钢琴卷帘 C 音八度参考线 |
| crosshair_hide_on_leave | 启用后，鼠标离开钢琴卷帘视口时隐藏十字线；重新进入后恢复显示 |
| grid_opacity | 控制网格底色、量化线和拍线透明度 |
| active_note_color / inactive_note_color | 与轨道颜色混合，分别应用于当前轨道和参考轨道音符 |
| horizontal_zoom / vertical_zoom | 启动空白工程，以及首次打开且没有视图记录的 MIDI 文件时应用 |
| default_low_note / default_high_note | 用于默认可视音域和初始滚动位置 |
| default_note_length | 画笔单击创建音符时使用；拖动绘制时由拖动终点决定长度 |
| snap_on_move | 控制音符移动与拖动复制是否吸附 |
| alt_ripple_resize | 控制按住 Alt 调整音符长度时是否连锁移动后续音符 |
| default_tool / default_quantization | 应用于钢琴卷帘初始工具和量化网格 |
| default_channel | 用于新工程第一条轨道和后续轨道的自动通道分配起点 |
| stop_returns_to_zero | 控制 Stop 后播放头是否回到 Tick 0 |
| cursor_tool / pen_tool / toggle_snap | 通过 QAction 应用用户配置的快捷键，卷帘不再用硬编码按键覆盖 |
| theme=system | 使用当前 Qt 应用调色板判断浅色/深色外观 |

### 4.2 清理与边界

- allow_out_of_range 原先仅存在于默认设置，没有实际行为；V0.8.1 从默认配置中移除，避免提供虚假的设置选项。
- 首次打开无历史视图记录的文件会应用默认视图；已有工程视图记录且启用“恢复上次视图”时，仍优先恢复工程自己的视图。
- 网格透明度只影响网格和背景参考线，不影响音符透明度。
- 设置文件中未知或旧字段仍由 SettingsManager 合并保留；删除默认字段不会自动清理用户已有 JSON 中的历史键。
- 系统主题识别基于 Qt 当前窗口调色板；不同 Windows 主题、Qt Style 和高对比度设置仍需实际核对。
- 纵向缩放的默认值、滚动定位、音符图元重绘和播放期间调整缩放需作为同一组 GUI 回归项检查；不要仅凭 `compileall` 或单元测试判定通过。
- 十字线通过 `PianoRollScene.drawForeground()` 绘制，不创建 `QGraphicsItem`，因此不会进入 `itemAt()` 命中列表；默认鼠标离开不隐藏，可通过 `crosshair_hide_on_leave` 偏好设置选择隐藏。多选时，最近点击的音符作为定位锚点；没有明确焦点时按音符时间位置、音高和 ID 确定锚点。鼠标视口坐标被单独记录，水平/垂直滚动条变化时重新映射到场景坐标，避免鼠标静止而视图滚动后定位线漂移。

### 4.3 设置验收清单

- 修改设置后点 Apply，实际功能立即变化。
- 点 Cancel 不应保存尚未应用的改动；已单独点击 Apply 的改动应保持已应用状态。
- 重启程序后设置仍然保留。
- 恢复默认后每个相关控件与实际行为都回到默认状态。
- 打开一个从未打开的 MIDI 文件时，默认缩放与音域生效；再次打开时恢复工程专属视图。
- 修改主题、音符颜色、网格透明度、工具快捷键、移动吸附和 Alt 连锁缩放分别验证实际效果。
- 十字线未选中音符时跟随鼠标；选中/多选音符时跟随当前焦点音符；取消选择后回到鼠标位置。
- 勾选“鼠标离开钢琴卷帘时隐藏十字定位线”，移出视口后隐藏、移回后恢复；关闭该选项则离开后仍可见。

---

## 5. P1：完善 MIDI 实时录音（V0.9.0 当前实现）

**核心录制链路已接入；真实 MIDI 设备验证待完成，Take 管理器仍是后续工作。**

V0.9.0 本轮在 V0.8.0 Note On / Note Off 录音基础上扩展控制器、表达消息、通道路由、输入延迟补偿和 Punch / Loop 录音。录制消息通过 RtMidi 回调信号转入 GUI 线程；工程模型仅在 GUI 线程更新。

### 5.1 已接入的实时控制器与原始消息录音

已实现：
- CC1 调制、CC7 音量、CC10 声像、CC11 表情、CC64 Sustain。
- Pitch Bend。
- Channel Pressure / Aftertouch、Polyphonic Key Pressure。
- 任意 CC、Program Change、Bank Select 等尚未提供专用 UI 的 Channel Message 以 RawMidiEvent 保存。
- 每个录制事件使用输入时间戳换算绝对 Tick，并写入路由目标轨道的 MIDI Channel。
- Note Off Release Velocity 保留。
- 控制器与原始事件先缓存，在 Take 结束时通过对象引用命令写入工程；Note、Controller、Raw Event 都进入该 Take 的撤销宏。
- 录音时关闭实时监听不影响录制；实时监听打开时，除 Note On/Off 外也转发其他 Channel Message。
- 停止监听、切换输入设备和结束录音时，释放活动监听音符，并向已打开的 Sustain 通道发送 CC64=0。

限制：
- 控制器和原始事件在 Take 结束时批量提交；当前没有录制过程中的实时曲线预览。
- 共享 MIDI Channel 的 Program / CC 状态仍按 MIDI Channel 全局生效；映射到共享通道的多个轨道仍会共享通道状态。

### 5.2 输入延迟补偿（已接入）

- 工具栏提供毫秒输入延迟补偿，范围 -500 至 +500 ms，按 5 ms 调整。
- **正数**表示输入设备/驱动导致消息到达偏晚，录音事件向时间轴前移；**负数**表示向后移动。
- 通过工程 tick_to_seconds / seconds_to_tick 和当前 Tempo Map 换算，不使用单一初始 BPM 估算。
- 结合当前播放速度倍率将真实毫秒映射到工程时间；0 ms 不改变时序。
- 当前是全局设置，不按设备分别保存；监听音频的声学延迟与记录事件时间补偿是两个独立概念。

### 5.3 多轨录音与输入通道路由（已接入）

- 新增“通道路由…”对话框，支持输入 Channel 1–16 分别指定目标工程轨道。
- 未映射输入通道使用开始录音时选定的轨道。
- 路由在录音开始时解析为 TrackData 对象引用，轨道重排后不会错误写入另一个轨道。
- 录音中的目标轨道被删除时自动结束当前录音，避免写入已失效轨道。
- Note、Controller、Raw Event 都写入相同映射目标轨道；记录的音符 Channel 使用目标轨道 Channel。
- 当前提供输入 Channel → 轨道映射；尚未提供按输入端口 + Channel 组合的多设备路由配置。

### 5.4 Punch In / Punch Out 与循环录音（已接入）

- 工具栏提供 Punch 开关、Punch In Tick 和 Punch Out Tick；Punch Out 必须大于 Punch In。
- 启用 Punch 后，录音从 Punch In 开始，仅记录范围内事件，到 Punch Out 自动停止；跨越 Punch Out 的未结束音符会在边界闭合。
- 循环录音可在 Punch 区间内循环；未启用 Punch 时循环全工程范围。
- 每轮循环结束时提交一个独立的 MIDI 录音 Take N QUndoStack 宏；每轮可单独撤销/重做。
- 当前 Take 会累积写入同一工程轨道，不是互斥的备选录音层；独立 Take 选择、试听、切换、合并和删除界面尚未实现。停止录音时结束当前 Take 并恢复录音前的循环设置。

### 5.5 仍待实现：Take 管理与录音扩展

- Take 列表与独立试听。
- 在多个 Take 之间选择活动版本，支持替换当前轨道片段或保留为多层候选。
- Take 合并、删除、重命名与导出。
- 按设备保存延迟补偿值。
- 多 MIDI 输入设备的联合路由、设备 + Channel 组合映射。
- 控制器录制期间实时预览/曲线绘制。


### 5.1 实时控制器录音

待支持：

- CC1 调制。
- CC7 音量。
- CC10 声像。
- CC11 表情。
- CC64 Sustain。
- Pitch Bend。
- Channel Pressure / Aftertouch。
- Polyphonic Key Pressure（可选，需评估 UI 与数据模型成本）。

要求：

- 录音时间戳必须转换为工程绝对 Tick，并服从当前 Tempo Map 与播放速度倍率。
- 监听与录音应是两个独立开关/行为：关闭录音时仍可选择监听；关闭监听时仍可录音。
- 输入消息不能直接在 RtMidi 回调线程修改 Qt GUI 或工程模型；继续采用线程安全的信号转发机制。
- 控制器录音应纳入一次录音的撤销宏，或具有清晰可理解的撤销分组策略。
- CC64 应保证停止录音、暂停、设备断开和程序关闭时不会造成延音踏板卡住。

### 5.2 录音延迟补偿

待支持：

- 可配置毫秒级输入延迟补偿。
- 明确正负方向：补偿值为正时，记录事件应向时间轴前移还是后移。
- 计算时使用当前 Tempo Map 将毫秒转换为 Tick，不能只按初始 BPM 估算。
- 可选择全局补偿或按设备保存补偿值。
- 录音监控音频延迟与记录事件的时间补偿应分别说明，避免混淆。

验收：

- 使用已知节拍的输入/回放参考，比较补偿前后的记录偏移。
- 测试不同 BPM、Tempo Map 变化和播放速度倍率。
- 补偿值为 0 时不得改变现有录音时序。

### 5.3 多轨录音与输入通道路由

待支持：

- 选择录音目标轨道。
- 选择输入 MIDI Channel → 目标轨道的映射。
- 支持单轨录音和多轨分轨录音两种模式。
- 明确录音时切换轨道、删除轨道、切换输入设备的处理方式。
- 录音期间不能将已开始的音符错误写入后来选中的轨道。

当前代码在录音开始时保存目标轨道引用，因此后续扩展应保留这一安全原则。

### 5.4 Punch In / Punch Out、循环录音与 Take

待支持：

- 设置 Punch In / Punch Out 的开始、结束 Tick。
- 播放到 Punch In 自动开始录音，到 Punch Out 自动停止录音。
- 指定循环范围并按循环轮次录制。
- 多次 Take 可分别保留、试听、选择、合并或删除。
- 每个 Take 应有明确撤销/重做语义，不能将多个 Take 混为一次不可逆修改。

### 5.5 MIDI 录音验收矩阵

- 设备插拔、端口刷新、端口断开和重新连接。
- 录音中途切换目标轨道。
- 同音高重叠 Note On / Note Off。
- Note On velocity=0 作为 Note Off。
- 停止录音时仍按住琴键。
- 录音时设备断开、程序关闭或播放到工程末尾。
- 监听开启/关闭与录音开启/关闭的组合。
- 不同 MIDI Channel、不同轨道乐器。
- Tempo Map、播放倍率、量化开启/关闭。
- 控制器输入、Pitch Bend 和 Sustain 状态释放。

没有真实 MIDI 键盘时，应使用模拟输入消息、Mock RtMidi 端口和自动化单元测试覆盖软件逻辑；但报告中仍应明确“未进行真实设备验证”。

---

## 6. P1：高级控制器编辑

**建议目标版本：V0.10.0**

当前控制器轨道支持点击空白添加事件、拖动节点、右键删除；Velocity 节点对应音符力度。尚缺少高效的曲线绘制和批量编辑工作流。

### 6.1 曲线绘制模式

待支持：

- 鼠标拖动连续绘制事件。
- 自由绘制、直线渐变、阶梯/保持值等工具。
- 按量化网格或固定 Tick 间隔生成采样点。
- 对快速拖动进行插值，避免因鼠标事件稀疏而产生曲线断点。
- 对过密事件提供抽稀 / 简化算法，避免生成数千个不必要的 CC。
- 预览状态下不立即写入工程；鼠标释放后以一个撤销命令提交。

说明：标准 MIDI CC 是离散事件。所谓线性、曲线等自动化形状，需要转换成一定密度的 MIDI CC 事件，必须让用户能够控制或理解采样密度。

### 6.2 批量事件编辑

待支持：

- 框选多个控制器事件。
- Shift / Ctrl 多选。
- 批量移动时间和值。
- 批量删除。
- 复制 / 粘贴控制器事件。
- 相对时间粘贴和绝对 Tick 定位。
- 事件量化。
- 事件值范围缩放、反转、整体偏移。

### 6.3 扩展事件类型

待支持：

- 任意 CC 0–127（可按 MIDI 规范标注保留 / 特殊用途编号）。
- Channel Pressure。
- Polyphonic Key Pressure。
- 更完善的 Pitch Bend 曲线。
- 可选的 RPN / NRPN 高级控制器编辑（应评估事件配对、数据入口和外部设备兼容性）。

### 6.4 控制器编辑验收

- 不同控制器类型的数值范围、中心值和离散状态显示正确。
- 自由绘制不会出现整块底色遮盖、曲线错位或时间轴不同步。
- 撤销 / 重做能恢复整次批量操作。
- 控制器数据保存、重新打开和实际播放结果一致。
- 同 Tick 多个事件顺序稳定。
- 大量事件下滚动、缩放和拖动仍可用。

---

## 7. P1：轨道、通道与乐器状态管理

当前允许多个轨道共享 MIDI Channel，但 Program Change、CC 和 Pitch Bend 等许多 MIDI 状态是按 Channel 生效，而不是按编辑器轨道生效。

### 7.1 通道共享冲突

示例：Track A 和 Track B 都使用 MIDI Channel 1，但分别设置 Piano 和 Violin。由于 Program Change 是 Channel 1 的状态，后发送的乐器变化可能影响两个轨道。

待完善：

- 当不同轨道共享通道但使用不同乐器时显示明确警告。
- 创建轨道时提供自动分配空闲通道的选项。
- 显示通道占用情况。
- 允许用户手动覆盖分配，但应说明共享通道的副作用。
- 通道复用时避免误以为两个轨道能独立控制 Program / CC / Pitch Bend。
- 评估轨道合并、按通道拆分等工具。

### 7.2 默认通道设置

V0.8.1 已明确默认通道的生效边界：

- `default_channel` 作为新工程第一条轨道及后续自动分配轨道的通道起点。
- 打开已有工程后，仍保留用户偏好的默认通道，供之后新增轨道使用。
- 在设置页 Apply 更改默认通道时，会立即更新当前工程后续新增轨道使用的默认通道；不会重写现有音符或既有轨道的 MIDI Channel。
- 共享通道的 Program / CC / Pitch Bend 冲突仍按 7.1 的规则处理；默认通道设置不代表轨道间通道状态隔离。

### 7.3 轨道元数据

待确定并统一保存策略：

- 轨道颜色。
- Mute / Solo。
- 默认 Program / Bank。
- 音量、声像。
- MIDI Channel / 多通道映射。
- 轨道显示状态与编辑器专属属性。

---

## 8. P2：Xuan 原生工程格式

**建议目标版本：V0.11.0**

目前标准 `.mid` 是工程主要保存格式。MIDI 适合跨软件交换，但不能完整表达 Xuan 编辑器专属状态。

例如当前模型包含 Mute / Solo 等轨道属性，而标准 MIDI 导出并不会完整保存所有编辑器状态。轨道颜色目前通过自定义 Text Meta Message 保存，属于项目私有扩展。

### 8.1 建议增加 `.xuan` 工程格式

建议原生工程至少保存：

- 标准 MIDI 音符、Tempo Map、Time Signature Map 和控制器事件。
- 轨道名称、颜色、乐器、Bank、Channel / 通道路由。
- Mute / Solo、音量、声像。
- 标记、歌词、关键签名等工程事件。
- 编辑器视图、缩放、滚动和显示偏好（可选择只保存工程相关设置）。
- 录音 Take（未来实现后）。
- 未识别但需要保留的原始 MIDI 消息。

### 8.2 格式设计要求

- 文件内部格式应可版本化，并明确 schema_version。
- 保存时采用原子写入，避免中断导致整个工程损坏。
- 打开旧版工程应有迁移机制。
- 应提供 `.xuan` ↔ 标准 MIDI 的导入 / 导出。
- 导出 MIDI 时明确哪些编辑器属性无法表达，必要时提示用户。
- 不应把用户绝对路径、私人 SoundFont 路径以外的敏感机器信息写入共享工程。

容器格式可以在 JSON + MIDI、ZIP + JSON + MIDI 等方案中选择；实际实现前应先给出格式设计与迁移方案，不要直接把临时 Python 对象序列化后当成稳定格式。

---

## 9. P2：编辑工作流与可用性增强

可以按用户反馈逐步选择，不应优先于 P0 数据完整性。

候选功能：

- 小节 / 拍 / Tick 标记系统。
- 时间轴 Marker / Cue Point 可视化。
- Key Signature 编辑。
- Lyrics / Text 事件编辑。
- 钢琴键盘音名和 C 八度线显示。
- 可选的音符吸附、移动吸附和默认音符长度。
- 通用 CC 选择与搜索。
- 更清楚的轨道通道占用指示。
- 编辑器主题跟随系统外观。
- 可配置快捷键（完整应用到 QAction / Shortcut）。
- 可保存和加载用户自定义颜色主题。
- 更详细的播放头位置显示（小节、拍、Tick、秒）。
- 大工程性能优化与 UI 自动化回归。

---

## 10. 测试与质量保障路线

### 10.1 现有自动化测试

当前仓库主要测试：

- `tests/test_controller_midi_roundtrip.py`：控制器 MIDI 保存 / 加载往返、Pitch Bend 数值映射。
- tests/test_recording_transport_math.py：录音量化、播放倍率时间换算、Tempo Map 感知输入延迟补偿。
- tests/test_recording_input.py：Mock RtMidi 输入下的输入 Channel 路由、Note Off Release Velocity、CC1/7/10/11/64、Pitch Bend、Aftertouch、Poly Aftertouch、任意 CC / Bank Select 原始事件保留、MIDI 保存重载、Punch Tick 过滤、循环边界、Sustain 监听释放。
- `tests/test_midi_compatibility_roundtrip.py`：多通道、Program / Bank、任意 CC、Aftertouch、SysEx、Meta、事件顺序、release velocity、多 Tempo / Time Signature、默认通道及不支持格式的显式拒绝。
- `tests/test_piano_roll_gui.py`：Qt offscreen 测试覆盖鼠标定位跟随、选中音符锚点、多选点击切换焦点、离开/返回显隐、绘制不增加 GraphicsItem 且不拦截 `itemAt()`、滚动时静止鼠标位置保持、重绘后多选焦点保留、音符标签重绘、默认纵向缩放、MainWindow 初始化与播放期间缩放。
- .github/workflows/ci.yml：Python 3.11 Ruff F821、compileall + unittest；安装 PyQt6 等运行依赖和 Ubuntu libegl1 / libgl1，设置 QT_QPA_PLATFORM=offscreen 与 SDL_AUDIODRIVER=dummy。V0.9.0 CI #64 的 34 项测试全部通过；#65 将验证随后提交的通道路由对话框容器修正。

这些测试不代表完整功能覆盖。后续每个新增功能都应提供对应的单元测试或集成测试。

### 10.2 建议补充的测试层次

| 测试层 | 主要目标 |
|---|---|
| 数据模型单元测试 | Tick 换算、事件边界、轨道 / 通道映射 |
| MIDI 往返测试 | 标准 MIDI 导入、保存、重新导入不丢事件 |
| 播放队列测试 | 同 Tick 排序、seek、pause / resume 状态恢复 |
| Mock RtMidi 测试 | 设备枚举、消息回调、端口断开、录音逻辑 |
| Qt GUI 测试 | 主窗口初始化、音符图元标签、控制器曲线、快捷键、设置行为、十字定位线、滚动坐标更新以及播放期间缩放 |
| Windows 音频测试 | MIDI 输出、FluidSynth、SoundFont、音效参数 |
| 硬件测试 | 外部键盘 Note / CC / Pitch Bend / Sustain 输入 |
| 发布测试 | PyInstaller onedir、无 Python 环境、DLL / SoundFont / 许可证 |

### 10.3 每次交付的最低检查

- Ruff `F821` 未定义名称检查通过；所有 Python 文件可通过 `compileall`。
- 所有自动化测试通过。
- MIDI 导入 / 导出新增用例通过。
- ZIP / 构建产物完整性检查通过。
- 检查 LICENSE、THIRD_PARTY_NOTICES.md 和 licenses/ 未意外删除。
- 说明实际进行过哪些测试、哪些未测试。
- 不要将静态检查、模拟输入或 Mock 测试描述成真实硬件测试。

---

## 11. 建议版本路线

以下是推荐顺序，可根据实际反馈调整：

| 版本 | 目标 | 核心内容 |
|---|---|---|
| **V0.8.1** | MIDI 兼容性与设置修复 | MIDI 数据兼容性与偏好设置实现；修复启动期初始化、音符标签导入及默认纵向缩放；新增 Vocaloid 风格非交互式十字定位线、鼠标离开隐藏选项、视图滚动跟随和重绘焦点保留；Qt offscreen GUI 回归通过，CI #44 通过（25/25）；等待 Windows GUI / MIDI / FluidSynth 实机回归 |
| **V0.9.0** | 完整录音系统 | CC / Pitch Bend / Sustain 录音、延迟补偿、多轨录音、Punch In/Out、循环录音、Take |
| **V0.10.0** | 高级控制器编辑 | 自由曲线绘制、插值、批量选择、复制粘贴、任意 CC、Aftertouch |
| **V0.11.0** | 原生工程与工作流 | `.xuan` 格式、轨道状态、Marker、Key Signature、Lyrics |
| **V1.0.0** | 正式版 | 数据兼容性、回归测试、GUI / 硬件 / 干净 Windows 验收、正式安装包和 Release |

**推荐实际执行顺序：** 用户完成 V0.8.1 Windows GUI / MIDI / FluidSynth 实机回归后，再进入 V0.9.0 录音增强 → V0.10.0 控制器编辑增强 → V0.11.0 原生工程格式 → V1.0.0 稳定性与发行。

---

## 12. 项目约定与不可忽略的约束

### 12.1 品牌名称

- 程序窗口、关于窗口、应用显示名和 Windows 可执行文件使用 **Xuan MIDI Editor**。
- README 可以保留 **Xuan MIDI Editor（弦）** 作为品牌说明。
- PyQt6 是技术依赖名称，不是产品名称；在技术介绍和许可证中仍应如实保留 PyQt6。

### 12.2 技术栈与目标环境

- Python 3.11 x64。
- PyQt6。
- mido + python-rtmidi。
- pygame（节拍器 / 辅助音频）。
- pyFluidSynth + FluidSynth 2.x（可选软件音源）。
- PyInstaller onedir，目标 Windows 10/11 x64。

### 12.3 工程架构注意事项

- MIDI 内部时间统一使用绝对 Tick；读取 MIDI delta time 时必须先累计为绝对 Tick。
- Tempo Map 的 Tick / 秒换算必须覆盖所有速度段，不能仅使用初始 BPM。
- RtMidi 回调位于工作线程；不要在回调线程直接修改 Qt 控件或 MIDI 工程对象。
- 播放、seek、pause / resume 必须正确恢复 Program、Bank、CC、Pitch Bend、Sustain 和持续音符状态。
- 同一 MIDI Channel 被多个轨道共享时，Program / CC 等 Channel 状态天然共享；不要制造“轨道属性可以独立控制共享通道”的错误假象。
- 用户工程数据修改应接入 QUndoStack；一次录音、一次曲线绘制等复合操作应尽可能作为单个撤销宏。
- 不应因为 UI 目前不支持某种 MIDI 事件，就在导入 / 保存时丢弃该事件。

### 12.4 许可证与打包

- 项目自身代码采用 GPL-3.0；保留根目录 LICENSE。
- 保留 THIRD_PARTY_NOTICES.md 和 licenses/ 中的第三方许可文件。
- 不要未经检查就将 FluidSynth DLL、SoundFont 或其他第三方二进制资源提交到公开仓库或发布包。
- 发布二进制时记录具体版本、来源、架构、许可证和 SHA-256。
- Windows 构建时分发完整 onedir 目录，不要只复制 EXE。

---

## 13. 每次开发后如何更新本文档

完成一个版本后，至少更新：

1. **版本路线表**：标记已完成、部分完成或延期。
2. **功能状态表**：只将实际实现并验证的内容标记为已实现。
3. **验收记录**：写明自动化测试、GUI 测试、设备测试、Windows 构建分别是否通过；对启动期和视图重绘类错误，应记录用户实际复测结果。
4. **已知问题**：新增尚未解决的问题，并在修复后注明对应提交。
5. **代码基线**：记录更新后的主分支提交 SHA 和日期。

推荐每一轮开发交付增加如下记录：

```text
版本：
基于提交：
新提交：
变更摘要：
自动化测试：
Windows GUI 测试：
MIDI / 音频硬件测试：
未验证项目：
已知问题：
本文档同步状态：
```

**最终原则：** 本文件用于帮助人和 AI 延续项目开发，但不能代替读取最新源码、检查 Git 历史和实际运行测试。遇到本文档与当前代码不一致时，应先核实差异，再更新本文档；不得直接把旧记录当成当前实现。
