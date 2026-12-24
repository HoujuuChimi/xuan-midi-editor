"""钢琴卷帘下方的 MIDI 控制器编辑轨道。"""
from __future__ import annotations

import copy
import math

from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QColor, QPainter, QPen, QBrush, QFont
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox

from midi_model import ControllerEvent
from commands import ControllerEventsCommand, VelocityCommand


CONTROLLER_OPTIONS = [
    ("velocity", "Velocity / 力度"),
    ("cc1", "CC1 / Modulation 调制"),
    ("cc7", "CC7 / Volume 音量"),
    ("cc10", "CC10 / Pan 声像"),
    ("cc11", "CC11 / Expression 表情"),
    ("pitch_bend", "Pitch Bend / 弯音"),
    ("sustain", "Sustain Pedal / 延音踏板"),
]


class ControllerCanvas(QWidget):
    """自绘控制器曲线；点击空白处添加，拖动节点编辑，右键删除。"""

    def __init__(self, owner: "ControllerLaneWidget"):
        super().__init__(owner)
        self.owner = owner
        self.drag = None
        self.setMinimumHeight(108)
        self.setMaximumHeight(132)
        self.setMouseTracking(True)
        self.setToolTip("左键点击空白处添加控制器事件；拖动节点编辑；右键删除节点。Velocity 节点对应音符起点。")

    @property
    def scene(self):
        return self.owner.piano_roll.scene

    @property
    def project(self):
        return self.owner.project

    @property
    def kind(self):
        return self.owner.current_kind

    def _plot_rect(self):
        # 曲线绘图区从控件最左侧开始，与上方 QGraphicsView 内容起点对齐；
        # 数值标签放在右侧窄栏，避免为 Tick=0 引入水平偏移。
        return QRectF(0, 7, max(1, self.width() - 36), max(1, self.height() - 26))

    def _value_range(self):
        return (0, 16383) if self.kind == "pitch_bend" else (0, 127)

    def _value_y(self, value: int, rect: QRectF | None = None) -> float:
        rect = rect or self._plot_rect()
        low, high = self._value_range()
        fraction = (max(low, min(high, int(value))) - low) / max(1, high - low)
        return rect.bottom() - fraction * rect.height()

    def _y_value(self, y: float) -> int:
        rect = self._plot_rect()
        low, high = self._value_range()
        fraction = max(0.0, min(1.0, (rect.bottom() - y) / max(1.0, rect.height())))
        value = int(round(low + fraction * (high - low)))
        if self.kind == "sustain":
            return 127 if value >= 64 else 0
        return value

    def _tick_x(self, tick: int) -> float:
        ppb = max(1.0, self.owner.pixels_per_beat)
        return float(tick) / max(1, self.project.ticks_per_beat) * ppb - self.owner.scroll_offset

    def _x_tick(self, x: float) -> int:
        ppb = max(1.0, self.owner.pixels_per_beat)
        tick = int(round((x + self.owner.scroll_offset) / ppb * self.project.ticks_per_beat))
        if self.scene.snap_enabled:
            tick = self.scene.snap_tick(tick)
        return max(0, tick)

    def _points(self):
        if not (0 <= self.owner.track_index < len(self.project.tracks)):
            return []
        track = self.project.tracks[self.owner.track_index]
        if self.kind == "velocity":
            points = [(note.note_id, note.start, note.velocity) for note in track.notes]
        else:
            points = [(event.event_id, event.tick, event.value)
                      for event in track.controller_events if event.kind == self.kind]
        if self.drag:
            drag = self.drag
            if drag["kind"] == self.kind:
                if drag["mode"] == "new":
                    points.append((drag["id"], drag["tick"], drag["value"]))
                else:
                    points = [(item_id, drag["tick"], drag["value"])
                              if item_id == drag["id"] else (item_id, tick, value)
                              for item_id, tick, value in points]
        return sorted(points, key=lambda point: (point[1], point[0]))

    def _nearest_point(self, position: QPointF, radius: float = 12.0):
        rect = self._plot_rect()
        best, best_distance = None, radius
        for item_id, tick, value in self._points():
            x, y = self._tick_x(tick), self._value_y(value, rect)
            distance = math.hypot(position.x() - x, position.y() - y)
            if distance <= best_distance:
                best, best_distance = (item_id, tick, value), distance
        return best

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#242830"))
        rect = self._plot_rect()
        painter.fillRect(rect, QColor("#1d2026"))

        # 横向数值参考线与右侧读数。
        painter.setFont(QFont("Segoe UI", 8))
        low, high = self._value_range()
        for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
            y = rect.bottom() - fraction * rect.height()
            painter.setPen(QPen(QColor("#3a404a"), 1, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            value = int(round(low + fraction * (high - low)))
            if self.kind == "sustain":
                value = 127 if value >= 0.5 * (low + high) else 0
            elif self.kind == "pitch_bend":
                value -= 8192
            painter.setPen(QColor("#aab2bf"))
            painter.drawText(QRectF(rect.right() + 2, y - 8, 32, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             str(value))

        # 与钢琴卷帘共享量化网格；拍线和小节线按动态 Time Signature Map 绘制。
        step = max(1, int(self.scene.grid_unit))
        left_tick = max(0, int(self._x_tick(rect.left())))
        right_tick = max(left_tick, int(self._x_tick(rect.right())))
        meter_ticks = self.project.iter_meter_ticks(left_tick, right_tick)
        meter_map = {tick: is_bar for tick, is_bar, _bar, _beat in meter_ticks}

        first_tick = max(0, (left_tick // step) * step)
        tick = first_tick
        last_tick = right_tick + step
        while tick <= last_tick:
            if tick not in meter_map:
                x = self._tick_x(tick)
                if rect.left() <= x <= rect.right():
                    painter.setPen(QPen(QColor("#353b45"), 0.8))
                    painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            tick += step

        display = getattr(self.scene, "display_preferences", {})
        for meter_tick, is_bar, _bar_number, _beat_number in self.project.iter_meter_ticks(left_tick, right_tick):
            if is_bar and not display.get("show_bar_lines", True):
                continue
            if not is_bar and not display.get("show_beat_lines", True):
                continue
            x = self._tick_x(meter_tick)
            if rect.left() <= x <= rect.right():
                color = QColor("#747f90") if is_bar else QColor("#515966")
                width = 1.4 if is_bar else 1.0
                painter.setPen(QPen(color, width))
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))

        track_color = QColor("#70b6e8")
        if 0 <= self.owner.track_index < len(self.project.tracks):
            candidate = QColor(self.project.tracks[self.owner.track_index].color)
            if candidate.isValid():
                track_color = candidate.lighter(135)
        points = self._points()
        if self.kind == "velocity":
            painter.setPen(QPen(track_color, 2))
            for _item_id, tick, value in points:
                x = self._tick_x(tick)
                if rect.left() - 2 <= x <= rect.right() + 2:
                    y = self._value_y(value, rect)
                    painter.drawLine(QPointF(x, rect.bottom()), QPointF(x, y))
                    painter.setBrush(QBrush(track_color))
                    painter.drawEllipse(QPointF(x, y), 3.6, 3.6)
        else:
            if points:
                path_points = [QPointF(self._tick_x(tick), self._value_y(value, rect))
                               for _item_id, tick, value in points]
                painter.setPen(QPen(track_color, 1.8))
                for first, second in zip(path_points, path_points[1:]):
                    painter.drawLine(first, second)
                painter.setPen(QPen(track_color, 1.5))
                painter.setBrush(QBrush(track_color))
                for point in path_points:
                    if rect.left() - 5 <= point.x() <= rect.right() + 5:
                        painter.drawLine(QPointF(point.x(), rect.bottom()), point)
                        painter.drawEllipse(point, 4.0, 4.0)

        if self.drag and self.drag["kind"] == self.kind:
            x = self._tick_x(self.drag["tick"])
            y = self._value_y(self.drag["value"], rect)
            painter.setPen(QPen(QColor("#ffffff"), 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(QBrush(QColor("#ffffff")))
            painter.drawEllipse(QPointF(x, y), 6.0, 6.0)
        # 绘制边框前必须清除节点绘制时留下的实心画刷；否则
        # QPainter.drawRect 会用当前画刷填满整个绘图区，遮住曲线和节点。
        painter.setPen(QPen(QColor("#68717e"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        painter.end()

    def mousePressEvent(self, event):
        if not (0 <= self.owner.track_index < len(self.project.tracks)):
            return
        pos = event.position()
        nearest = self._nearest_point(pos)
        if event.button() == Qt.MouseButton.RightButton:
            if nearest and self.kind != "velocity":
                self._delete_controller_event(nearest[0])
            elif nearest and self.kind == "velocity":
                self._set_velocity(nearest[0], 100)
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if nearest:
            item_id, old_tick, old_value = nearest
            self.drag = {"kind": self.kind, "mode": "move", "id": item_id,
                         "old_tick": old_tick, "old_value": old_value,
                         "tick": old_tick, "value": old_value}
        elif self.kind != "velocity":
            tick = self._x_tick(pos.x())
            value = self._y_value(pos.y())
            new_event = self.project.create_controller_event(tick, self.kind, value)
            self.drag = {"kind": self.kind, "mode": "new", "id": new_event.event_id,
                         "old_tick": tick, "old_value": value, "tick": tick, "value": value,
                         "event": new_event}
        else:
            self.drag = None
        if self.drag:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        if not self.drag:
            nearest = self._nearest_point(event.position())
            self.setCursor(Qt.CursorShape.OpenHandCursor if nearest else Qt.CursorShape.CrossCursor)
            return
        pos = event.position()
        if self.drag["mode"] == "move" and self.kind == "velocity":
            tick = self.drag["old_tick"]
        else:
            tick = self._x_tick(pos.x())
        self.drag["tick"] = tick
        self.drag["value"] = self._y_value(pos.y())
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.drag:
            return
        drag = self.drag
        self.drag = None
        self.unsetCursor()
        if drag["mode"] == "move" and drag["tick"] == drag["old_tick"] and drag["value"] == drag["old_value"]:
            self.update()
            return
        if drag["kind"] == "velocity":
            self._set_velocity(drag["id"], drag["value"])
        else:
            track = self.project.tracks[self.owner.track_index]
            old_events = copy.deepcopy(track.controller_events)
            if drag["mode"] == "new":
                new_events = copy.deepcopy(old_events)
                item = copy.deepcopy(drag["event"])
                item.tick, item.value = drag["tick"], drag["value"]
                new_events.append(item)
                label = f"添加 {self.owner.current_label} 事件"
            else:
                new_events = copy.deepcopy(old_events)
                for item in new_events:
                    if item.event_id == drag["id"]:
                        item.tick, item.value = drag["tick"], drag["value"]
                        break
                label = f"编辑 {self.owner.current_label} 事件"
            self.owner.undo_stack.push(ControllerEventsCommand(
                self.project, self.owner.track_index, old_events, new_events,
                self.owner.changed_callback, label))
        self.update()
        event.accept()

    def _set_velocity(self, note_id: int, value: int):
        note = self.project.find_note(self.owner.track_index, note_id)
        if note is None:
            return
        value = max(1, min(127, int(value)))
        if note.velocity != value:
            self.owner.undo_stack.push(VelocityCommand(
                self.project, self.owner.track_index, note_id, note.velocity, value,
                self.owner.changed_callback))

    def _delete_controller_event(self, event_id: int):
        track = self.project.tracks[self.owner.track_index]
        old_events = copy.deepcopy(track.controller_events)
        new_events = [item for item in copy.deepcopy(old_events) if item.event_id != event_id]
        if len(new_events) != len(old_events):
            self.owner.undo_stack.push(ControllerEventsCommand(
                self.project, self.owner.track_index, old_events, new_events,
                self.owner.changed_callback, f"删除 {self.owner.current_label} 事件"))


class ControllerLaneWidget(QWidget):
    """控制器轨道容器；与钢琴卷帘共享横向滚动和缩放。"""

    def __init__(self, piano_roll, project, undo_stack, changed_callback, parent=None):
        super().__init__(parent)
        self.piano_roll = piano_roll
        self.project = project
        self.undo_stack = undo_stack
        self.changed_callback = changed_callback
        self.track_index = 0
        self.current_kind = "velocity"
        self.current_label = "Velocity / 力度"
        self.scroll_offset = 0
        self.pixels_per_beat = 96.0
        self.setFixedHeight(142)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(8, 3, 8, 3)
        header.addWidget(QLabel("控制器："))
        self.selector = QComboBox(self)
        self.selector.setFixedWidth(220)
        for kind, label in CONTROLLER_OPTIONS:
            self.selector.addItem(label, kind)
        self.selector.currentIndexChanged.connect(self._selection_changed)
        header.addWidget(self.selector)
        self.description = QLabel("左键添加/拖动编辑，右键删除；Velocity 对应音符力度")
        self.description.setStyleSheet("color: #9ca6b5; padding-left: 8px;")
        header.addWidget(self.description, 1)
        root.addLayout(header)
        self.canvas = ControllerCanvas(self)
        root.addWidget(self.canvas, 1)
        self._selection_changed(self.selector.currentIndex())

    def _selection_changed(self, index: int):
        self.current_kind = str(self.selector.itemData(index) or "velocity")
        self.current_label = str(self.selector.itemText(index))
        if self.current_kind == "velocity":
            self.description.setText("拖动力度节点调整对应音符；右键将力度恢复为 100")
        else:
            self.description.setText("左键空白处添加事件，拖动节点调整时间/数值，右键删除")
        self.canvas.drag = None
        self.canvas.update()

    def set_project(self, project):
        self.project = project
        self.canvas.drag = None
        self.canvas.update()

    def set_track(self, index: int):
        self.track_index = int(index)
        self.canvas.drag = None
        self.canvas.update()

    def set_view_state(self, scroll_offset: int, pixels_per_beat: float):
        self.scroll_offset = max(0, int(scroll_offset))
        self.pixels_per_beat = max(1.0, float(pixels_per_beat))
        self.canvas.update()

    def refresh(self):
        self.canvas.drag = None
        self.canvas.update()
