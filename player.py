"""走带控制：QTimer 推进播放位置，mido/rtmidi 输出 MIDI，pygame 播放节拍器音。"""
from __future__ import annotations
import math
import struct
import time
from pathlib import Path
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
import mido
from recording_utils import scaled_elapsed_seconds

try:
    import pygame
except Exception:  # pygame 音频后端不可用时仍可使用 MIDI 输出
    pygame = None


class MidiPlayer(QObject):
    positionChanged = pyqtSignal(int)
    playbackFinished = pyqtSignal()
    outputStatusChanged = pyqtSignal(str)
    backendChanged = pyqtSignal(str)
    midiInputMessageReceived = pyqtSignal(object, float)
    countInBeatChanged = pyqtSignal(int, int)
    countInFinished = pyqtSignal()
    looped = pyqtSignal(int)
    recordingRangeFinished = pyqtSignal(int)

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._on_timer)
        self.output = None
        self.output_name = "未连接"
        self.output_status = "正在初始化 MIDI 输出…"
        self.input = None
        self.input_name = "未连接"
        self.playback_speed = 1.0
        self.counting_in = False
        self._count_in_total = 0
        self._count_in_index = 0
        self._count_in_next_time = 0.0
        self._count_in_interval = 0.5
        self._count_in_callback = None
        self._count_in_start_tick = 0
        self.bpm = project.tempo_bpm
        self.loop_enabled = False
        self.loop_start_tick = 0
        self.loop_end_tick = None
        self.metronome_enabled = False
        self.playing = False
        self.recording_mode = False
        self.current_tick = 0
        self._start_tick = 0
        self._start_time = 0.0
        self._start_seconds = 0.0
        self._events = []
        self._event_index = 0
        self._last_beat = None
        self._click_high = None
        self._click_low = None
        self._tone_cache = {}
        self._preview_active = {}
        # 双后端：默认保持 V0.4 的原有 MIDI 输出，FluidSynth 按需初始化。
        self.backend_mode = "midi"
        self.fluid_engine = None
        self.soundfont_path = ""
        self.fluid_gain = 0.7
        self._open_midi_output()
        self._init_metronome()

    @staticmethod
    def _ensure_midi_backend():
        mido.set_backend("mido.backends.rtmidi")

    @classmethod
    def list_input_names(cls) -> list[str]:
        try:
            cls._ensure_midi_backend()
            return list(mido.get_input_names())
        except Exception:
            return []

    @classmethod
    def list_output_names(cls) -> list[str]:
        try:
            cls._ensure_midi_backend()
            return list(mido.get_output_names())
        except Exception:
            return []

    def _open_midi_output(self):
        """默认尝试打开首个输出；用户可随后在主工具栏中切换设备。"""
        try:
            self._ensure_midi_backend()
            names = mido.get_output_names()
            if names:
                self.select_output_device(names[0])
            else:
                self._set_output_status("未发现 MIDI 输出设备（播放将尝试使用 pygame 简易音色预览）")
        except Exception as exc:
            self.output = None
            self.output_name = "未连接"
            self._set_output_status(f"MIDI 输出不可用：{exc}；将尝试 pygame 简易音色预览")

    def select_output_device(self, name: str | None):
        """切换 MIDI 输出端口；空名称表示断开外部输出。"""
        requested = str(name or "").strip()
        if requested == self.output_name or (not requested and self.output is None):
            return
        # 先打开新端口，失败时保留旧端口与当前播放状态。
        new_output = None
        if requested:
            self._ensure_midi_backend()
            available = list(mido.get_output_names())
            if requested not in available:
                raise RuntimeError(f"找不到 MIDI 输出设备：{requested}")
            new_output = mido.open_output(requested)

        was_playing = bool(self.playing and self.backend_mode == "midi")
        if was_playing:
            self._update_position()
            self.timer.stop()
            self.playing = False
        # 必须在关闭旧端口前释放旧设备上的持续音符，避免切换端口后卡音。
        if self.output is not None and self.backend_mode == "midi":
            for channel in range(16):
                try:
                    self.output.send(mido.Message("control_change", channel=channel, control=64, value=0))
                    self.output.send(mido.Message("control_change", channel=channel, control=123, value=0))
                except Exception:
                    break
        old_output = self.output
        self.output = new_output
        self.output_name = requested or "未连接"
        if old_output is not None:
            try:
                old_output.close()
            except Exception:
                pass
        if requested:
            self._set_output_status(f"MIDI 输出：{self.output_name}")
        else:
            self._set_output_status("MIDI 输出已断开；将尝试使用 pygame 简易音频预览")
        if was_playing:
            self._start_from_tick(self.current_tick)

    def select_input_device(self, name: str | None):
        """切换 MIDI 输入端口。回调线程只向 Qt 信号投递消息，不直接操作工程。"""
        requested = str(name or "").strip()
        if requested == self.input_name and (self.input is not None or not requested):
            return
        new_input = None
        if requested:
            self._ensure_midi_backend()
            available = list(mido.get_input_names())
            if requested not in available:
                raise RuntimeError(f"找不到 MIDI 输入设备：{requested}")
            new_input = mido.open_input(requested, callback=self._on_midi_input_callback)
        old_input = self.input
        self.input = new_input
        self.input_name = requested or "未连接"
        if old_input is not None:
            try:
                old_input.close()
            except Exception:
                pass
        self._set_output_status(f"MIDI 输入：{self.input_name}" if requested else "MIDI 输入已断开")

    def _on_midi_input_callback(self, message):
        """RtMidi 工作线程回调；复制消息并通过 Qt queued signal 转交主线程。"""
        try:
            self.midiInputMessageReceived.emit(message.copy(), time.perf_counter())
        except Exception:
            # 关闭端口与回调竞态期间不允许异常逃逸到 RtMidi 线程。
            pass

    def _set_output_status(self, message: str):
        self.output_status = message
        self.outputStatusChanged.emit(message)

    def _init_metronome(self):
        """用 pygame mixer 生成短促正弦波作为节拍器提示音。"""
        if pygame is None:
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=1, buffer=512)
            pygame.mixer.set_num_channels(32)
            self._click_high = self._make_click(1000)
            self._click_low = self._make_click(720)
        except Exception:
            self._click_high = self._click_low = None

    @staticmethod
    def _make_click(frequency: int):
        sample_rate = 44100
        count = int(sample_rate * 0.045)
        frames = bytearray()
        for i in range(count):
            envelope = 1.0 - i / count
            sample = int(10000 * envelope * math.sin(2 * math.pi * frequency * i / sample_rate))
            frames.extend(struct.pack("<h", sample))
        return pygame.mixer.Sound(buffer=bytes(frames))

    def _make_tone(self, pitch: int):
        """生成简易正弦波音色，作为未连接 MIDI 输出时的预览后备。"""
        if pygame is None:
            return None
        if pitch in self._tone_cache:
            return self._tone_cache[pitch]
        sample_rate = 44100
        frequency = 440.0 * (2.0 ** ((pitch - 69) / 12.0))
        count = int(sample_rate * 0.25)
        frames = bytearray()
        for i in range(count):
            envelope = min(1.0, i / 150.0) * min(1.0, (count - i) / 500.0)
            sample = int(5500 * envelope * math.sin(2 * math.pi * frequency * i / sample_rate))
            frames.extend(struct.pack("<h", sample))
        sound = pygame.mixer.Sound(buffer=bytes(frames))
        self._tone_cache[pitch] = sound
        return sound

    def _preview_message(self, message):
        """MIDI 输出不可用时，用 pygame 播放简单音高预览。"""
        if pygame is None or not pygame.mixer.get_init():
            return
        if message.type not in ("note_on", "note_off"):
            return
        key = (message.channel, message.note)
        if message.type == "note_on" and message.velocity > 0:
            sound = self._make_tone(message.note)
            if sound is not None:
                channel = sound.play(loops=-1)
                if channel is not None:
                    channel.set_volume(message.velocity / 127.0)
                    self._preview_active.setdefault(key, []).append(channel)
        elif message.type in ("note_off", "note_on"):
            channels = self._preview_active.get(key, [])
            if channels:
                channel = channels.pop(0)
                channel.stop()
            if not channels:
                self._preview_active.pop(key, None)

    def set_project(self, project):
        self.stop()
        self.project = project
        self.bpm = project.tempo_bpm
        if self.fluid_engine is not None:
            for track in self.project.tracks:
                try:
                    self.fluid_engine.select_program(track.channel, track.program)
                except Exception:
                    pass

    def initialize_fluidsynth(self, soundfont_path: str, gain: float | None = None, effects: dict | None = None):
        """按需初始化 FluidSynth 并加载 SoundFont；失败时保留原 MIDI 后端。"""
        from fluidsynth_engine import FluidSynthEngine
        target_gain = self.fluid_gain if gain is None else float(gain)
        if self.fluid_engine is None:
            self.fluid_engine = FluidSynthEngine(gain=target_gain, effects=effects)
        else:
            self.fluid_engine.set_gain(target_gain)
            if effects is not None:
                self.fluid_engine.set_effects(effects)
        self.fluid_engine.load_soundfont(soundfont_path)
        self.soundfont_path = str(soundfont_path)
        self.fluid_gain = target_gain
        for track in self.project.tracks:
            self.fluid_engine.select_program(track.channel, track.program)
        self._set_output_status(f"FluidSynth 已加载音源：{Path(soundfont_path).name}")
        return True

    def set_fluidsynth_effects(self, effects: dict):
        if self.fluid_engine is not None:
            self.fluid_engine.set_effects(effects)

    def set_fluidsynth_gain(self, gain: float):
        self.fluid_gain = max(0.05, min(2.0, float(gain)))
        if self.fluid_engine is not None:
            self.fluid_engine.set_gain(self.fluid_gain)

    def set_backend(self, mode: str):
        """切换后端时保留播放头位置并停止当前声音；不会自动续播。"""
        mode = str(mode).lower()
        if mode not in ("midi", "fluidsynth"):
            raise ValueError(f"未知播放后端：{mode}")
        if mode == "fluidsynth" and self.fluid_engine is None:
            raise RuntimeError("请先加载 SoundFont 并初始化 FluidSynth。")
        if mode == self.backend_mode:
            return
        if self.playing:
            self._update_position()
        self.timer.stop()
        self.playing = False
        self._all_notes_off()  # 在切换前端仍然有效的后端上清除残留音符。
        self.backend_mode = mode
        self.backendChanged.emit(mode)
        if mode == "fluidsynth":
            self._set_output_status(f"播放后端：FluidSynth（{Path(self.soundfont_path).name}）")
        else:
            self._set_output_status(f"播放后端：原有 MIDI 输出（{self.output_name}）")
        self.positionChanged.emit(self.current_tick)

    def preview_note(self, program: int, channel: int, pitch: int, velocity: int,
                     soundfont_path: str = "", restore_program: int | None = None):
        """试听所选乐器：FluidSynth 后端用软件音源，MIDI 后端走当前 MIDI 输出。"""
        channel = int(channel) % 16
        self._preview_channel = channel
        self._preview_restore_program = restore_program
        self._preview_backend = self.backend_mode
        if self.backend_mode == "fluidsynth":
            if not soundfont_path:
                raise RuntimeError("FluidSynth 模式需要先配置 SoundFont 文件。")
            self.initialize_fluidsynth(soundfont_path)
            self.fluid_engine.select_program(channel, program)
            self.fluid_engine.synth.noteon(channel, int(pitch), int(velocity))
            return
        if self.output is not None:
            self.output.send(mido.Message("program_change", channel=channel, program=int(program)))
            self.output.send(mido.Message("note_on", channel=channel, note=int(pitch), velocity=int(velocity)))
        else:
            self._preview_message(mido.Message("note_on", channel=channel, note=int(pitch), velocity=int(velocity)))

    def stop_preview(self, channel: int = 0, pitch: int = 60, restore_program: int | None = None):
        channel = int(channel) % 16
        backend = getattr(self, "_preview_backend", self.backend_mode)
        if backend == "fluidsynth" and self.fluid_engine is not None:
            try:
                self.fluid_engine.synth.noteoff(channel, int(pitch))
                program = restore_program if restore_program is not None else getattr(self, "_preview_restore_program", None)
                if program is not None:
                    self.fluid_engine.select_program(channel, int(program))
            except Exception:
                pass
        elif self.output is not None:
            try:
                self.output.send(mido.Message("note_off", channel=channel, note=int(pitch), velocity=0))
                program = restore_program if restore_program is not None else getattr(self, "_preview_restore_program", None)
                if program is not None:
                    self.output.send(mido.Message("program_change", channel=channel, program=int(program)))
            except Exception:
                pass
        else:
            self._preview_message(mido.Message("note_off", channel=channel, note=int(pitch), velocity=0))

    def set_bpm(self, bpm: int):
        if self.playing:
            self._update_position()
        self.bpm = max(20, min(300, int(bpm)))
        self.project.set_tempo_at_tick(0, self.bpm)
        if self.playing:
            self._start_tick = self.current_tick
            self._start_seconds = self.project.tick_to_seconds(self.current_tick)
            self._start_time = time.perf_counter()

    def set_playback_speed(self, speed: float):
        """设置独立播放倍率；不修改 MIDI 工程的 BPM/Tempo Map。"""
        value = max(0.25, min(2.0, float(speed)))
        if abs(value - self.playback_speed) < 1e-9:
            return
        if self.playing:
            self._update_position()
        self.playback_speed = value
        if self.playing:
            self._start_tick = self.current_tick
            self._start_seconds = self.project.tick_to_seconds(self.current_tick)
            self._start_time = time.perf_counter()

    def start_count_in(self, beats: int, callback=None):
        """启动预备拍；完成后调用 callback，正常播放/录音从原播放头位置开始。"""
        beats = max(0, min(8, int(beats)))
        if self.playing:
            self._update_position()
            self.pause()
        self.cancel_count_in()
        self._count_in_start_tick = int(self.current_tick)
        self._count_in_callback = callback
        if beats <= 0:
            self._finish_count_in()
            return
        self.counting_in = True
        self._count_in_total = beats
        self._count_in_index = 0
        tempo_us = self.project.tempo_at_tick(self.current_tick)
        local_bpm = 60_000_000.0 / max(1, int(tempo_us))
        self._count_in_interval = 60.0 / max(1.0, local_bpm) / self.playback_speed
        now = time.perf_counter()
        self._count_in_next_time = now
        self._count_in_click(0)
        self._count_in_index = 1
        self._count_in_next_time = now + self._count_in_interval
        self.countInBeatChanged.emit(1, beats)
        self.timer.start()

    def _count_in_click(self, index: int):
        if pygame is None or not pygame.mixer.get_init():
            return
        sound = self._click_high if index == 0 else self._click_low
        if sound is not None:
            try:
                sound.play()
            except Exception:
                pass

    def _update_count_in(self):
        now = time.perf_counter()
        while self.counting_in and now >= self._count_in_next_time:
            if self._count_in_index >= self._count_in_total:
                self._finish_count_in()
                return
            self._count_in_click(self._count_in_index)
            self._count_in_index += 1
            self.countInBeatChanged.emit(self._count_in_index, self._count_in_total)
            self._count_in_next_time += self._count_in_interval

    def _finish_count_in(self):
        callback = self._count_in_callback
        self._count_in_callback = None
        was_counting = self.counting_in
        self.counting_in = False
        if was_counting:
            self.timer.stop()
            self.countInFinished.emit()
        if callback is not None:
            callback()

    def cancel_count_in(self):
        if self.counting_in:
            self.counting_in = False
            self.timer.stop()
        self._count_in_callback = None

    def tick_at_time(self, timestamp: float | None = None) -> int:
        """将单调时钟时间戳转换为播放时间轴 Tick，供 MIDI 录音打点。"""
        if not self.playing:
            return max(0, int(self.current_tick))
        now = time.perf_counter() if timestamp is None else float(timestamp)
        elapsed = scaled_elapsed_seconds(now - self._start_time, self.playback_speed)
        return max(0, int(self.project.seconds_to_tick(self._start_seconds + elapsed)))

    def send_live_message(self, message):
        """将单条外部 MIDI Channel Message 原样转发到当前播放后端。"""
        if message is None or getattr(message, "is_meta", False):
            return
        try:
            self._send_message(message.copy(time=0))
        except (AttributeError, TypeError, ValueError):
            return

    def set_loop_range(self, start_tick: int = 0, end_tick: int | None = None):
        """设置循环区间；end=None 表示整个工程。"""
        start = max(0, int(start_tick))
        end = None if end_tick is None else max(0, int(end_tick))
        if end is not None and end <= start:
            raise ValueError("循环结束 Tick 必须大于开始 Tick")
        self.loop_start_tick = start
        self.loop_end_tick = end

    def send_live_note(self, pitch: int, velocity: int, channel: int, note_on: bool,
                       program: int | None = None):
        """将外部键盘音符实时转发到当前播放后端，可先切到录音目标轨道音色。"""
        pitch = self._safe_midi_int(pitch, 0, 127, 60)
        velocity = self._safe_midi_int(velocity, 0, 127, 0)
        channel = self._safe_midi_int(channel, 0, 15, 0)
        if note_on and velocity > 0:
            if program is not None:
                self._send_message(self._playback_message(
                    "program_change", channel=channel,
                    program=self._safe_midi_int(program, 0, 127)))
            message = self._playback_message("note_on", channel=channel, note=pitch, velocity=velocity)
        else:
            message = self._playback_message("note_off", channel=channel, note=pitch, velocity=0)
        self._send_message(message)

    @staticmethod
    def _safe_midi_int(value, minimum: int, maximum: int, default: int = 0) -> int:
        """将工程数据规整为内置 int，并限制在 MIDI 字段合法范围内。"""
        try:
            result = int(value)
        except (TypeError, ValueError, OverflowError):
            result = int(default)
        return max(int(minimum), min(int(maximum), result))

    @staticmethod
    def _playback_message(message_type: str, **kwargs):
        """构造内部播放消息。

        播放队列的数据已在调用前逐字段规整；跳过 mido 对默认 time=0 的
        numbers.Real ABC 检查，避免长时间高频编辑/定位后在该检查处触发
        与 MIDI 字段本身无关的递归深度异常。
        """
        return mido.Message(message_type, skip_checks=True, **kwargs)

    def _build_events(self):
        """构建绝对 Tick 事件队列；保留每条事件的源 MIDI Channel。"""
        events = []
        has_solo = any(track.solo for track in self.project.tracks)
        sequence = 0
        for track in self.project.tracks:
            if track.mute or (has_solo and not track.solo):
                continue
            default_channel = self._safe_midi_int(track.channel, 0, 15)
            initial_program_exists = any(
                not raw.is_meta and raw.tick == 0
                and raw.message.get("type") == "program_change"
                and int(raw.message.get("channel", default_channel)) == default_channel
                for raw in getattr(track, "raw_events", ()))
            if not initial_program_exists:
                events.append((0, 0, sequence, self._playback_message(
                    "program_change", channel=default_channel,
                    program=self._safe_midi_int(track.program, 0, 127))))
                sequence += 1

            for control, kind, baseline in (
                (7, "cc7", self._safe_midi_int(track.volume, 0, 127, 100)),
                (10, "cc10", self._safe_midi_int(track.pan, 0, 127, 64)),
            ):
                exists = any(
                    event.tick == 0 and event.kind == kind
                    and (event.channel is None or int(event.channel) == default_channel)
                    for event in getattr(track, "controller_events", ()))
                if not exists:
                    events.append((0, 1, sequence, self._playback_message(
                        "control_change", channel=default_channel, control=control, value=baseline)))
                    sequence += 1

            for raw in getattr(track, "raw_events", ()):
                try:
                    if raw.is_meta:
                        continue
                    message = self.project.raw_event_message(raw)
                    events.append((max(0, int(raw.tick)), 2,
                                   int(raw.order) * 100000 + int(raw.event_id), message))
                except (AttributeError, TypeError, ValueError, KeyError):
                    continue

            for controller_event in getattr(track, "controller_events", ()):
                tick = max(0, self._safe_midi_int(controller_event.tick, 0, 0x7FFFFFFF))
                event_channel = default_channel if controller_event.channel is None else self._safe_midi_int(controller_event.channel, 0, 15)
                message = self._controller_message(controller_event.kind, controller_event.value, event_channel)
                if message is not None:
                    source_order = getattr(controller_event, "source_order", None)
                    if source_order is not None:
                        event_priority = 2
                        event_order = int(source_order) * 100000 + int(controller_event.event_id)
                    else:
                        event_priority = 3
                        event_order = sequence
                    events.append((tick, event_priority, event_order, message))
                    sequence += 1

            for note in track.notes:
                ch = default_channel if getattr(note, "channel", None) is None else self._safe_midi_int(note.channel, 0, 15)
                start_tick = max(0, self._safe_midi_int(note.start, 0, 0x7FFFFFFF))
                end_tick = max(start_tick + 1, self._safe_midi_int(note.end, 0, 0x7FFFFFFF, start_tick + 1))
                pitch = self._safe_midi_int(note.pitch, 0, 127, 60)
                velocity = self._safe_midi_int(note.velocity, 1, 127, 100)
                source_off_order = getattr(note, "source_off_order", None)
                if source_off_order is not None:
                    off_priority = 2
                    off_order = int(source_off_order) * 100000 + int(note.note_id)
                else:
                    off_priority = 4
                    off_order = sequence
                events.append((end_tick, off_priority, off_order, self._playback_message(
                    "note_off", channel=ch, note=pitch, velocity=0)))
                sequence += 1
                source_on_order = getattr(note, "source_on_order", None)
                if source_on_order is not None:
                    on_priority = 2
                    on_order = int(source_on_order) * 100000 + int(note.note_id)
                else:
                    on_priority = 5
                    on_order = sequence
                events.append((start_tick, on_priority, on_order, self._playback_message(
                    "note_on", channel=ch, note=pitch, velocity=velocity)))
                sequence += 1
        events.sort(key=lambda event: (event[0], event[1], event[2]))
        self._events = [(tick, priority, message) for tick, priority, _order, message in events]
        self._event_index = 0

    def _controller_message(self, kind: str, value: int, channel: int):
        """把工程控制器事件转换为合法 MIDI 消息。"""
        kind = str(kind)
        channel = self._safe_midi_int(channel, 0, 15)
        value = self._safe_midi_int(value, 0, 16383)
        if kind == "pitch_bend":
            return self._playback_message("pitchwheel", channel=channel,
                                          pitch=max(-8192, min(8191, value - 8192)))
        control = {"cc1": 1, "cc7": 7, "cc10": 10, "cc11": 11, "sustain": 64}.get(kind)
        if control is None:
            return None
        return self._playback_message("control_change", channel=channel, control=control,
                                      value=self._safe_midi_int(value, 0, 127))

    def play(self):
        """从当前播放头继续播放；恢复时会重发音色、控制器和当前持续音符。"""
        self.cancel_count_in()
        if self.playing:
            return
        if self.current_tick >= self.project.length_ticks():
            self.current_tick = 0
        self._start_from_tick(self.current_tick)

    def pause(self):
        self.cancel_count_in()
        if not self.playing:
            return
        self._update_position()
        self.timer.stop()
        self.playing = False
        self._all_notes_off()
        self.positionChanged.emit(self.current_tick)

    def stop(self, reset_position: bool = True):
        self.cancel_count_in()
        self.timer.stop()
        self.playing = False
        self.recording_mode = False
        self._all_notes_off()
        if reset_position:
            self.current_tick = 0
        self.positionChanged.emit(self.current_tick)

    def seek(self, tick: int):
        """定位到指定 tick；播放中拖动播放头时保持走带状态。"""
        target = max(0, min(int(tick), self.project.length_ticks()))
        was_playing = self.playing
        self.current_tick = target
        if was_playing:
            # 单纯定位不改变工程事件队列；复用已构建的队列，避免拖动播放头时
            # 每个鼠标移动都重新创建整首 MIDI 的所有 mido.Message。
            self._start_from_tick(target, rebuild_events=False)
        else:
            self.positionChanged.emit(target)

    def refresh_live_mix(self):
        """轨道静音/独奏/音色等属性变化时即时重建播放混音，不必暂停再播放。"""
        if self.playing:
            self._update_position()
            self._start_from_tick(self.current_tick)

    def _start_from_tick(self, tick: int, rebuild_events: bool = True):
        """从 tick 建立播放状态，并恢复此刻应当持续发声的音符。"""
        self._all_notes_off()
        if rebuild_events:
            self._build_events()
        self.current_tick = max(0, int(tick))
        has_solo = any(track.solo for track in self.project.tracks)

        # 按 MIDI Channel 重建 seek 位置的最后状态。把默认轨道属性、已编辑控制器
        # 和保留的原始 Program / Bank / CC / Aftertouch 统一排序，避免先后顺序错乱。
        for track in self.project.tracks:
            if track.mute or (has_solo and not track.solo):
                continue
            default_channel = self._safe_midi_int(track.channel, 0, 15)
            state_events = {}

            def remember_state(key, event_tick, source_order, event_id, message):
                order_key = (int(event_tick), int(source_order), int(event_id))
                previous = state_events.get(key)
                if previous is None or order_key > previous[0]:
                    state_events[key] = (order_key, message)

            remember_state(
                (default_channel, "program"), -1, -1, 0,
                self._playback_message("program_change", channel=default_channel,
                                       program=self._safe_midi_int(track.program, 0, 127)))
            remember_state(
                (default_channel, "cc", 7), -1, -1, 1,
                self._playback_message("control_change", channel=default_channel, control=7,
                                       value=self._safe_midi_int(track.volume, 0, 127, 100)))
            remember_state(
                (default_channel, "cc", 10), -1, -1, 2,
                self._playback_message("control_change", channel=default_channel, control=10,
                                       value=self._safe_midi_int(track.pan, 0, 127, 64)))

            for controller_event in getattr(track, "controller_events", ()):
                try:
                    event_tick = max(0, int(controller_event.tick))
                    if event_tick > self.current_tick:
                        continue
                    event_channel = (default_channel if controller_event.channel is None
                                     else self._safe_midi_int(controller_event.channel, 0, 15))
                    kind = str(controller_event.kind)
                    message = self._controller_message(kind, controller_event.value, event_channel)
                    if message is None:
                        continue
                    if kind == "pitch_bend":
                        key = (event_channel, "pitchwheel")
                    else:
                        control = {"cc1": 1, "cc7": 7, "cc10": 10,
                                   "cc11": 11, "sustain": 64}.get(kind)
                        if control is None:
                            continue
                        key = (event_channel, "cc", control)
                    source_order = getattr(controller_event, "source_order", None)
                    if source_order is None:
                        source_order = 1_000_000_000 + int(controller_event.event_id)
                    remember_state(key, event_tick, source_order,
                                   int(controller_event.event_id), message)
                except (AttributeError, TypeError, ValueError, OverflowError):
                    continue

            for raw in getattr(track, "raw_events", ()):
                try:
                    if raw.is_meta or int(raw.tick) > self.current_tick:
                        continue
                    message = self.project.raw_event_message(raw)
                    channel_value = getattr(message, "channel", None)
                    if channel_value is None:
                        continue
                    if message.type == "program_change":
                        key = (int(channel_value), "program")
                    elif message.type == "control_change":
                        key = (int(channel_value), "cc", int(message.control))
                    elif message.type == "pitchwheel":
                        key = (int(channel_value), "pitchwheel")
                    elif message.type == "aftertouch":
                        key = (int(channel_value), "aftertouch")
                    elif message.type == "polytouch":
                        key = (int(channel_value), "polytouch", int(message.note))
                    else:
                        continue
                    remember_state(key, int(raw.tick), int(raw.order),
                                   int(raw.event_id), message)
                except (AttributeError, TypeError, ValueError, KeyError):
                    continue

            for _order_key, message in sorted(
                    state_events.values(), key=lambda item: item[0]):
                self._send_message(message)

            # 定位到一个持续音符内部时，立即补发 note_on。
            for note in track.notes:
                if note.start <= self.current_tick < note.end:
                    note_channel = default_channel if getattr(note, "channel", None) is None else self._safe_midi_int(note.channel, 0, 15)
                    self._send_message(self._playback_message(
                        "note_on", channel=note_channel,
                        note=self._safe_midi_int(note.pitch, 0, 127, 60),
                        velocity=self._safe_midi_int(note.velocity, 1, 127, 100)))

        # 已经处理了当前 tick 及之前的事件；只保留未来事件，避免重复 note_on。
        self._event_index = 0
        while (self._event_index < len(self._events)
               and self._events[self._event_index][0] <= self.current_tick):
            self._event_index += 1

        self._start_tick = self.current_tick
        self._start_seconds = self.project.tick_to_seconds(self.current_tick)
        self._start_time = time.perf_counter()
        self._last_beat = None
        self.playing = True
        self._metronome_for_tick(self.current_tick)
        self.timer.start()
        self.positionChanged.emit(self.current_tick)

    def _send_message(self, message):
        """按当前后端分发事件；MIDI 输出路径保持 V0.4 行为不变。"""
        if self.backend_mode == "fluidsynth":
            try:
                self.fluid_engine.send(message)
                return
            except Exception as exc:
                self._set_output_status(f"FluidSynth 输出错误：{exc}；已切回原有 MIDI 后端")
                try:
                    self.fluid_engine.all_notes_off()
                except Exception:
                    pass
                self.backend_mode = "midi"
                self.backendChanged.emit("midi")
        if self.output is not None:
            try:
                self.output.send(message)
                return
            except Exception as exc:
                self._set_output_status(f"MIDI 输出错误：{exc}；改用简易音频预览")
                self.output = None
        self._preview_message(message)

    def _update_position(self):
        self.current_tick = self.tick_at_time(time.perf_counter())

    def _on_timer(self):
        if self.counting_in:
            self._update_count_in()
            return
        self._update_position()
        project_end = self.project.length_ticks()
        loop_start = max(0, int(self.loop_start_tick))
        loop_end = (project_end if self.loop_end_tick is None
                    else max(loop_start + 1, int(self.loop_end_tick)))
        if self.current_tick >= loop_end:
            self.current_tick = loop_end
            if self.loop_enabled:
                # 从循环起点完整重建通道状态、持续音符与后续事件队列位置。
                self._start_from_tick(loop_start, rebuild_events=False)
                self.looped.emit(loop_start)
                return
            if self.recording_mode:
                self.timer.stop()
                self.playing = False
                self._all_notes_off()
                self.positionChanged.emit(loop_end)
                self.recordingRangeFinished.emit(loop_end)
                return
            if loop_end >= project_end:
                self.stop()
                self.playbackFinished.emit()
                return
        self._send_events_until(self.current_tick)
        self._metronome_for_tick(self.current_tick)
        self.positionChanged.emit(self.current_tick)

    def _send_events_until(self, tick: int):
        while self._event_index < len(self._events) and self._events[self._event_index][0] <= tick:
            _event_tick, _priority, message = self._events[self._event_index]
            self._send_message(message)
            self._event_index += 1

    def _metronome_for_tick(self, tick: int):
        """按当前 Tick 所处的拍号计算节拍；变拍号后拍长与强拍位置同步更新。"""
        bar_number, beat_position = self.project.bar_beat_position(tick)
        beat_number = max(1, int(math.floor(float(beat_position) + 1e-8)))
        beat_key = (int(bar_number), beat_number)
        if self.metronome_enabled and beat_key != self._last_beat:
            if self._click_high:
                sound = self._click_high if beat_number == 1 else self._click_low
                sound.play()
        self._last_beat = beat_key

    def _all_notes_off(self):
        if self.backend_mode == "fluidsynth" and self.fluid_engine is not None:
            try:
                self.fluid_engine.all_notes_off()
                for channel in range(16):
                    self.fluid_engine.send(self._playback_message(
                        "control_change", channel=channel, control=64, value=0))
            except Exception:
                pass
        elif self.output is not None:
            for channel in range(16):
                try:
                    self.output.send(mido.Message("control_change", channel=channel, control=64, value=0))
                    self.output.send(mido.Message("control_change", channel=channel, control=123, value=0))
                except Exception:
                    break
        for channels in self._preview_active.values():
            for channel in channels:
                try:
                    channel.stop()
                except Exception:
                    pass
        self._preview_active.clear()

    def close(self):
        self.stop()
        if self.input is not None:
            try:
                self.input.close()
            except Exception:
                pass
            self.input = None
        if self.fluid_engine is not None:
            try:
                self.fluid_engine.close()
            except Exception:
                pass
            self.fluid_engine = None
        if self.output is not None:
            try:
                self.output.close()
            except Exception:
                pass
            self.output = None
