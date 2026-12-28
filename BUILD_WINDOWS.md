# V0.9.0 开发版 Windows x64 构建指南

## 目标目录

使用 PyInstaller `onedir` 模式，发布时整体分发 `dist/XuanMIDIEditor/` 文件夹：

```text
XuanMIDIEditor/
├─ XuanMIDIEditor.exe
├─ _internal/                 # PyInstaller 6 运行时文件（具体布局由版本决定）
│  ├─ runtime/fluidsynth/     # FluidSynth DLL 与依赖
│  └─ soundfonts/             # 默认 GM SoundFont（若已提供）
└─ licenses/                  # 上游许可证与声明（发布者整理）
```

## 1. 构建环境

- Windows 10/11 x64
- 64 位 Python 3.11（与本项目实机测试环境一致）
- 建议在全新虚拟环境构建

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-build.txt
```

## 2. 放置运行库与音源

将经核对的 FluidSynth Windows x64 发行包 DLL 放入 `runtime/fluidsynth/`。至少需要 `libfluidsynth-3.dll`，并且必须同时放入该发行包要求的全部依赖 DLL；不要只复制主 DLL。SDL、libsndfile 等依赖是否需要，取决于所选 FluidSynth 构建配置。

推荐默认音源位置：`soundfonts/GeneralUser-GS.sf2`。源码 ZIP 不预置该大型二进制文件。请从 GeneralUser GS 官方仓库/作者主页取得，并随包保留其 License v2.0 原文及署名。

## 3. 构建

默认要求 FluidSynth 主 DLL 和默认 SoundFont 都已放置：

```powershell
python build_windows.py --clean
```

如果希望发布一个不附带默认 SoundFont 的包（用户首次启用 FluidSynth 时自行选择音源）：

```powershell
python build_windows.py --allow-missing-soundfont --clean
```

构建脚本必须在 Windows x64 上执行。不要在 Linux/macOS 上构建后将结果当作 Windows 发布包。

## 4. 发布检查

```powershell
python check_release.py
```

构建完成后启动 `dist/XuanMIDIEditor/XuanMIDIEditor.exe`，在干净 Windows x64 环境验证：

1. 默认 MIDI 输出后端能启动，窗口、文件打开/保存和编辑功能正常。
2. FluidSynth 后端能加载默认 SF2 并发声。
3. 混响、合唱设置应用后生效。
4. 用户自选 SF2/SF3 能加载；无效路径有明确提示，不导致崩溃。
5. 无 MIDI 输入设备时仍能使用 FluidSynth API 直接播放。
6. DLL 缺失时程序能回退到 MIDI 后端并给出可理解的错误信息。
7. 在未安装 Python 的 Windows 机器上测试发布目录。

## 5. 许可证与版本记录

将 FluidSynth 发行包中的许可证/声明、GeneralUser GS 对应版本许可，以及 PyQt6/Qt 和其他组件适用的许可文件整理到发布目录的 `licenses/`。在发布说明中记录每个二进制文件的来源、版本、架构和 SHA-256。不要分发来源不明或无法确认再分发权限的 DLL/SoundFont。

## 当前源码包的资源状态

本源码 ZIP 仅提供构建脚本和资源目录说明；不含 FluidSynth DLL，也不含 GeneralUser-GS.sf2。原因是这些二进制资源必须按具体官方发行版本核对依赖与许可，不能用空文件或未经验证的文件冒充。准备好资源后即可运行上述构建流程。
