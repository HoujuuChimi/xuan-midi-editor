"""FluidSynth 实时音源封装。依赖 pyfluidsynth 与本机 FluidSynth 2.x 动态库。"""
from __future__ import annotations

import os
import sys
from pathlib import Path


class FluidSynthUnavailable(RuntimeError):
    pass


class FluidSynthEngine:
    """轻量封装 pyfluidsynth；音频驱动由 FluidSynth 自己的后台线程运行。"""

    def __init__(self, gain: float = 0.7, sample_rate: int = 44100, effects: dict | None = None):
        self._dll_handles = []
        self._prepare_dll_search()
        try:
            import fluidsynth
        except Exception as exc:
            raise FluidSynthUnavailable(
                "无法加载 pyFluidSynth/FluidSynth。请先安装 requirements.txt，\n"
                "并确保 FluidSynth 2.x 的动态库（Windows: libfluidsynth-3.dll）可用。\n"
                f"详细信息：{exc}"
            ) from exc

        self._module = fluidsynth
        try:
            self.synth = fluidsynth.Synth(
                gain=max(0.05, min(2.0, float(gain))),
                samplerate=int(sample_rate),
                channels=16,
                **{
                    "synth.polyphony": 256,
                    "synth.reverb.active": 1,
                    "synth.reverb.room-size": 0.2,
                    "synth.reverb.damp": 0.0,
                    "synth.reverb.width": 100.0,
                    "synth.reverb.level": 0.7,
                    "synth.chorus.active": 1,
                    "synth.chorus.nr": 3,
                    "synth.chorus.level": 0.35,
                    "synth.chorus.speed": 0.3,
                    "synth.chorus.depth": 8.0,
                },
            )
            # Windows 上显式使用 DirectSound，避免自动选择不合适的 SDL 音频驱动。
            audio_driver = "dsound" if sys.platform == "win32" else None
            result = self.synth.start(driver=audio_driver)
            if result not in (None, 0):
                raise RuntimeError(f"FluidSynth 音频驱动启动失败（代码 {result}）")
        except Exception as exc:
            try:
                if hasattr(self, "synth"):
                    self.synth.delete()
            except Exception:
                pass
            raise FluidSynthUnavailable(f"FluidSynth 初始化或音频设备启动失败：{exc}") from exc

        self.soundfont_id = -1
        self.soundfont_path = ""
        # MIDI Bank Select 是通道状态；只有收到 CC0 / CC32 后才覆盖 GM 默认银行。
        self._bank_msb: list[int | None] = [None] * 16
        self._bank_lsb: list[int | None] = [None] * 16
        self.closed = False
        self.effects = {}
        try:
            self.set_effects(effects or {})
        except Exception:
            try:
                self.synth.delete()
            finally:
                self.closed = True
                self.synth = None
            raise

    def _prepare_dll_search(self):
        """优先从程序随附目录寻找 DLL；也允许用户系统已安装 FluidSynth。"""
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        candidates = [
            base / "runtime" / "fluidsynth",
            base / "fluidsynth" / "bin",
            base / "bin",
        ]
        for folder in candidates:
            if folder.is_dir():
                try:
                    if hasattr(os, "add_dll_directory"):
                        self._dll_handles.append(os.add_dll_directory(str(folder)))
                    os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
                except OSError:
                    pass

    def load_soundfont(self, filename: str):
        path = Path(filename).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"找不到 SoundFont 文件：{path}")
        if self.soundfont_path == str(path) and self.soundfont_id >= 0:
            return self.soundfont_id
        new_id = int(self.synth.sfload(str(path), 1))
        if new_id < 0:
            raise RuntimeError("FluidSynth 无法加载该 SoundFont，请确认文件为有效的 SF2/SF3 文件。")
        old_id = self.soundfont_id
        self.soundfont_id = new_id
        self.soundfont_path = str(path)
        if old_id >= 0:
            try:
                self.synth.sfunload(old_id, 0)
            except Exception:
                pass
        return new_id

    def select_program(self, channel: int, program: int, bank: int | None = None):
        if self.soundfont_id < 0:
            raise RuntimeError("尚未加载 SoundFont")
        channel = int(channel) % 16
        if bank is None:
            msb = self._bank_msb[channel]
            lsb = self._bank_lsb[channel]
            if msb is None and lsb is None:
                selected_bank = 128 if channel == 9 else 0
            else:
                selected_bank = ((0 if msb is None else int(msb)) << 7) | (0 if lsb is None else int(lsb))
        else:
            selected_bank = max(0, int(bank))
        result = self.synth.program_select(
            channel, self.soundfont_id, selected_bank,
            max(0, min(127, int(program)))
        )
        if result not in (None, 0):
            raise RuntimeError(f"选择 GM 乐器失败（代码 {result}）")

    def send(self, message):
        channel = int(getattr(message, "channel", 0)) % 16
        kind = message.type
        if kind == "program_change":
            self.select_program(channel, message.program)
        elif kind == "control_change":
            control = int(message.control)
            value = max(0, min(127, int(message.value)))
            self.synth.cc(channel, control, value)
            if control == 0:
                self._bank_msb[channel] = value
            elif control == 32:
                self._bank_lsb[channel] = value
        elif kind == "note_on":
            if message.velocity <= 0:
                self.synth.noteoff(channel, message.note)
            else:
                self.synth.noteon(channel, message.note, message.velocity)
        elif kind == "note_off":
            self.synth.noteoff(channel, message.note)
        elif kind == "pitchwheel":
            self.synth.pitch_bend(channel, max(0, min(16383, message.pitch + 8192)))
        elif kind == "aftertouch":
            self.synth.channel_pressure(channel, message.value)
        elif kind == "polytouch":
            self.synth.key_pressure(channel, message.note, message.value)

    def all_notes_off(self):
        if self.closed:
            return
        for channel in range(16):
            try:
                self.synth.cc(channel, 120, 0)
                self.synth.cc(channel, 123, 0)
                self.synth.cc(channel, 64, 0)
            except Exception:
                pass
        self._bank_msb = [None] * 16
        self._bank_lsb = [None] * 16


    def set_effects(self, effects: dict | None = None):
        """实时更新混响/合唱；优先调用 FluidSynth 专用实时效果接口。"""
        if self.closed:
            return
        values = dict(effects or {})
        room_size = max(0.0, min(1.0, float(values.get("reverb_room_size", 0.2))))
        damping = max(0.0, min(1.0, float(values.get("reverb_damping", 0.0))))
        width = max(0.0, min(100.0, float(values.get("reverb_width", 100.0))))
        reverb_level = max(0.0, min(1.0, float(values.get("reverb_level", 0.7))))
        if not bool(values.get("reverb_enabled", True)):
            reverb_level = 0.0

        voices = max(1, min(99, int(values.get("chorus_voices", 3))))
        chorus_level = max(0.0, min(10.0, float(values.get("chorus_level", 0.35))))
        speed = max(0.1, min(5.0, float(values.get("chorus_speed", 0.3))))
        depth = max(0.0, min(21.0, float(values.get("chorus_depth", 8.0))))
        waveform = 1 if str(values.get("chorus_waveform", "sine")) == "triangle" else 0
        if not bool(values.get("chorus_enabled", True)):
            chorus_level = 0.0

        # pyFluidSynth 暴露的 set_reverb/set_chorus 对应 FluidSynth 的实时 API，
        # 避免仅修改初始化设置却没有改变正在运行的合成器。
        if hasattr(self.synth, "set_reverb"):
            result = self.synth.set_reverb(room_size, damping, width, reverb_level)
            if result not in (None, 0):
                raise RuntimeError(f"FluidSynth 混响参数更新失败（代码 {result}）")
        else:
            for key, value in {
                "synth.reverb.room-size": room_size,
                "synth.reverb.damp": damping,
                "synth.reverb.width": width,
                "synth.reverb.level": reverb_level,
            }.items():
                result = self.synth.setting(key, value)
                if result not in (None, 0, True):
                    raise RuntimeError(f"FluidSynth 混响参数更新失败：{key}")

        if hasattr(self.synth, "set_chorus"):
            result = self.synth.set_chorus(voices, chorus_level, speed, depth, waveform)
            if result not in (None, 0):
                raise RuntimeError(f"FluidSynth 合唱参数更新失败（代码 {result}）")
        else:
            for key, value in {
                "synth.chorus.nr": voices,
                "synth.chorus.level": chorus_level,
                "synth.chorus.speed": speed,
                "synth.chorus.depth": depth,
            }.items():
                result = self.synth.setting(key, value)
                if result not in (None, 0, True):
                    raise RuntimeError(f"FluidSynth 合唱参数更新失败：{key}")
        self.effects = values

    def set_gain(self, gain: float):
        self.synth.setting("synth.gain", max(0.05, min(2.0, float(gain))))

    def close(self):
        if self.closed:
            return
        self.all_notes_off()
        try:
            self.synth.delete()
        finally:
            self.closed = True
            self.synth = None
