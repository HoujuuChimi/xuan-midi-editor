# PyInstaller onedir specification; build on Windows x64.
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH)

binaries = []
runtime_dir = ROOT / "runtime" / "fluidsynth"
if runtime_dir.is_dir():
    for dll in runtime_dir.glob("*.dll"):
        binaries.append((str(dll), "runtime/fluidsynth"))

datas = []
for folder_name in ("soundfonts", "licenses"):
    folder = ROOT / folder_name
    if folder.is_dir():
        datas.append((str(folder), folder_name))
for filename in ("README.md", "THIRD_PARTY_NOTICES.md", "BUILD_WINDOWS.md", "LICENSE"):
    file_path = ROOT / filename
    if file_path.is_file():
        datas.append((str(file_path), "."))
for runtime_readme in (ROOT / "runtime" / "fluidsynth" / "README.md",):
    if runtime_readme.is_file():
        datas.append((str(runtime_readme), "runtime/fluidsynth"))

hiddenimports = [
    "fluidsynth",
    "rtmidi",
    "mido.backends.rtmidi",
    "pygame",
    "PyQt6.sip",
]
hiddenimports += collect_submodules("mido.backends")

analysis = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="XuanMIDIEditor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="XuanMIDIEditor",
)
