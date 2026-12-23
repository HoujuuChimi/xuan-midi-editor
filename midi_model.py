"""MIDI 数据模型：封装 mido 的读取、写入和工程数据。"""
from __future__ import annotations

from dataclasses import dataclass, field
from collections import defaultdict, deque
from pathlib import Path
from typing import Optional
import copy

import mido


GM_PROGRAMS = [
    "Acoustic Grand Piano", "Bright Acoustic Piano", "Electric Grand Piano", "Honky-tonk Piano",
    "Electric Piano 1", "Electric Piano 2", "Harpsichord", "Clavinet",
    "Celesta", "Glockenspiel", "Music Box", "Vibraphone", "Marimba", "Xylophone", "Tubular Bells", "Dulcimer",
    "Drawbar Organ", "Percussive Organ", "Rock Organ", "Church Organ", "Reed Organ", "Accordion", "Harmonica", "Tango Accordion",
    "Acoustic Guitar (nylon)", "Acoustic Guitar (steel)", "Electric Guitar (jazz)", "Electric Guitar (clean)",
    "Electric Guitar (muted)", "Overdriven Guitar", "Distortion Guitar", "Guitar harmonics",
    "Acoustic Bass", "Electric Bass (finger)", "Electric Bass (pick)", "Fretless Bass", "Slap Bass 1", "Slap Bass 2", "Synth Bass 1", "Synth Bass 2",
    "Violin", "Viola", "Cello", "Contrabass", "Tremolo Strings", "Pizzicato Strings", "Orchestral Harp", "Timpani",
    "String Ensemble 1", "String Ensemble 2", "SynthStrings 1", "SynthStrings 2", "Choir Aahs", "Voice Oohs", "Synth Voice", "Orchestra Hit",
    "Trumpet", "Trombone", "Tuba", "Muted Trumpet", "French Horn", "Brass Section", "SynthBrass 1", "SynthBrass 2",
    "Soprano Sax", "Alto Sax", "Tenor Sax", "Baritone Sax", "Oboe", "English Horn", "Bassoon", "Clarinet",
    "Piccolo", "Flute", "Recorder", "Pan Flute", "Blown Bottle", "Shakuhachi", "Whistle", "Ocarina",
    "Lead 1 (square)", "Lead 2 (sawtooth)", "Lead 3 (calliope)", "Lead 4 (chiff)", "Lead 5 (charang)", "Lead 6 (voice)", "Lead 7 (fifths)", "Lead 8 (bass + lead)",
    "Pad 1 (new age)", "Pad 2 (warm)", "Pad 3 (polysynth)", "Pad 4 (choir)", "Pad 5 (bowed)", "Pad 6 (metallic)", "Pad 7 (halo)", "Pad 8 (sweep)",
    "FX 1 (rain)", "FX 2 (soundtrack)", "FX 3 (crystal)", "FX 4 (atmosphere)", "FX 5 (brightness)", "FX 6 (goblins)", "FX 7 (echoes)", "FX 8 (sci-fi)",
    "Sitar", "Banjo", "Shamisen", "Koto", "Kalimba", "Bag pipe", "Fiddle", "Shanai",
    "Tinkle Bell", "Agogo", "Steel Drums", "Woodblock", "Taiko Drum", "Melodic Tom", "Synth Drum", "Reverse Cymbal",
    "Guitar Fret Noise", "Breath Noise", "Seashore", "Bird Tweet", "Telephone Ring", "Helicopter", "Applause", "Gunshot",
]

GM_PROGRAMS_ZH = [
    "大钢琴", "明亮钢琴", "电钢琴（古典）", "酒吧钢琴", "电钢琴1", "电钢琴2", "大键琴", "击弦古钢琴",
    "钢片琴", "钟琴", "八音盒", "颤音琴", "木琴", "木制琴", "管钟", "扬琴",
    "拉杆风琴", "打击风琴", "摇滚风琴", "教堂管风琴", "簧风琴", "手风琴", "口琴", "探戈手风琴",
    "尼龙弦吉他", "钢弦吉他", "爵士电吉他", "清音电吉他", "闷音电吉他", "过载电吉他", "失真电吉他", "吉他泛音",
    "原声贝斯", "指弹电贝斯", "拨片电贝斯", "无品贝斯", "击弦贝斯1", "击弦贝斯2", "合成贝斯1", "合成贝斯2",
    "小提琴", "中提琴", "大提琴", "低音提琴", "弦乐震音", "拨奏弦乐", "竖琴", "定音鼓",
    "弦乐合奏1", "弦乐合奏2", "合成弦乐1", "合成弦乐2", "啊合唱", "哦合唱", "合成人声", "管弦乐重击",
    "小号", "长号", "大号", "弱音小号", "圆号", "铜管合奏", "合成铜管1", "合成铜管2",
    "高音萨克斯", "中音萨克斯", "次中音萨克斯", "上低音萨克斯", "双簧管", "英国管", "巴松管", "单簧管",
    "短笛", "长笛", "竖笛", "排箫", "吹瓶声", "尺八", "口哨", "陶笛",
    "方波主音", "锯齿波主音", "风琴主音", "合唱主音", "电吉他主音", "人声主音", "五度主音", "贝斯与主音",
    "新世纪铺底", "温暖铺底", "多重合成铺底", "合唱铺底", "弓弦铺底", "金属铺底", "光环铺底", "扫频铺底",
    "雨声效果", "电影配乐效果", "水晶效果", "氛围效果", "明亮效果", "哥布林效果", "回声效果", "科幻效果",
    "西塔尔琴", "班卓琴", "三味线", "古筝", "拇指琴", "风笛", "民间小提琴", "唢呐",
    "叮当铃", "阿哥哥铃", "钢鼓", "木鱼", "太鼓", "旋律通鼓", "合成鼓", "反向钹",
    "吉他品丝杂音", "呼吸声", "海浪声", "鸟鸣", "电话铃声", "直升机", "掌声", "枪声",
]


@dataclass
class MidiNote:
    """单个音符，时间单位均为 MIDI tick。"""
    note_id: int
    start: int
    duration: int
    pitch: int
    velocity: int = 100

    @property
    def end(self) -> int:
        return self.start + self.duration


@dataclass
class ControllerEvent:
    """轨道级控制器事件；tick 为绝对 MIDI tick，value 使用统一的非负范围。"""
    event_id: int
    tick: int
    kind: str
    value: int


@dataclass
class TrackData:
    """一个 MIDI 轨道及其编辑属性。"""
    name: str = "Track 1"
    program: int = 0
    channel: int = 0  # 内部使用 0-15，界面显示 1-16
    volume: int = 100
    pan: int = 64
    mute: bool = False
    solo: bool = False
    color: str = "#d66b75"  # 编辑器轨道标识色；通过自定义 MIDI 文本元数据保存
    notes: list[MidiNote] = field(default_factory=list)
    controller_events: list[ControllerEvent] = field(default_factory=list)


class MidiProject:
    """MIDI 工程对象，负责读写 .mid/.midi 文件。"""

    def __init__(self) -> None:
        self.ticks_per_beat = 480
        self.tempo_bpm = 120
        # (absolute_tick, microseconds_per_beat); always contains a tick-0 entry.
        self.tempo_changes: list[tuple[int, int]] = [(0, 500000)]
        self.numerator = 4
        self.denominator = 4
        self.tracks: list[TrackData] = []
        self.next_note_id = 1
        self.next_controller_event_id = 1
        self.file_path: Optional[str] = None
        self.add_track("Track 1")

    @staticmethod
    def melodic_channel_sequence() -> list[int]:
        """可用于旋律轨道的通道顺序；跳过 MIDI 通道 10（内部编号 9）。"""
        return [c for c in range(16) if c != 9]

    def next_track_channel(self) -> int:
        """按 1→9、11→16 的顺序递增；用完后循环复用，允许多个轨道共享通道。"""
        sequence = self.melodic_channel_sequence()
        melodic_count = sum(1 for track in self.tracks if int(track.channel) != 9)
        return sequence[melodic_count % len(sequence)]

    def add_track(self, name: Optional[str] = None) -> int:
        """创建轨道，按既定通道顺序递增；超过 15 个旋律通道后允许共享。"""
        channel = self.next_track_channel()
        palette = ["#d66b75", "#d49a55", "#b6a34d", "#72a66b", "#4fa99b",
                   "#4f9dbb", "#668bd0", "#8b79c7", "#b176bd", "#bd7892",
                   "#9a8a72", "#7e9b9a", "#a58bca", "#c18465", "#7193b5"]
        color = palette[len(self.tracks) % len(palette)]
        self.tracks.append(TrackData(name=name or f"Track {len(self.tracks) + 1}", channel=channel, color=color))
        return len(self.tracks) - 1

    def create_note(self, start: int, duration: int, pitch: int, velocity: int = 100) -> MidiNote:
        note = MidiNote(self.next_note_id, max(0, int(start)), max(1, int(duration)),
                        max(0, min(127, int(pitch))), max(1, min(127, int(velocity))))
        self.next_note_id += 1
        return note

    def create_controller_event(self, tick: int, kind: str, value: int) -> ControllerEvent:
        limits = {
            "cc1": (0, 127), "cc7": (0, 127), "cc10": (0, 127),
            "cc11": (0, 127), "sustain": (0, 127), "pitch_bend": (0, 16383),
        }
        if kind not in limits:
            raise ValueError(f"不支持的控制器类型：{kind}")
        low, high = limits[kind]
        event = ControllerEvent(self.next_controller_event_id, max(0, int(tick)),
                                kind, max(low, min(high, int(value))))
        self.next_controller_event_id += 1
        return event

    def find_note(self, track_index: int, note_id: int) -> Optional[MidiNote]:
        if not 0 <= track_index < len(self.tracks):
            return None
        return next((n for n in self.tracks[track_index].notes if n.note_id == note_id), None)

    def length_ticks(self) -> int:
        """返回工程总长度。这里不调用 MidiNote.end 属性，避免异常/损坏对象
        在播放头高频 seek 时通过属性访问触发递归或异常。
        """
        end_tick = 0
        tracks = self.tracks if isinstance(self.tracks, (list, tuple)) else ()
        for track in tracks:
            notes = getattr(track, "notes", ())
            if not isinstance(notes, (list, tuple)):
                continue
            for note in notes:
                # 仅接受普通整数时间值；跳过损坏的临时对象，避免 seek 崩溃。
                try:
                    start = note.start
                    duration = note.duration
                    if type(start) not in (int,):
                        start = int(start)
                    if type(duration) not in (int,):
                        duration = int(duration)
                    if start < 0:
                        start = 0
                    if duration < 1:
                        duration = 1
                    candidate = start + duration
                    if candidate > end_tick:
                        end_tick = candidate
                except (AttributeError, TypeError, ValueError, OverflowError, RecursionError):
                    continue
            for event in getattr(track, "controller_events", ()):
                try:
                    event_tick = max(0, int(event.tick))
                    if event_tick > end_tick:
                        end_tick = event_tick
                except (AttributeError, TypeError, ValueError, OverflowError, RecursionError):
                    continue

        try:
            tpb = max(1, int(self.ticks_per_beat))
            numerator = max(1, int(self.numerator))
            denominator = max(1, int(self.denominator))
            bar = max(1, int(tpb * numerator * (4 / denominator)))
        except (TypeError, ValueError, OverflowError, ZeroDivisionError):
            bar = 1920
        return max(bar, end_tick + bar)

    def set_tempo_at_tick(self, tick: int, bpm: float) -> None:
        """设置指定 Tick 的速度；同一 Tick 只保留一个速度标记。"""
        tick = max(0, int(tick))
        tempo = max(1, int(round(60_000_000 / max(1.0, float(bpm)))))
        changes = {int(t): int(us) for t, us in self.tempo_changes}
        changes[tick] = tempo
        self.tempo_changes = sorted(changes.items())
        if tick == 0:
            self.tempo_bpm = max(1, round(60_000_000 / tempo))

    def tempo_at_tick(self, tick: int) -> int:
        tempo = 500000
        for change_tick, change_tempo in self.tempo_changes:
            if change_tick > tick:
                break
            tempo = change_tempo
        return tempo

    def tick_to_seconds(self, tick: int | float) -> float:
        """按完整 Tempo Map 将绝对 Tick 转换为秒。"""
        target = max(0.0, float(tick))
        previous_tick = 0
        tempo = 500000
        seconds = 0.0
        for change_tick, change_tempo in sorted(self.tempo_changes):
            if change_tick <= 0:
                tempo = change_tempo
                continue
            if change_tick >= target:
                break
            seconds += (change_tick - previous_tick) * tempo / 1_000_000 / self.ticks_per_beat
            previous_tick = change_tick
            tempo = change_tempo
        seconds += (target - previous_tick) * tempo / 1_000_000 / self.ticks_per_beat
        return seconds

    def seconds_to_tick(self, seconds: float) -> int:
        """按完整 Tempo Map 将秒转换为绝对 Tick。"""
        remaining = max(0.0, float(seconds))
        previous_tick = 0
        tempo = 500000
        for change_tick, change_tempo in sorted(self.tempo_changes):
            if change_tick <= 0:
                tempo = change_tempo
                continue
            segment_seconds = (change_tick - previous_tick) * tempo / 1_000_000 / self.ticks_per_beat
            if remaining < segment_seconds:
                return max(0, int(round(previous_tick + remaining * 1_000_000 * self.ticks_per_beat / tempo)))
            remaining -= segment_seconds
            previous_tick = change_tick
            tempo = change_tempo
        return max(0, int(round(previous_tick + remaining * 1_000_000 * self.ticks_per_beat / tempo)))

    def load(self, filename: str) -> None:
        """读取 MIDI 文件，并将每个 MIDI track 转换为可编辑轨道。"""
        mid = mido.MidiFile(filename)
        self.ticks_per_beat = mid.ticks_per_beat or 480
        self.tempo_bpm = 120
        self.tempo_changes = [(0, 500000)]
        self.numerator, self.denominator = 4, 4
        # MIDI 各轨道的 delta time 都是轨道局部时间；先分别累计为绝对 Tick，
        # 再合并速度标记，不能只扫描某一轨或直接比较 delta time。
        tempo_events = []
        for track_index, source_track in enumerate(mid.tracks):
            absolute_tick = 0
            for event_index, msg in enumerate(source_track):
                absolute_tick += msg.time
                if msg.is_meta and msg.type == "set_tempo":
                    tempo_events.append((absolute_tick, track_index, event_index, int(msg.tempo)))
                elif msg.is_meta and msg.type == "time_signature":
                    self.numerator, self.denominator = msg.numerator, msg.denominator
        # 同一 Tick 若有多个速度标记，按 MIDI 轨道顺序及事件顺序取最后一个。
        merged_tempos = {}
        for tick, _track_index, _event_index, tempo in sorted(tempo_events):
            merged_tempos[tick] = max(1, tempo)
        if 0 not in merged_tempos:
            merged_tempos[0] = 500000
        self.tempo_changes = sorted(merged_tempos.items())
        self.tempo_bpm = max(1, round(60_000_000 / self.tempo_changes[0][1]))

        parsed_tracks: list[TrackData] = []
        max_id = 0
        max_controller_id = 0
        for idx, source_track in enumerate(mid.tracks):
            name = f"Track {idx + 1}"
            program, channel, volume, pan = 0, min(idx, 15), 100, 64
            color = ""
            absolute_tick = 0
            active: dict[tuple[int, int], deque[tuple[int, int]]] = defaultdict(deque)
            notes: list[MidiNote] = []
            controller_events: list[ControllerEvent] = []
            for msg in source_track:
                absolute_tick += msg.time
                if msg.is_meta:
                    if msg.type == "track_name":
                        name = msg.name or name
                    elif msg.type == "text" and msg.text.startswith("PYQT_MIDI_TRACK_COLOR="):
                        candidate = msg.text.split("=", 1)[1].strip()
                        if len(candidate) == 7 and candidate.startswith("#"):
                            color = candidate
                    continue
                if hasattr(msg, "channel"):
                    channel = msg.channel
                if msg.type == "program_change":
                    program = msg.program
                elif msg.type == "control_change":
                    if msg.control == 7:
                        volume = msg.value
                    elif msg.control == 10:
                        pan = msg.value
                    controller_kind = {1: "cc1", 7: "cc7", 10: "cc10", 11: "cc11", 64: "sustain"}.get(msg.control)
                    if controller_kind is not None:
                        max_controller_id += 1
                        value = (127 if msg.value >= 64 else 0) if controller_kind == "sustain" else msg.value
                        controller_events.append(ControllerEvent(max_controller_id, absolute_tick,
                                                                  controller_kind, int(value)))
                elif msg.type == "pitchwheel":
                    max_controller_id += 1
                    controller_events.append(ControllerEvent(max_controller_id, absolute_tick,
                                                              "pitch_bend", int(msg.pitch) + 8192))
                elif msg.type == "note_on" and msg.velocity > 0:
                    active[(msg.channel, msg.note)].append((absolute_tick, msg.velocity))
                elif msg.type in ("note_off", "note_on"):
                    key = (msg.channel, msg.note)
                    if active[key]:
                        start_tick, velocity = active[key].popleft()
                        duration = max(1, absolute_tick - start_tick)
                        max_id += 1
                        notes.append(MidiNote(max_id, start_tick, duration, msg.note, velocity))
            palette = ["#d66b75", "#d49a55", "#b6a34d", "#72a66b", "#4fa99b",
                       "#4f9dbb", "#668bd0", "#8b79c7", "#b176bd", "#bd7892",
                       "#9a8a72", "#7e9b9a", "#a58bca", "#c18465", "#7193b5"]
            parsed_tracks.append(TrackData(name=name, program=program, channel=channel,
                                           volume=volume, pan=pan, color=color or palette[idx % len(palette)],
                                           notes=sorted(notes, key=lambda n: n.start),
                                           controller_events=sorted(controller_events, key=lambda e: (e.tick, e.event_id))))

        self.tracks = parsed_tracks or [TrackData()]
        self.next_note_id = max_id + 1
        self.next_controller_event_id = max_controller_id + 1
        self.file_path = str(Path(filename))

    def save(self, filename: str) -> None:
        """写出标准 MIDI type 1 文件；音符事件按绝对 tick 排序后转为 delta time。"""
        mid = mido.MidiFile(type=1, ticks_per_beat=self.ticks_per_beat)
        tracks = self.tracks or [TrackData()]
        tempo_changes = sorted({int(t): int(us) for t, us in self.tempo_changes}.items())
        if not tempo_changes or tempo_changes[0][0] != 0:
            tempo_changes.insert(0, (0, mido.bpm2tempo(max(1, self.tempo_bpm))))
        for index, data in enumerate(tracks):
            out = mido.MidiTrack()
            mid.tracks.append(out)
            events: list[tuple[int, int, mido.Message | mido.MetaMessage]] = []
            if index == 0:
                for tempo_tick, tempo_us in tempo_changes:
                    events.append((tempo_tick, 0, mido.MetaMessage("set_tempo", tempo=tempo_us)))
                events.append((0, 0, mido.MetaMessage("time_signature", numerator=self.numerator,
                                                       denominator=self.denominator)))
            events.append((0, 1, mido.MetaMessage("track_name", name=data.name)))
            track_color = str(getattr(data, "color", "#d66b75"))
            if len(track_color) == 7 and track_color.startswith("#"):
                events.append((0, 1, mido.MetaMessage("text", text=f"PYQT_MIDI_TRACK_COLOR={track_color}")))
            ch = max(0, min(15, data.channel))
            events.append((0, 2, mido.Message("program_change", channel=ch, program=max(0, min(127, data.program)))))
            events.append((0, 3, mido.Message("control_change", channel=ch, control=7, value=max(0, min(127, data.volume)))))
            events.append((0, 4, mido.Message("control_change", channel=ch, control=10, value=max(0, min(127, data.pan)))))
            for controller_event in getattr(data, "controller_events", ()):
                tick = max(0, int(controller_event.tick))
                kind = str(controller_event.kind)
                value = int(controller_event.value)
                if kind == "pitch_bend":
                    value = max(0, min(16383, value)) - 8192
                    message = mido.Message("pitchwheel", channel=ch, pitch=value)
                else:
                    control = {"cc1": 1, "cc7": 7, "cc10": 10, "cc11": 11, "sustain": 64}.get(kind)
                    if control is None:
                        continue
                    value = max(0, min(127, value))
                    message = mido.Message("control_change", channel=ch, control=control, value=value)
                events.append((tick, 5, message))
            for note in data.notes:
                pitch = max(0, min(127, note.pitch))
                velocity = max(1, min(127, note.velocity))
                events.append((max(0, note.start), 7, mido.Message("note_on", channel=ch, note=pitch, velocity=velocity)))
                events.append((max(1, note.end), 6, mido.Message("note_off", channel=ch, note=pitch, velocity=0)))
            events.sort(key=lambda item: (item[0], item[1]))
            previous_tick = 0
            for tick, _priority, msg in events:
                delta = max(0, tick - previous_tick)
                out.append(msg.copy(time=delta))
                previous_tick = tick
        mid.save(filename)
        self.file_path = str(Path(filename))
