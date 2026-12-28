"""撤销/重做命令。每个命令只修改模型，并通过回调刷新界面。"""
from __future__ import annotations
import copy
from typing import Callable

from PyQt6.QtGui import QUndoCommand
from midi_model import MidiProject, MidiNote, TrackData, ControllerEvent


class AddNoteCommand(QUndoCommand):
    def __init__(self, project: MidiProject, track_index: int, note: MidiNote, changed: Callable[[], None]):
        super().__init__("添加音符")
        self.project, self.track_index = project, track_index
        self.note, self.changed = copy.deepcopy(note), changed

    def redo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            track = self.project.tracks[self.track_index]
            if not any(n.note_id == self.note.note_id for n in track.notes):
                track.notes.append(copy.deepcopy(self.note))
                track.notes.sort(key=lambda n: n.start)
        self.changed()

    def undo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            self.project.tracks[self.track_index].notes = [n for n in self.project.tracks[self.track_index].notes
                                                           if n.note_id != self.note.note_id]
        self.changed()


class AddNoteToTrackCommand(QUndoCommand):
    """按轨道对象引用添加录音音符，轨道重排后撤销/重做仍指向原轨道。"""
    def __init__(self, project: MidiProject, track: TrackData, note: MidiNote,
                 changed: Callable[[], None]):
        super().__init__("录入 MIDI 音符")
        self.project = project
        self.track = track
        self.note = copy.deepcopy(note)
        self.changed = changed

    def _current_track(self):
        return next((item for item in self.project.tracks if item is self.track), None)

    def redo(self):
        track = self._current_track()
        if track is not None and not any(n.note_id == self.note.note_id for n in track.notes):
            track.notes.append(copy.deepcopy(self.note))
            track.notes.sort(key=lambda item: (item.start, item.pitch))
        self.changed()

    def undo(self):
        track = self._current_track()
        if track is not None:
            track.notes = [item for item in track.notes if item.note_id != self.note.note_id]
        self.changed()


class TrackControllerEventsCommand(QUndoCommand):
    """按轨道对象引用批量录入控制器，轨道重排后仍能正确撤销。"""
    def __init__(self, project: MidiProject, track: TrackData,
                 old_events, new_events, changed: Callable[[], None],
                 text: str = "录制 MIDI 控制器"):
        super().__init__(text)
        self.project = project
        self.track = track
        self.old_events = copy.deepcopy(list(old_events))
        self.new_events = copy.deepcopy(list(new_events))
        self.changed = changed

    def _apply(self, events):
        if any(item is self.track for item in self.project.tracks):
            self.track.controller_events = copy.deepcopy(list(events))
            self.track.controller_events.sort(key=lambda event: (event.tick, event.event_id))
            if self.track.controller_events:
                self.project.next_controller_event_id = max(
                    self.project.next_controller_event_id,
                    max(event.event_id for event in self.track.controller_events) + 1)
        self.changed()

    def redo(self):
        self._apply(self.new_events)

    def undo(self):
        self._apply(self.old_events)


class TrackRawEventsCommand(QUndoCommand):
    """按轨道对象引用批量添加/移除原始 MIDI 消息，支持撤销和轨道重排。"""
    def __init__(self, project: MidiProject, track: TrackData,
                 old_events, new_events, changed: Callable[[], None],
                 text: str = "录制原始 MIDI 事件"):
        super().__init__(text)
        self.project = project
        self.track = track
        self.old_events = copy.deepcopy(list(old_events))
        self.new_events = copy.deepcopy(list(new_events))
        self.changed = changed

    def _apply(self, events):
        if any(item is self.track for item in self.project.tracks):
            self.track.raw_events = copy.deepcopy(list(events))
            self.track.raw_events.sort(key=lambda event: (event.tick, event.order, event.event_id))
            if self.track.raw_events:
                self.project.next_raw_event_id = max(
                    self.project.next_raw_event_id,
                    max(event.event_id for event in self.track.raw_events) + 1)
        self.changed()

    def redo(self):
        self._apply(self.new_events)

    def undo(self):
        self._apply(self.old_events)


class DeleteNoteCommand(QUndoCommand):
    def __init__(self, project: MidiProject, track_index: int, note: MidiNote, changed: Callable[[], None]):
        super().__init__("删除音符")
        self.project, self.track_index = project, track_index
        self.note, self.changed = copy.deepcopy(note), changed

    def redo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            self.project.tracks[self.track_index].notes = [n for n in self.project.tracks[self.track_index].notes
                                                           if n.note_id != self.note.note_id]
        self.changed()

    def undo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            self.project.tracks[self.track_index].notes.append(copy.deepcopy(self.note))
            self.project.tracks[self.track_index].notes.sort(key=lambda n: n.start)
        self.changed()


class MoveNoteCommand(QUndoCommand):
    def __init__(self, project: MidiProject, track_index: int, note_id: int,
                 old_start: int, old_pitch: int, new_start: int, new_pitch: int,
                 changed: Callable[[], None]):
        super().__init__("移动音符")
        self.project, self.track_index, self.note_id = project, track_index, note_id
        self.old = (old_start, old_pitch)
        self.new = (new_start, new_pitch)
        self.changed = changed

    def _set(self, values):
        note = self.project.find_note(self.track_index, self.note_id)
        if note:
            note.start, note.pitch = max(0, values[0]), max(0, min(127, values[1]))
        self.changed()

    def redo(self): self._set(self.new)
    def undo(self): self._set(self.old)


class ResizeNoteCommand(QUndoCommand):
    def __init__(self, project: MidiProject, track_index: int, note_id: int,
                 old_duration: int, new_duration: int, changed: Callable[[], None]):
        super().__init__("调整音符长度")
        self.project, self.track_index, self.note_id = project, track_index, note_id
        self.old, self.new, self.changed = old_duration, max(1, new_duration), changed

    def _set(self, duration):
        note = self.project.find_note(self.track_index, self.note_id)
        if note:
            note.duration = max(1, duration)
        self.changed()

    def redo(self): self._set(self.new)
    def undo(self): self._set(self.old)


class VelocityCommand(QUndoCommand):
    def __init__(self, project: MidiProject, track_index: int, note_id: int,
                 old_velocity: int, new_velocity: int, changed: Callable[[], None]):
        super().__init__("调整力度")
        self.project, self.track_index, self.note_id = project, track_index, note_id
        self.old, self.new, self.changed = old_velocity, max(1, min(127, new_velocity)), changed

    def _set(self, velocity):
        note = self.project.find_note(self.track_index, self.note_id)
        if note:
            note.velocity = max(1, min(127, velocity))
        self.changed()

    def redo(self): self._set(self.new)
    def undo(self): self._set(self.old)


class AddTrackCommand(QUndoCommand):
    def __init__(self, project: MidiProject, track: TrackData, changed: Callable[[], None]):
        super().__init__("添加轨道")
        self.project, self.track, self.changed = project, copy.deepcopy(track), changed

    def redo(self):
        self.project.tracks.append(copy.deepcopy(self.track))
        self.changed()

    def undo(self):
        if self.project.tracks:
            self.project.tracks.pop()
        self.changed()


class DeleteTrackCommand(QUndoCommand):
    def __init__(self, project: MidiProject, index: int, changed: Callable[[], None]):
        super().__init__("删除轨道")
        self.project, self.index, self.changed = project, index, changed
        self.track = copy.deepcopy(project.tracks[index])

    def redo(self):
        if 0 <= self.index < len(self.project.tracks):
            self.project.tracks.pop(self.index)
        self.changed()

    def undo(self):
        self.project.tracks.insert(min(self.index, len(self.project.tracks)), copy.deepcopy(self.track))
        self.changed()


class MoveNotesCommand(QUndoCommand):
    """批量移动音符命令，保存每个音符的旧/新起点和音高。"""

    def __init__(self, project: MidiProject, track_index: int,
                 old_values: dict[int, tuple[int, int]],
                 new_values: dict[int, tuple[int, int]], changed: Callable[[], None]):
        super().__init__("移动音符")
        self.project = project
        self.track_index = track_index
        self.old_values = dict(old_values)
        self.new_values = dict(new_values)
        self.changed = changed

    def _apply(self, values):
        if 0 <= self.track_index < len(self.project.tracks):
            track = self.project.tracks[self.track_index]
            for note in track.notes:
                if note.note_id in values:
                    start, pitch = values[note.note_id]
                    note.start = max(0, int(start))
                    note.pitch = max(0, min(127, int(pitch)))
            track.notes.sort(key=lambda note: (note.start, note.pitch))
        self.changed()

    def redo(self):
        self._apply(self.new_values)

    def undo(self):
        self._apply(self.old_values)


class ResizeNotesCommand(QUndoCommand):
    """批量调整音符时值/起点，支持 Alt 涟漪式移动后续音符。"""

    def __init__(self, project: MidiProject, track_index: int,
                 old_values: dict[int, tuple[int, int]],
                 new_values: dict[int, tuple[int, int]], changed: Callable[[], None]):
        super().__init__("调整音符长度" if len(old_values) == 1 else "调整长度并移动后续音符")
        self.project = project
        self.track_index = track_index
        self.old_values = dict(old_values)
        self.new_values = dict(new_values)
        self.changed = changed

    def _apply(self, values):
        if 0 <= self.track_index < len(self.project.tracks):
            track = self.project.tracks[self.track_index]
            for note in track.notes:
                if note.note_id in values:
                    start, duration = values[note.note_id]
                    note.start = max(0, int(start))
                    note.duration = max(1, int(duration))
            track.notes.sort(key=lambda note: (note.start, note.pitch))
        self.changed()

    def redo(self):
        self._apply(self.new_values)

    def undo(self):
        self._apply(self.old_values)


class TempoMapCommand(QUndoCommand):
    """以完整 Tempo Map 快照记录速度事件编辑，保证一次交互对应一次撤销。"""

    def __init__(self, project: MidiProject, old_changes, new_changes,
                 changed: Callable[[], None], text: str = "编辑速度事件"):
        super().__init__(text)
        self.project = project
        self.old_changes = sorted((int(t), int(us)) for t, us in old_changes)
        self.new_changes = sorted((int(t), int(us)) for t, us in new_changes)
        self.changed = changed

    def _apply(self, changes):
        normalized = {max(0, int(t)): max(1, int(us)) for t, us in changes}
        if 0 not in normalized:
            normalized[0] = 500000
        self.project.tempo_changes = sorted(normalized.items())
        self.project.tempo_bpm = max(1, round(60_000_000 / self.project.tempo_changes[0][1]))
        self.changed()

    def redo(self):
        self._apply(self.new_changes)

    def undo(self):
        self._apply(self.old_changes)


class TrackPropertiesCommand(QUndoCommand):
    """轨道名称、音色、通道、音量、声像、静音/独奏的统一撤销命令。"""

    def __init__(self, project: MidiProject, track_index: int, old_values: dict,
                 new_values: dict, changed: Callable[[], None]):
        super().__init__("修改轨道属性")
        self.project = project
        self.track_index = int(track_index)
        self.old_values = dict(old_values)
        self.new_values = dict(new_values)
        self.changed = changed

    def _apply(self, values):
        if 0 <= self.track_index < len(self.project.tracks):
            track = self.project.tracks[self.track_index]
            for key, value in values.items():
                if hasattr(track, key):
                    setattr(track, key, value)
        self.changed()

    def redo(self):
        self._apply(self.new_values)

    def undo(self):
        self._apply(self.old_values)


class ReorderTracksCommand(QUndoCommand):
    """按新顺序重排轨道；order 中每个值是执行前轨道列表的原索引。"""
    def __init__(self, project: MidiProject, order: list[int], changed: Callable[[], None]):
        super().__init__("调整轨道顺序")
        self.project = project
        self.order = list(order)
        self.inverse = [0] * len(self.order)
        for new_index, old_index in enumerate(self.order):
            self.inverse[old_index] = new_index
        self.changed = changed

    def _apply(self, order):
        if len(order) == len(self.project.tracks) and sorted(order) == list(range(len(order))):
            old_tracks = list(self.project.tracks)
            self.project.tracks = [old_tracks[i] for i in order]
            self.changed()

    def redo(self):
        self._apply(self.order)

    def undo(self):
        self._apply(self.inverse)


class AddNotesCommand(QUndoCommand):
    """批量添加音符；用于粘贴、快速复制和鼠标拖动复制。"""
    def __init__(self, project: MidiProject, track_index: int, notes: list[MidiNote],
                 changed: Callable[[], None], text: str = "粘贴音符"):
        super().__init__(text)
        self.project, self.track_index = project, int(track_index)
        self.notes = copy.deepcopy(list(notes))
        self.changed = changed

    def redo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            track = self.project.tracks[self.track_index]
            existing = {n.note_id for n in track.notes}
            for note in self.notes:
                if note.note_id not in existing:
                    track.notes.append(copy.deepcopy(note))
            track.notes.sort(key=lambda n: (n.start, n.pitch))
        self.changed()

    def undo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            ids = {n.note_id for n in self.notes}
            track = self.project.tracks[self.track_index]
            track.notes = [n for n in track.notes if n.note_id not in ids]
        self.changed()


class DeleteNotesCommand(QUndoCommand):
    """批量删除音符，保留完整音符快照以支持撤销。"""
    def __init__(self, project: MidiProject, track_index: int, notes: list[MidiNote],
                 changed: Callable[[], None]):
        super().__init__("删除多个音符" if len(notes) > 1 else "删除音符")
        self.project, self.track_index = project, int(track_index)
        self.notes = copy.deepcopy(list(notes))
        self.changed = changed

    def redo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            ids = {n.note_id for n in self.notes}
            track = self.project.tracks[self.track_index]
            track.notes = [n for n in track.notes if n.note_id not in ids]
        self.changed()

    def undo(self):
        if 0 <= self.track_index < len(self.project.tracks):
            track = self.project.tracks[self.track_index]
            existing = {n.note_id for n in track.notes}
            track.notes.extend(copy.deepcopy(n) for n in self.notes if n.note_id not in existing)
            track.notes.sort(key=lambda n: (n.start, n.pitch))
        self.changed()


class VelocityNotesCommand(QUndoCommand):
    """批量修改音符力度，old/new 均为 note_id -> velocity。"""
    def __init__(self, project: MidiProject, track_index: int, old_values: dict[int, int],
                 new_values: dict[int, int], changed: Callable[[], None]):
        super().__init__("批量调整力度")
        self.project, self.track_index = project, int(track_index)
        self.old_values = {int(k): max(1, min(127, int(v))) for k, v in old_values.items()}
        self.new_values = {int(k): max(1, min(127, int(v))) for k, v in new_values.items()}
        self.changed = changed

    def _apply(self, values):
        if 0 <= self.track_index < len(self.project.tracks):
            for note in self.project.tracks[self.track_index].notes:
                if note.note_id in values:
                    note.velocity = values[note.note_id]
        self.changed()

    def redo(self): self._apply(self.new_values)
    def undo(self): self._apply(self.old_values)


class ControllerEventsCommand(QUndoCommand):
    """以轨道控制器事件快照记录一次绘制、移动或删除操作。"""
    def __init__(self, project: MidiProject, track_index: int,
                 old_events: list[ControllerEvent], new_events: list[ControllerEvent],
                 changed: Callable[[], None], text: str = "编辑控制器事件"):
        super().__init__(text)
        self.project = project
        self.track_index = int(track_index)
        self.old_events = copy.deepcopy(list(old_events))
        self.new_events = copy.deepcopy(list(new_events))
        self.changed = changed

    def _apply(self, events):
        if 0 <= self.track_index < len(self.project.tracks):
            track = self.project.tracks[self.track_index]
            track.controller_events = copy.deepcopy(list(events))
            track.controller_events.sort(key=lambda event: (event.tick, event.event_id))
            if track.controller_events:
                self.project.next_controller_event_id = max(
                    self.project.next_controller_event_id,
                    max(event.event_id for event in track.controller_events) + 1)
        self.changed()

    def redo(self):
        self._apply(self.new_events)

    def undo(self):
        self._apply(self.old_events)
