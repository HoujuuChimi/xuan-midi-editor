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
    """单个音符；channel=None 表示使用所属编辑轨道的默认 MIDI 通道。"""
    note_id: int
    start: int
    duration: int
    pitch: int
    velocity: int = 100
    channel: int | None = None
    source_on_order: int | None = None
    source_off_order: int | None = None
    release_velocity: int = 0

    @property
    def end(self) -> int:
        return self.start + self.duration


@dataclass
class ControllerEvent:
    """MIDI 控制器事件；channel=None 表示使用所属编辑轨道的默认通道。"""
    event_id: int
    tick: int
    kind: str
    value: int
    channel: int | None = None
    source_order: int | None = None


@dataclass
class RawMidiEvent:
    """保留当前编辑器尚未提供专用编辑界面的 MIDI 消息。"""
    event_id: int
    tick: int
    order: int
    is_meta: bool
    message: dict


@dataclass
class TrackData:
    """一个编辑器轨道。MIDI 事件可通过各自 channel 保留混合通道来源。"""
    name: str = "Track 1"
    program: int = 0
    channel: int = 0  # 内部使用 0-15，界面显示 1-16
    volume: int = 100
    pan: int = 64
    mute: bool = False
    solo: bool = False
    color: str = "#d66b75"
    notes: list[MidiNote] = field(default_factory=list)
    controller_events: list[ControllerEvent] = field(default_factory=list)
    raw_events: list[RawMidiEvent] = field(default_factory=list)


class MidiProject:
    """MIDI 工程对象，负责读写 .mid/.midi 文件。"""

    def __init__(self, default_channel: int = 0) -> None:
        self.ticks_per_beat = 480
        self.tempo_bpm = 120
        self.tempo_changes: list[tuple[int, int]] = [(0, 500000)]
        self.numerator = 4
        self.denominator = 4
        self.time_signature_changes: list[tuple[int, int, int]] = [(0, 4, 4)]
        self.default_channel = max(0, min(15, int(default_channel)))
        self.tracks: list[TrackData] = []
        self.next_note_id = 1
        self.next_controller_event_id = 1
        self.next_raw_event_id = 1
        self.file_path: Optional[str] = None
        self.add_track("Track 1")

    @staticmethod
    def melodic_channel_sequence() -> list[int]:
        """默认自动分配顺序跳过 MIDI 通道 10（内部编号 9）。"""
        return [c for c in range(16) if c != 9]

    def _channel_sequence(self) -> list[int]:
        sequence = self.melodic_channel_sequence()
        if self.default_channel == 9:
            return [9] + sequence
        if self.default_channel in sequence:
            index = sequence.index(self.default_channel)
            return sequence[index:] + sequence[:index]
        return sequence

    def next_track_channel(self) -> int:
        """从用户设置的默认通道开始分配；用尽后按顺序复用。"""
        sequence = self._channel_sequence()
        return sequence[len(self.tracks) % len(sequence)]

    def add_track(self, name: Optional[str] = None) -> int:
        channel = self.next_track_channel()
        palette = ["#d66b75", "#d49a55", "#b6a34d", "#72a66b", "#4fa99b",
                   "#4f9dbb", "#668bd0", "#8b79c7", "#b176bd", "#bd7892",
                   "#9a8a72", "#7e9b9a", "#a58bca", "#c18465", "#7193b5"]
        color = palette[len(self.tracks) % len(palette)]
        self.tracks.append(TrackData(name=name or f"Track {len(self.tracks) + 1}",
                                     channel=channel, color=color))
        return len(self.tracks) - 1

    def create_note(self, start: int, duration: int, pitch: int, velocity: int = 100,
                    channel: int | None = None, source_on_order: int | None = None,
                    source_off_order: int | None = None, release_velocity: int = 0) -> MidiNote:
        note = MidiNote(self.next_note_id, max(0, int(start)), max(1, int(duration)),
                        max(0, min(127, int(pitch))), max(1, min(127, int(velocity))),
                        None if channel is None else max(0, min(15, int(channel))),
                        None if source_on_order is None else int(source_on_order),
                        None if source_off_order is None else int(source_off_order),
                        max(0, min(127, int(release_velocity))))
        self.next_note_id += 1
        return note

    def create_controller_event(self, tick: int, kind: str, value: int,
                                channel: int | None = None,
                                source_order: int | None = None) -> ControllerEvent:
        limits = {
            "cc1": (0, 127), "cc7": (0, 127), "cc10": (0, 127),
            "cc11": (0, 127), "sustain": (0, 127), "pitch_bend": (0, 16383),
        }
        if kind not in limits:
            raise ValueError(f"不支持的控制器类型：{kind}")
        low, high = limits[kind]
        event = ControllerEvent(
            self.next_controller_event_id, max(0, int(tick)), kind,
            max(low, min(high, int(value))),
            None if channel is None else max(0, min(15, int(channel))),
            None if source_order is None else int(source_order))
        self.next_controller_event_id += 1
        return event

    def create_raw_event(self, track: TrackData, tick: int, message,
                         order: int | None = None, append: bool = True) -> RawMidiEvent:
        """构建实时输入原始事件；append=False 时先暂存，待录音结束再提交。"""
        if not any(candidate is track for candidate in self.tracks):
            raise ValueError("原始 MIDI 事件的目标轨道不属于当前工程")
        source_order = self.next_raw_event_id if order is None else int(order)
        data = message.copy(time=0).dict()
        data.pop("time", None)
        event = RawMidiEvent(
            self.next_raw_event_id, max(0, int(tick)), source_order, False, data
        )
        self.next_raw_event_id += 1
        if append:
            track.raw_events.append(event)
            track.raw_events.sort(key=lambda item: (item.tick, item.order, item.event_id))
        return event

    def find_note(self, track_index: int, note_id: int) -> Optional[MidiNote]:
        if not 0 <= track_index < len(self.tracks):
            return None
        return next((n for n in self.tracks[track_index].notes if n.note_id == note_id), None)

    def _effective_time_signature_changes(self) -> list[tuple[int, int, int]]:
        changes = sorted((max(0, int(t)), max(1, int(n)), max(1, int(d)))
                         for t, n, d in (self.time_signature_changes or []))
        if not changes:
            changes = [(0, max(1, int(self.numerator)), max(1, int(self.denominator)))]
        elif (len(changes) == 1 and changes[0][0] == 0
              and changes[0][1:] == (4, 4)
              and (int(self.numerator), int(self.denominator)) != (4, 4)):
            # 兼容旧版本或外部代码直接修改 numerator / denominator 的用法。
            changes = [(0, max(1, int(self.numerator)), max(1, int(self.denominator)))]
        return changes

    def time_signature_at_tick(self, tick: int) -> tuple[int, int]:
        numerator, denominator = 4, 4
        for change_tick, num, den in self._effective_time_signature_changes():
            if change_tick > int(tick):
                break
            numerator, denominator = num, den
        return numerator, denominator

    def beat_ticks_at_tick(self, tick: int) -> int:
        _numerator, denominator = self.time_signature_at_tick(tick)
        return max(1, int(round(max(1, int(self.ticks_per_beat)) * 4.0 / denominator)))

    def bar_ticks_at_tick(self, tick: int) -> int:
        numerator, denominator = self.time_signature_at_tick(tick)
        beat_ticks = max(1, int(round(max(1, int(self.ticks_per_beat)) * 4.0 / denominator)))
        return max(1, beat_ticks * numerator)

    def bar_beat_position(self, tick: int) -> tuple[int, float]:
        """返回 1-based 小节和拍位置；拍号变化点视为新小节起点。"""
        target = max(0, int(tick))
        changes = sorted({int(t): (n, d)
                          for t, n, d in self._effective_time_signature_changes()}.items())
        if not changes or changes[0][0] != 0:
            changes.insert(0, (0, (4, 4)))
        bar_number = 1
        for index, (start, signature) in enumerate(changes):
            end = changes[index + 1][0] if index + 1 < len(changes) else None
            numerator, denominator = signature
            beat_ticks = max(1, int(round(self.ticks_per_beat * 4.0 / denominator)))
            bar_ticks = max(1, beat_ticks * numerator)
            if end is None or target < end:
                offset = max(0, target - start)
                completed_bars, within_bar = divmod(offset, bar_ticks)
                beat = within_bar / beat_ticks + 1.0
                return bar_number + completed_bars, beat
            segment_length = max(0, end - start)
            bar_number += max(1, (segment_length + bar_ticks - 1) // bar_ticks)
        return bar_number, 1.0

    def iter_meter_ticks(self, start_tick: int, end_tick: int):
        """迭代可见区间内的拍线/小节线：(tick, is_bar, bar_number, beat_number)。"""
        left, right = max(0, int(start_tick)), max(0, int(end_tick))
        if right < left:
            return
        changes = sorted({int(t): (n, d)
                          for t, n, d in self._effective_time_signature_changes()}.items())
        if not changes or changes[0][0] != 0:
            changes.insert(0, (0, (4, 4)))
        bar_number = 1
        for index, (segment_start, signature) in enumerate(changes):
            segment_end = changes[index + 1][0] if index + 1 < len(changes) else right + 1
            numerator, denominator = signature
            beat_ticks = max(1, int(round(self.ticks_per_beat * 4.0 / denominator)))
            bar_ticks = max(1, beat_ticks * numerator)
            if segment_end <= left:
                length = max(0, segment_end - segment_start)
                bar_number += max(1, (length + bar_ticks - 1) // bar_ticks)
                continue
            if segment_start > right:
                break
            visible_start = max(left, segment_start)
            beat_index = max(0, (visible_start - segment_start) // beat_ticks)
            tick = segment_start + beat_index * beat_ticks
            while tick < segment_end and tick <= right:
                if tick >= left:
                    is_bar = (tick - segment_start) % bar_ticks == 0
                    current_bar = bar_number + (tick - segment_start) // bar_ticks
                    beat_number = ((tick - segment_start) % bar_ticks) // beat_ticks + 1
                    yield tick, is_bar, current_bar, beat_number
                tick += beat_ticks
            if segment_end <= right:
                length = max(0, segment_end - segment_start)
                bar_number += max(1, (length + bar_ticks - 1) // bar_ticks)

    @staticmethod
    def raw_event_message(event: RawMidiEvent):
        data = copy.deepcopy(event.message)
        message_type = data.pop("type")
        data.pop("time", None)
        if event.is_meta:
            return mido.MetaMessage(message_type, **data)
        return mido.Message(message_type, **data)

    def _append_raw_event(self, target: list[RawMidiEvent], tick: int, order: int,
                          message, is_meta: bool):
        data = message.dict()
        data.pop("time", None)
        target.append(RawMidiEvent(self.next_raw_event_id, max(0, int(tick)),
                                   int(order), bool(is_meta), data))
        self.next_raw_event_id += 1

    def length_ticks(self) -> int:
        end_tick = 0
        for track in self.tracks if isinstance(self.tracks, (list, tuple)) else ():
            for note in getattr(track, "notes", ()):
                try:
                    start = max(0, int(note.start))
                    duration = max(1, int(note.duration))
                    end_tick = max(end_tick, start + duration)
                except (AttributeError, TypeError, ValueError, OverflowError, RecursionError):
                    continue
            for event_group in (getattr(track, "controller_events", ()),
                                getattr(track, "raw_events", ())):
                for event in event_group:
                    try:
                        end_tick = max(end_tick, max(0, int(event.tick)))
                    except (AttributeError, TypeError, ValueError, OverflowError, RecursionError):
                        continue
        # Tempo / Time Signature Map 是全局工程事件，即使其位置晚于最后一个音符，
        # 时间轴和播放范围也必须覆盖这些事件。
        for event_group in (getattr(self, "tempo_changes", ()),
                            getattr(self, "time_signature_changes", ())):
            for event in event_group:
                try:
                    event_tick = event[0] if isinstance(event, (tuple, list)) else event.tick
                    end_tick = max(end_tick, max(0, int(event_tick)))
                except (AttributeError, IndexError, TypeError, ValueError, OverflowError):
                    continue
        bar_length = self.bar_ticks_at_tick(end_tick)
        return max(bar_length, end_tick + bar_length)

    def set_tempo_at_tick(self, tick: int, bpm: float) -> None:
        tick = max(0, int(tick))
        tempo = max(1, int(round(60_000_000 / max(1.0, float(bpm)))))
        changes = {int(t): int(us) for t, us in self.tempo_changes}
        changes[tick] = tempo
        self.tempo_changes = sorted(changes.items())
        if tick == 0:
            self.tempo_bpm = max(1, round(60_000_000 / tempo))

    def tempo_at_tick(self, tick: int) -> int:
        tempo = 500000
        for change_tick, change_tempo in sorted(self.tempo_changes):
            if change_tick > tick:
                break
            tempo = change_tempo
        return tempo

    def tick_to_seconds(self, tick: int | float) -> float:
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
        """读取标准 MIDI；保留当前编辑器尚不能专门编辑的原始消息。"""
        mid = mido.MidiFile(filename)
        if int(mid.type) == 2:
            raise ValueError(
                "暂不支持 MIDI Type 2（各轨道是独立序列）。请先转换为 Type 0 或 Type 1 后再导入。"
            )
        if int(mid.ticks_per_beat) <= 0:
            raise ValueError(
                "暂不支持 SMPTE 时间码格式的 MIDI。当前编辑器需要基于 PPQ/Ticks per Beat 的 MIDI 文件。"
            )
        self.ticks_per_beat = max(1, int(mid.ticks_per_beat or 480))
        self.tempo_bpm = 120
        tempo_events = []
        signature_events = []
        for track_index, source_track in enumerate(mid.tracks):
            absolute_tick = 0
            for event_index, msg in enumerate(source_track):
                absolute_tick += int(msg.time)
                if msg.is_meta and msg.type == "set_tempo":
                    tempo_events.append((absolute_tick, track_index, event_index, int(msg.tempo)))
                elif msg.is_meta and msg.type == "time_signature":
                    signature_events.append((absolute_tick, track_index, event_index,
                                              int(msg.numerator), int(msg.denominator)))

        merged_tempos = {}
        for tick, _track_index, _event_index, tempo in sorted(tempo_events):
            merged_tempos[tick] = max(1, tempo)
        if 0 not in merged_tempos:
            merged_tempos[0] = 500000
        self.tempo_changes = sorted(merged_tempos.items())
        self.tempo_bpm = max(1, round(60_000_000 / self.tempo_changes[0][1]))

        merged_signatures = {}
        for tick, _track_index, _event_index, numerator, denominator in sorted(signature_events):
            merged_signatures[tick] = (max(1, numerator), max(1, denominator))
        if 0 not in merged_signatures:
            merged_signatures[0] = (4, 4)
        self.time_signature_changes = [(tick, values[0], values[1])
                                        for tick, values in sorted(merged_signatures.items())]
        self.numerator, self.denominator = self.time_signature_changes[0][1:]

        parsed_tracks: list[TrackData] = []
        max_note_id = 0
        max_controller_id = 0
        for track_index, source_track in enumerate(mid.tracks):
            name = f"Track {track_index + 1}"
            program = 0
            channel = min(track_index, 15)
            first_channel_seen = False
            volume, pan = 100, 64
            color = ""
            absolute_tick = 0
            active: dict[tuple[int, int], deque[tuple[int, int, int]]] = defaultdict(deque)
            notes: list[MidiNote] = []
            controller_events: list[ControllerEvent] = []
            raw_events: list[RawMidiEvent] = []

            for event_order, msg in enumerate(source_track):
                absolute_tick += int(msg.time)
                if msg.is_meta:
                    if msg.type == "track_name":
                        name = msg.name or name
                    elif msg.type == "text" and msg.text.startswith("PYQT_MIDI_TRACK_COLOR="):
                        candidate = msg.text.split("=", 1)[1].strip()
                        if len(candidate) == 7 and candidate.startswith("#"):
                            color = candidate
                    elif msg.type in ("set_tempo", "time_signature", "end_of_track"):
                        continue
                    else:
                        self._append_raw_event(raw_events, absolute_tick, event_order, msg, True)
                    continue

                msg_channel = int(getattr(msg, "channel", channel))
                if hasattr(msg, "channel") and not first_channel_seen:
                    channel = msg_channel
                    first_channel_seen = True

                if msg.type == "note_on" and msg.velocity > 0:
                    active[(msg_channel, int(msg.note))].append((absolute_tick, int(msg.velocity), event_order))
                elif msg.type in ("note_off", "note_on"):
                    key = (msg_channel, int(msg.note))
                    if active[key]:
                        start_tick, velocity, start_order = active[key].popleft()
                        max_note_id += 1
                        notes.append(MidiNote(max_note_id, start_tick,
                                              max(1, absolute_tick - start_tick),
                                              int(msg.note), velocity, msg_channel,
                                              start_order, event_order,
                                              max(0, min(127, int(msg.velocity)))))
                    else:
                        # 孤立 Note Off / velocity=0 Note On 也保留，不能静默丢弃。
                        self._append_raw_event(raw_events, absolute_tick, event_order, msg, False)
                elif msg.type == "control_change":
                    controller_kind = {1: "cc1", 7: "cc7", 10: "cc10",
                                       11: "cc11", 64: "sustain"}.get(int(msg.control))
                    if controller_kind is not None:
                        max_controller_id += 1
                        value = (127 if msg.value >= 64 else 0) if controller_kind == "sustain" else int(msg.value)
                        controller_events.append(ControllerEvent(
                            max_controller_id, absolute_tick, controller_kind, value,
                            msg_channel, event_order))
                        if absolute_tick == 0 and msg_channel == channel:
                            if msg.control == 7:
                                volume = int(msg.value)
                            elif msg.control == 10:
                                pan = int(msg.value)
                    else:
                        self._append_raw_event(raw_events, absolute_tick, event_order, msg, False)
                elif msg.type == "pitchwheel":
                    max_controller_id += 1
                    controller_events.append(ControllerEvent(
                        max_controller_id, absolute_tick, "pitch_bend",
                        int(msg.pitch) + 8192, msg_channel, event_order))
                else:
                    # Program Change、Bank Select、其他 CC、Aftertouch、SysEx 等均无损保留。
                    if msg.type == "program_change" and absolute_tick == 0 and msg_channel == channel:
                        program = int(msg.program)
                    self._append_raw_event(raw_events, absolute_tick, event_order, msg, False)

            # 对没有 Note Off 的异常/截断 MIDI，按该来源轨道末尾补成最短有效音符，
            # 避免导入后静默丢失对应 Note On。
            for (pending_channel, pitch), pending_notes in active.items():
                while pending_notes:
                    start_tick, velocity, start_order = pending_notes.popleft()
                    max_note_id += 1
                    notes.append(MidiNote(max_note_id, start_tick,
                                          max(1, absolute_tick - start_tick),
                                          pitch, velocity, pending_channel,
                                          start_order, None, 0))

            palette = ["#d66b75", "#d49a55", "#b6a34d", "#72a66b", "#4fa99b",
                       "#4f9dbb", "#668bd0", "#8b79c7", "#b176bd", "#bd7892",
                       "#9a8a72", "#7e9b9a", "#a58bca", "#c18465", "#7193b5"]
            parsed_tracks.append(TrackData(
                name=name, program=program, channel=channel, volume=volume, pan=pan,
                color=color or palette[track_index % len(palette)],
                notes=sorted(notes, key=lambda note: (note.start, note.pitch, note.note_id)),
                controller_events=sorted(controller_events, key=lambda event: (event.tick, event.event_id)),
                raw_events=sorted(raw_events, key=lambda event: (event.tick, event.order, event.event_id))))

        self.tracks = parsed_tracks or [TrackData()]
        self.next_note_id = max_note_id + 1
        self.next_controller_event_id = max_controller_id + 1
        raw_ids = [event.event_id for track in self.tracks for event in track.raw_events]
        self.next_raw_event_id = max(raw_ids, default=0) + 1
        self.file_path = str(Path(filename))

    def save(self, filename: str) -> None:
        """写出 MIDI Type 1；绝对 Tick 经确定性排序后转换为 delta time。"""
        mid = mido.MidiFile(type=1, ticks_per_beat=max(1, int(self.ticks_per_beat)))
        tracks = self.tracks or [TrackData()]
        tempo_changes = sorted({max(0, int(t)): max(1, int(us))
                                for t, us in self.tempo_changes}.items())
        if not tempo_changes or tempo_changes[0][0] != 0:
            tempo_changes.insert(0, (0, mido.bpm2tempo(max(1, self.tempo_bpm))))

        signatures = sorted({max(0, int(t)): (max(1, int(n)), max(1, int(d)))
                             for t, n, d in self.time_signature_changes}.items())
        if not signatures or signatures[0][0] != 0:
            signatures.insert(0, (0, (max(1, int(self.numerator)),
                                      max(1, int(self.denominator)))))
        elif len(signatures) == 1 and signatures[0][0] == 0:
            # 兼容旧代码直接修改 numerator / denominator 的情况。
            signatures[0] = (0, (max(1, int(self.numerator)),
                                 max(1, int(self.denominator))))

        for index, data in enumerate(tracks):
            out = mido.MidiTrack()
            mid.tracks.append(out)
            events = []
            if index == 0:
                serial = 0
                for tempo_tick, tempo_us in tempo_changes:
                    events.append((tempo_tick, 0, serial,
                                   mido.MetaMessage("set_tempo", tempo=tempo_us)))
                    serial += 1
                for sig_tick, (numerator, denominator) in signatures:
                    events.append((sig_tick, 0, serial, mido.MetaMessage(
                        "time_signature", numerator=numerator, denominator=denominator)))
                    serial += 1

            events.append((0, 1, 0, mido.MetaMessage("track_name", name=data.name)))
            track_color = str(getattr(data, "color", "#d66b75"))
            if len(track_color) == 7 and track_color.startswith("#"):
                events.append((0, 1, 1, mido.MetaMessage(
                    "text", text=f"PYQT_MIDI_TRACK_COLOR={track_color}")))

            default_channel = max(0, min(15, int(data.channel)))
            raw_program_at_zero = any(
                not event.is_meta and event.tick == 0 and event.message.get("type") == "program_change"
                and int(event.message.get("channel", default_channel)) == default_channel
                for event in data.raw_events)
            if not raw_program_at_zero:
                events.append((0, 2, 0, mido.Message(
                    "program_change", channel=default_channel,
                    program=max(0, min(127, int(data.program))))))

            for control, kind, baseline in (
                (7, "cc7", max(0, min(127, int(data.volume)))),
                (10, "cc10", max(0, min(127, int(data.pan)))),
            ):
                has_tick_zero_event = any(
                    event.tick == 0 and event.kind == kind
                    and (event.channel is None or int(event.channel) == default_channel)
                    for event in data.controller_events)
                if not has_tick_zero_event:
                    events.append((0, 3, control, mido.Message(
                        "control_change", channel=default_channel,
                        control=control, value=baseline)))

            for raw_event in data.raw_events:
                message = self.raw_event_message(raw_event)
                # track_name / 本项目颜色 / 全局时序 Meta 已单独规范化写入。
                if message.is_meta and message.type in ("track_name", "set_tempo", "time_signature", "end_of_track"):
                    continue
                if message.is_meta and message.type == "text" and message.text.startswith("PYQT_MIDI_TRACK_COLOR="):
                    continue
                events.append((max(0, int(raw_event.tick)), 4,
                               int(raw_event.order) * 100000 + int(raw_event.event_id), message))

            for controller_event in data.controller_events:
                tick = max(0, int(controller_event.tick))
                kind = str(controller_event.kind)
                value = int(controller_event.value)
                channel = default_channel if controller_event.channel is None else max(0, min(15, int(controller_event.channel)))
                if kind == "pitch_bend":
                    message = mido.Message("pitchwheel", channel=channel,
                                           pitch=max(-8192, min(8191, value - 8192)))
                else:
                    control = {"cc1": 1, "cc7": 7, "cc10": 10, "cc11": 11, "sustain": 64}.get(kind)
                    if control is None:
                        continue
                    message = mido.Message("control_change", channel=channel,
                                           control=control, value=max(0, min(127, value)))
                if getattr(controller_event, "source_order", None) is not None:
                    event_priority = 4
                    event_order = int(controller_event.source_order) * 100000 + int(controller_event.event_id)
                else:
                    event_priority = 5
                    event_order = int(controller_event.event_id)
                events.append((tick, event_priority, event_order, message))

            for note in data.notes:
                pitch = max(0, min(127, int(note.pitch)))
                velocity = max(1, min(127, int(note.velocity)))
                channel = default_channel if note.channel is None else max(0, min(15, int(note.channel)))
                start = max(0, int(note.start))
                end = max(start + 1, int(note.end))
                if getattr(note, "source_off_order", None) is not None:
                    off_priority = 4
                    off_order = int(note.source_off_order) * 100000 + int(note.note_id)
                else:
                    off_priority = 6
                    off_order = int(note.note_id) * 2
                if getattr(note, "source_on_order", None) is not None:
                    on_priority = 4
                    on_order = int(note.source_on_order) * 100000 + int(note.note_id)
                else:
                    on_priority = 7
                    on_order = int(note.note_id) * 2
                events.append((end, off_priority, off_order,
                               mido.Message("note_off", channel=channel, note=pitch,
                                            velocity=max(0, min(127, int(getattr(note, "release_velocity", 0)))))))
                events.append((start, on_priority, on_order,
                               mido.Message("note_on", channel=channel, note=pitch, velocity=velocity)))

            events.sort(key=lambda item: (item[0], item[1], item[2]))
            previous_tick = 0
            for tick, _priority, _order, message in events:
                tick = max(0, int(tick))
                out.append(message.copy(time=max(0, tick - previous_tick)))
                previous_tick = tick

        mid.save(filename)
        self.file_path = str(Path(filename))
