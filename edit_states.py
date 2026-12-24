"""钢琴卷帘编辑状态：将选择、移动、缩放、绘制操作拆分为独立状态。"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QRectF, QTimer
from PyQt6.QtGui import QBrush, QColor, QPen
from PyQt6.QtWidgets import QGraphicsRectItem

from commands import AddNoteCommand, AddNotesCommand, MoveNotesCommand, ResizeNotesCommand


class EditState:
    """鼠标编辑状态基类。子类只负责视觉预览，模型变更在 end() 时提交。"""

    def __init__(self, scene):
        self.scene = scene

    def begin(self, pos, event):
        pass

    def update(self, pos, event):
        pass

    def end(self, pos, event):
        pass

    def cancel(self):
        """取消当前操作并清除临时预览。"""
        pass


class NoteMoveEditState(EditState):
    """移动一个或多个已选音符；鼠标移动期间只改变图元位置。"""

    def __init__(self, scene, note_item):
        super().__init__(scene)
        self.note_item = note_item
        self.press_pos = None
        self.old_values = {}
        self.new_values = {}

    def begin(self, pos, event):
        self.press_pos = pos
        items = self.scene.selected_note_items()
        if self.note_item not in items:
            items = [self.note_item]
        for item in items:
            note = self.scene.project.find_note(item.track_index, item.note_id)
            if note is not None:
                self.old_values[item.note_id] = (note.start, note.pitch)
        self.new_values = dict(self.old_values)

    def update(self, pos, event):
        if self.press_pos is None or not self.old_values:
            return
        dx = pos.x() - self.press_pos.x()
        dy = pos.y() - self.press_pos.y()
        tpb = self.scene.project.ticks_per_beat
        raw_delta = dx / max(1.0, self.scene.pixels_per_beat) * tpb
        primary = self.old_values.get(self.note_item.note_id)
        if primary is None:
            return
        # 以主音符的新起点对齐网格，再把相同偏移量应用到整组音符。
        raw_target = primary[0] + raw_delta
        target_start = (self.scene.snap_tick(raw_target) if self.scene.snap_on_move
                        else max(0, int(round(raw_target))))
        delta_tick = target_start - primary[0]
        pitch_delta = int(round(-dy / self.scene.row_height))
        self.new_values = {}
        for note_id, (old_start, old_pitch) in self.old_values.items():
            new_start = max(0, old_start + delta_tick)
            new_pitch = max(0, min(127, old_pitch + pitch_delta))
            self.new_values[note_id] = (new_start, new_pitch)
            item = self.scene.note_item_by_id(note_id)
            if item is not None:
                item.setPos(self.scene.tick_to_x(new_start), self.scene.pitch_to_y(new_pitch))

    def end(self, pos, event):
        if not self.new_values:
            return
        if self.new_values != self.old_values:
            self.scene.undo_stack.push(MoveNotesCommand(
                self.scene.project, self.scene.track_index,
                self.old_values, self.new_values, self.scene.changed_callback
            ))

    def cancel(self):
        for note_id, (start, pitch) in self.old_values.items():
            item = self.scene.note_item_by_id(note_id)
            if item is not None:
                item.setPos(self.scene.tick_to_x(start), self.scene.pitch_to_y(pitch))


class NoteCopyMoveEditState(EditState):
    """按住 Alt 拖动已选音符时复制整组音符，并实时预览副本位置。"""
    def __init__(self, scene, note_item):
        super().__init__(scene)
        self.note_item = note_item
        self.press_pos = None
        self.source_notes = []
        self.preview_items = []
        self.new_notes = []
        self.delta_tick = 0
        self.delta_pitch = 0

    def begin(self, pos, event):
        self.press_pos = pos
        selected = self.scene.selected_note_items()
        if self.note_item not in selected:
            selected = [self.note_item]
        track = self.scene.project.tracks[self.scene.track_index]
        by_id = {n.note_id: n for n in track.notes}
        self.source_notes = [by_id[i.note_id] for i in selected if i.note_id in by_id]
        if not self.source_notes:
            return
        color = QColor(getattr(track, "color", "#419bd7"))
        for note in self.source_notes:
            clone = self.scene.project.create_note(
                note.start, note.duration, note.pitch, note.velocity,
                channel=getattr(note, "channel", None),
                release_velocity=getattr(note, "release_velocity", 0))
            self.new_notes.append(clone)
            preview = QGraphicsRectItem(0, 0, self.scene.duration_to_width(clone.duration),
                                        self.scene.row_height - 1)
            preview.setPos(self.scene.tick_to_x(clone.start), self.scene.pitch_to_y(clone.pitch))
            preview.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 150)))
            preview.setPen(QPen(color.lighter(145), 1, Qt.PenStyle.DashLine))
            preview.setZValue(500)
            preview.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.scene.addItem(preview)
            self.preview_items.append(preview)

    def update(self, pos, event):
        if self.press_pos is None or not self.new_notes:
            return
        dx = pos.x() - self.press_pos.x()
        dy = pos.y() - self.press_pos.y()
        primary = self.source_notes[0]
        raw_delta = dx / max(1.0, self.scene.pixels_per_beat) * self.scene.project.ticks_per_beat
        raw_target = primary.start + raw_delta
        target = (self.scene.snap_tick(raw_target) if self.scene.snap_on_move
                  else max(0, int(round(raw_target))))
        self.delta_tick = target - primary.start
        self.delta_pitch = int(round(-dy / max(1, self.scene.row_height)))
        for note, preview in zip(self.new_notes, self.preview_items):
            preview.setPos(self.scene.tick_to_x(max(0, note.start + self.delta_tick)),
                           self.scene.pitch_to_y(max(0, min(127, note.pitch + self.delta_pitch))))

    def _remove_previews(self):
        for item in self.preview_items:
            if item.scene() is self.scene:
                self.scene.removeItem(item)
        self.preview_items.clear()

    def end(self, pos, event):
        self.update(pos, event)
        self._remove_previews()
        if not self.new_notes:
            return
        for note in self.new_notes:
            note.start = max(0, note.start + self.delta_tick)
            note.pitch = max(0, min(127, note.pitch + self.delta_pitch))
        if self.delta_tick or self.delta_pitch:
            copied_ids = {note.note_id for note in self.new_notes}
            self.scene.undo_stack.push(AddNotesCommand(
                self.scene.project, self.scene.track_index, self.new_notes,
                self.scene.changed_callback, "拖动复制音符"))
            QTimer.singleShot(0, lambda ids=copied_ids: self.scene._select_note_ids(ids))

    def cancel(self):
        self._remove_previews()


class NoteResizeEditState(EditState):
    """调整音符长度；按住 Alt 时将长度变化量传递给后续音符。"""

    def __init__(self, scene, note_item, ripple=False):
        super().__init__(scene)
        self.note_item = note_item
        self.ripple = ripple
        self.press_x = 0.0
        self.target_id = note_item.note_id
        self.old_values = {}  # id -> (start, duration)
        self.new_values = {}
        self.new_duration = 1

    def begin(self, pos, event):
        self.press_x = pos.x()
        target = self.scene.project.find_note(self.scene.track_index, self.target_id)
        if target is None:
            return
        self.old_values[target.note_id] = (target.start, target.duration)
        if self.ripple:
            for note in self.scene.project.tracks[self.scene.track_index].notes:
                if note.note_id != target.note_id and note.start >= target.end:
                    self.old_values[note.note_id] = (note.start, note.duration)
        self.new_values = dict(self.old_values)
        self.new_duration = target.duration

    def update(self, pos, event):
        target_old = self.old_values.get(self.target_id)
        if target_old is None:
            return
        _old_start, old_duration = target_old
        dx = pos.x() - self.press_x
        raw_delta = dx / max(1.0, self.scene.pixels_per_beat) * self.scene.project.ticks_per_beat
        q = self.scene.grid_unit
        minimum_duration = q if self.scene.snap_enabled else 1
        if self.scene.snap_enabled:
            new_duration = max(minimum_duration, int(round((old_duration + raw_delta) / q) * q))
        else:
            new_duration = max(minimum_duration, int(round(old_duration + raw_delta)))
        delta = new_duration - old_duration
        self.new_duration = new_duration
        self.new_values = {}
        for note_id, (old_start, duration) in self.old_values.items():
            if note_id == self.target_id:
                self.new_values[note_id] = (old_start, new_duration)
            else:
                self.new_values[note_id] = (max(0, old_start + delta), duration)

        target_item = self.scene.note_item_by_id(self.target_id)
        if target_item is not None:
            target_item.setRect(0, 0, self.scene.duration_to_width(new_duration), self.scene.row_height - 1)
        for note_id, (new_start, _duration) in self.new_values.items():
            if note_id == self.target_id:
                continue
            item = self.scene.note_item_by_id(note_id)
            if item is not None:
                item.setX(self.scene.tick_to_x(new_start))

    def end(self, pos, event):
        if self.new_values and self.new_values != self.old_values:
            self.scene.undo_stack.push(ResizeNotesCommand(
                self.scene.project, self.scene.track_index,
                self.old_values, self.new_values, self.scene.changed_callback
            ))

    def cancel(self):
        for note_id, (start, duration) in self.old_values.items():
            item = self.scene.note_item_by_id(note_id)
            if item is None:
                continue
            item.setX(self.scene.tick_to_x(start))
            if note_id == self.target_id:
                item.setRect(0, 0, self.scene.duration_to_width(duration), self.scene.row_height - 1)


class NoteDrawEditState(EditState):
    """画笔状态：先绘制临时音符，结束时才创建模型并提交添加命令。"""

    def __init__(self, scene):
        super().__init__(scene)
        self.start_tick = 0
        self.pitch = 60
        self.duration = 1
        self.preview = None
        self.press_x = 0.0
        self.dragged = False

    def begin(self, pos, event):
        self.press_x = pos.x()
        self.start_tick = self.scene.snap_tick(self.scene.x_to_tick(pos.x()))
        self.pitch = self.scene.y_to_pitch(pos.y())
        self.duration = max(1, int(self.scene.default_note_length))
        x = self.scene.tick_to_x(self.start_tick)
        y = self.scene.pitch_to_y(self.pitch)
        self.preview = QGraphicsRectItem(0, 0, self.scene.duration_to_width(self.duration),
                                         self.scene.row_height - 1)
        self.preview.setPos(x, y)
        self.preview.setBrush(QBrush(QColor(120, 190, 225, 135)))
        self.preview.setPen(QPen(QColor(55, 150, 210), 1, Qt.PenStyle.DashLine))
        self.preview.setZValue(500)
        self.preview.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.scene.addItem(self.preview)

    def update(self, pos, event):
        end_tick = self.scene.snap_tick(self.scene.x_to_tick(pos.x()))
        if abs(pos.x() - self.press_x) > 1.0:
            self.dragged = True
        if self.dragged:
            minimum_duration = self.scene.grid_unit if self.scene.snap_enabled else 1
            self.duration = max(minimum_duration, end_tick - self.start_tick)
        if self.preview is not None:
            self.preview.setRect(0, 0, self.scene.duration_to_width(self.duration),
                                 self.scene.row_height - 1)

    def end(self, pos, event):
        self.update(pos, event)
        if self.preview is not None:
            self.scene.removeItem(self.preview)
            self.preview = None
        if not (0 <= self.scene.track_index < len(self.scene.project.tracks)):
            return
        note = self.scene.project.create_note(self.start_tick, self.duration, self.pitch, 100)
        self.scene.undo_stack.push(AddNoteCommand(
            self.scene.project, self.scene.track_index, note, self.scene.changed_callback
        ))

    def cancel(self):
        if self.preview is not None and self.preview.scene() is self.scene:
            self.scene.removeItem(self.preview)
        self.preview = None


class SelectionEditState(EditState):
    """框选状态：拖动时实时更新与选择框相交的当前轨道音符。"""

    def __init__(self, scene, additive=False):
        super().__init__(scene)
        self.start_pos = None
        self.additive = additive
        self.initial_ids = set()
        self.selection_box = None

    def begin(self, pos, event):
        self.start_pos = pos
        if self.additive:
            self.initial_ids = {item.note_id for item in self.scene.selected_note_items()}
        else:
            self.scene.clearSelection()
        self.selection_box = QGraphicsRectItem(QRectF(pos, pos))
        self.selection_box.setBrush(QBrush(QColor(90, 150, 220, 45)))
        self.selection_box.setPen(QPen(QColor(115, 175, 235), 1, Qt.PenStyle.DashLine))
        self.selection_box.setZValue(600)
        self.selection_box.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.scene.addItem(self.selection_box)

    def update(self, pos, event):
        if self.start_pos is None or self.selection_box is None:
            return
        rect = QRectF(self.start_pos, pos).normalized()
        self.selection_box.setRect(rect)
        keep = set(self.initial_ids)
        for item in self.scene.note_items():
            if item.track_index != self.scene.track_index:
                continue
            if item.sceneBoundingRect().intersects(rect):
                keep.add(item.note_id)
        for item in self.scene.note_items():
            if item.track_index == self.scene.track_index:
                item.setSelected(item.note_id in keep)

    def end(self, pos, event):
        self.update(pos, event)
        if self.selection_box is not None:
            self.scene.removeItem(self.selection_box)
            self.selection_box = None

    def cancel(self):
        if self.selection_box is not None and self.selection_box.scene() is self.scene:
            self.scene.removeItem(self.selection_box)
        self.selection_box = None
        for item in self.scene.note_items():
            if item.track_index == self.scene.track_index:
                item.setSelected(item.note_id in self.initial_ids)


class PlayheadSeekEditState(EditState):
    """播放头拖动状态：将横坐标即时转换为 MIDI tick 并向播放引擎发出定位信号。"""

    def update(self, pos, event):
        tick = max(0, int(round(self.scene.x_to_tick(pos.x()))))
        self.scene.set_playhead(tick)
        self.scene.playheadSeekRequested.emit(tick)

    def begin(self, pos, event):
        # 拖动期间暂停播放头自动跟随，避免自动滚动与鼠标拖动相互改变
        # scene/view 坐标映射，产生重入的鼠标事件和重复 seek。
        self.scene.playheadSeekStarted.emit()
        self.update(pos, event)

    def end(self, pos, event):
        try:
            self.update(pos, event)
        finally:
            self.scene.playheadSeekFinished.emit()

    def cancel(self):
        self.scene.playheadSeekFinished.emit()
