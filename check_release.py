"""检查源码包或 PyInstaller onedir 目录的发布资源布局。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def main() -> int:
    frozen = ROOT / "dist" / "XuanMIDIEditor"
    app_root = frozen if frozen.is_dir() else ROOT
    internal = app_root / "_internal"
    resource_root = internal if internal.is_dir() else app_root
    checks = {
        "主程序入口": app_root / ("XuanMIDIEditor.exe" if frozen.is_dir() else "main.py"),
        "FluidSynth 运行库目录": resource_root / "runtime" / "fluidsynth",
        "SoundFont 目录": resource_root / "soundfonts",
        "项目 GPLv3 许可证": (app_root / "licenses" / "PROJECT-LICENSE-GPLv3.txt") if frozen.is_dir() else ROOT / "LICENSE",
        "第三方许可证说明": (app_root / "licenses" / "THIRD_PARTY_NOTICES.md") if frozen.is_dir() else ROOT / "THIRD_PARTY_NOTICES.md",
        "许可证目录": (app_root / "licenses") if frozen.is_dir() else ROOT / "licenses",
    }
    failed = False
    for label, path in checks.items():
        ok = path.exists()
        print(f"{'[OK]' if ok else '[缺失]'} {label}: {path}")
        failed |= not ok
    dll_dir = checks["FluidSynth 运行库目录"]
    dlls = sorted(dll_dir.glob("*.dll")) if dll_dir.is_dir() else []
    print(f"发现 FluidSynth DLL：{len(dlls)} 个")
    if frozen.is_dir() and not dlls:
        print("[缺失] 发布目录没有 FluidSynth DLL")
        failed = True
    sf_dir = checks["SoundFont 目录"]
    sf2 = sf_dir / "GeneralUser-GS.sf2"
    print(f"默认 GeneralUser-GS.sf2：{'存在' if sf2.is_file() else '未附带'}")
    if frozen.is_dir() and not (app_root / "release_manifest.json").is_file():
        print("[提示] 未找到 release_manifest.json")
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
