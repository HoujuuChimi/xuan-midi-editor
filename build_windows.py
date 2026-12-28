"""Windows x64 onedir release builder for Xuan MIDI Editor."""
from __future__ import annotations
import argparse
import hashlib
import json
from importlib import metadata
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime" / "fluidsynth"
SOUNDFONTS = ROOT / "soundfonts"
DIST = ROOT / "dist"


def validate_assets(require_soundfont: bool) -> list[str]:
    errors: list[str] = []
    if sys.platform != "win32":
        errors.append("此脚本必须在 Windows 上运行；请在 Windows x64 + Python x64 环境构建。")
    if sys.maxsize <= 2**32:
        errors.append("当前 Python 不是 64 位版本。")
    if not (RUNTIME / "libfluidsynth-3.dll").is_file():
        errors.append(f"缺少 {RUNTIME / 'libfluidsynth-3.dll'}")
    if require_soundfont and not (SOUNDFONTS / "GeneralUser-GS.sf2").is_file():
        errors.append(f"缺少默认音源 {SOUNDFONTS / 'GeneralUser-GS.sf2'}")
    for path in RUNTIME.glob("*.dll"):
        if path.stat().st_size == 0:
            errors.append(f"DLL 文件为空：{path.name}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="构建 Xuan MIDI Editor Windows x64 发布目录")
    parser.add_argument("--allow-missing-soundfont", action="store_true",
                        help="允许不附带默认 SoundFont（FluidSynth 模式需用户自行选择音源）")
    parser.add_argument("--clean", action="store_true", help="构建前清理 dist/build")
    args = parser.parse_args()

    errors = validate_assets(require_soundfont=not args.allow_missing_soundfont)
    if errors:
        print("发布资源检查失败：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        print("请先阅读 BUILD_WINDOWS.md，放入对应的官方运行库和已获许可的 SoundFont。", file=sys.stderr)
        return 2

    if args.clean:
        for path in (DIST, ROOT / "build"):
            if path.exists():
                shutil.rmtree(path)

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "XuanMIDIEditor.spec"]
    print("执行：", " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode:
        return result.returncode

    output = DIST / "XuanMIDIEditor"
    exe = output / "XuanMIDIEditor.exe"
    if not exe.is_file():
        print(f"构建结束但未找到可执行文件：{exe}", file=sys.stderr)
        return 3
    licenses = output / "licenses"
    licenses.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", licenses / "THIRD_PARTY_NOTICES.md")
    if (ROOT / "LICENSE").is_file():
        shutil.copy2(ROOT / "LICENSE", licenses / "PROJECT-LICENSE-GPLv3.txt")
    source_licenses = ROOT / "licenses"
    if source_licenses.is_dir():
        for item in source_licenses.iterdir():
            if item.is_file():
                shutil.copy2(item, licenses / item.name)
    manifest_files = sorted(list((output / "_internal" / "runtime" / "fluidsynth").glob("*.dll"))
                            + list((output / "_internal" / "soundfonts").glob("*.sf2"))
                            + list((output / "_internal" / "soundfonts").glob("*.sf3")))
    manifest = {
        "application": "Xuan MIDI Editor",
        "version": "0.9.0-dev",
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "architecture": "Windows x64",
        "python_packages": {name: version for name, version in sorted(
            ((dist.metadata.get("Name", ""), dist.version) for dist in metadata.distributions()),
            key=lambda item: item[0].lower()) if name},
        "assets": [{"file": str(path.relative_to(output)),
                    "size": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in manifest_files],
    }
    (output / "release_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"构建完成：{exe}")
    print("请将整个 XuanMIDIEditor 文件夹一起分发，不要单独复制 EXE。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
