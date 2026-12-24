"""钢琴卷帘窗：网格、音符编辑、播放头、键盘和时间标尺。"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal, QRectF, QPoint, QPointF, QTimer, QEvent
from PyQt6.QtGui import QBrush, QColor, QPen, QPainter, QFont, QTransform, QPolygon, QPalette
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QGraphicsView,
                             QGraphicsScene, QGraphicsItem, QGraphicsRectItem, QGraphicsLineItem,
                             QGraphicsSimpleTextItem, QMenu, QInputDialog)

from midi_model import MidiProject, MidiNote
from commands import (AddNoteCommand, AddNotesCommand, DeleteNoteCommand, DeleteNotesCommand,
                      MoveNoteCommand, ResizeNoteCommand, VelocityCommand, VelocityNotesCommand, MoveNotesCommand)
from edit_states import (EditState, NoteMoveEditState, NoteResizeEditState,
                          NoteDrawEditState, SelectionEditState, PlayheadSeekEditState, NoteCopyMoveEditState)
from controller_lane import ControllerLaneWidget


# 钢琴卷帘完整支持 MIDI 规范中的 0–127 共 128 个音高。
MIN_PITCH = 0
MAX_PITCH = 127
ROW_HEIGHT = 14
KEYBOARD_WIDTH = 72
CURSOR_TOOL = "cursor"
PEN_TOOL = "pen"
# 兼容用户需求中的工具名称。
CursorTool = CURSOR_TOOL
PenTool = PEN_TOOL


def note_name(pitch: int) -> str:
    names = ["C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B"]
    return f"{names[pitch % 12]}{pitch // 12 - 1}"


class NoteItem(QGraphicsRectItem):
    """音符图元只负责显示和悬停提示；鼠标编辑统一由 Scene 的 EditState 接管。"""

    def __init__(self, scene_ref: "PianoRollScene", track_index: int, note: MidiNote, editable: bool = True):
        self.scene_ref = scene_ref
        self.track_index = track_index
        self.note_id = note.note_id
        width = scene_ref.duration_to_width(note.duration)
        # 音符图元的高度必须跟随当前垂直缩放行高；之前固定使用
        # ROW_HEIGHT，导致网格和绘制预览已缩放，但提交后的音符仍保持默认高度。
        note_height = max(1.0, float(scene_ref.row_height) - 1.0)
        super().__init__(0, 0, width, note_height)
        self.setPos(scene_ref.tick_to_x(note.start), scene_ref.pitch_to_y(note.pitch))
        track_color = QColor(getattr(scene_ref.project.tracks[track_index], "color", "#419bd7"))
        if not track_color.isValid():
            track_color = QColor("#419bd7")
        if editable:
            accent = QColor(scene_ref.display_preferences.get("active_note_color", "#419bd7"))
            if accent.isValid():
                color = QColor(
                    int(track_color.red() * 0.72 + accent.red() * 0.28),
                    int(track_color.green() * 0.72 + accent.green() * 0.28),
                    int(track_color.blue() * 0.72 + accent.blue() * 0.28),
                )
            else:
                color = QColor(track_color)
            color.setHsv(color.hue(), max(150, color.saturation()), min(245, color.value() + 20))
            self.setBrush(QBrush(color))
            outline = QColor(accent) if accent.isValid() else color.darker(155)
            self.setPen(QPen(outline, 1))
        else:
            # 非活动轨道把全局参考色与轨道颜色混合，仍保留轨道间的辨识度。
            inactive = QColor(scene_ref.display_preferences.get("inactive_note_color", "#58758a"))
            if inactive.isValid():
                color = QColor(
                    int(track_color.red() * 0.62 + inactive.red() * 0.38),
                    int(track_color.green() * 0.62 + inactive.green() * 0.38),
                    int(track_color.blue() * 0.62 + inactive.blue() * 0.38),
                    175,
                )
            else:
                color = QColor(track_color)
            h, sat, val, _alpha = color.getHsv()
            color.setHsv(h, max(35, int(sat * 0.72)), min(220, int(val * 0.92)), 175)
            self.setBrush(QBrush(color))
            self.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 245), 1))
        if scene_ref.display_preferences.get("show_note_names", True) and width >= 28 and note_height >= 11:
            label = QGraphicsSimpleTextItem(note_name(note.pitch), self)
            label.setBrush(QBrush(QColor("#f4f7fb" if editable else "#d7dce4")))
            font = QFont("Segoe UI", max(6, min(9, int(note_height) - 3)))
            label.setFont(font)
            label.setPos(3, max(0, (note_height - label.boundingRect().height()) / 2))
            label.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, editable)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        # 仅当前可编辑轨道需要悬停光标反馈；幽灵参考音符不注册 hover 事件。
        self.setAcceptHoverEvents(editable)
        self.setZValue(3)
        self.setData(0, note.note_id)

    def hoverMoveEvent(self, event):
        if self.rect().right() - event.pos().x() <= 8:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event):
        self.setCursor(Qt.CursorShape.ArrowCursor)
        super().hoverLeaveEvent(event)


class PianoRollScene(QGraphicsScene):
    """钢琴卷帘场景；所有左键交互都委托给当前 EditState。"""

    selectionInfoChanged = pyqtSignal(object)
    crossTrackNoteRequested = pyqtSignal(int, int)
    playheadSeekRequested = pyqtSignal(int)
    playheadSeekStarted = pyqtSignal()
    playheadSeekFinished = pyqtSignal()
    toolChanged = pyqtSignal(str)
    snapEnabledChanged = pyqtSignal(bool)

    def __init__(self, project: MidiProject, undo_stack, changed_callback, parent=None):
        super().__init__(parent)
        # 大量音符图元时使用 BSP 空间索引，加速视口命中测试和局部更新。
        self.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.BspTreeIndex)
        self.project = project
        self.undo_stack = undo_stack
        self.changed_callback = changed_callback
        self.track_index = 0
        self.pixels_per_beat = 96.0
        self.quantization = 120
        self.snap_enabled = True
        self.tool = CURSOR_TOOL
        self.row_height = ROW_HEIGHT
        self.grid_unit = 120
        self.default_note_length = 120
        self.snap_on_move = True
        self.alt_ripple_resize = True
        self.note_clipboard = []
        self.display_preferences = {
            "show_other_tracks": True, "show_note_names": True, "show_c_octave_lines": True,
            "show_grid": True, "show_bar_lines": True, "show_beat_lines": True,
            "show_subdivision_lines": True, "grid_opacity": 100,
            "active_note_color": "#419bd7", "background_color": "#1f2228", "playhead_color": "#f5504b",
            "crosshair_color": "#83c9e8", "crosshair_hide_on_leave": False,
        }
        self.playhead_tick = 0
        self.playhead_item: QGraphicsLineItem | None = None
        self._active_state: EditState | None = None
        # 十字定位线由 drawForeground 绘制，不创建 GraphicsItem，因而不会参与鼠标命中。
        self._crosshair_pos = QPointF(0.0, 0.0)
        self._crosshair_visible = False
        self._crosshair_mouse_pos = QPointF(0.0, 0.0)
        self._crosshair_has_mouse_pos = False
        self._crosshair_mouse_inside = False
        self._crosshair_focus_note_id: int | None = None
        self.selectionChanged.connect(self._emit_selection)
        self.setSceneRect(0, 0, 96 * 4 * 128, (MAX_PITCH - MIN_PITCH + 1) * ROW_HEIGHT)
        self.render_track()

    # ---------- 时间/音高与网格换算 ----------
    def tick_to_x(self, tick: float) -> float:
        return float(tick) / self.project.ticks_per_beat * self.pixels_per_beat

    def x_to_tick(self, x: float) -> float:
        return float(x) / max(1.0, self.pixels_per_beat) * self.project.ticks_per_beat

    def duration_to_width(self, duration: int) -> float:
        return max(6.0, self.tick_to_x(max(1, duration)))

    def pitch_to_y(self, pitch: int) -> float:
        pitch = max(MIN_PITCH, min(MAX_PITCH, int(pitch)))
        return (MAX_PITCH - pitch) * self.row_height

    def y_to_pitch(self, y: float) -> int:
        row = max(0, min(MAX_PITCH - MIN_PITCH, int(float(y) // self.row_height)))
        return max(MIN_PITCH, min(MAX_PITCH, MAX_PITCH - row))

    def snap_tick(self, tick: float) -> int:
        """网格吸附关闭时保留整数 tick；开启时吸附到量化单位。"""
        if not self.snap_enabled:
            return max(0, int(round(tick)))
        q = max(1, self.grid_unit)
        return max(0, int(round(float(tick) / q) * q))

    def set_quantization(self, ticks: int):
        """更新吸附单位，并立即重绘量化网格。"""
        self.quantization = max(1, int(ticks))
        self.grid_unit = self.quantization
        self.update()

    def set_snap_enabled(self, enabled: bool):
        self.snap_enabled = bool(enabled)
        self.snapEnabledChanged.emit(self.snap_enabled)

    def toggle_snap(self):
        self.set_snap_enabled(not self.snap_enabled)

    def set_tool(self, tool: str):
        tool = PEN_TOOL if str(tool).lower() in (PEN_TOOL, "2") else CURSOR_TOOL
        if self.tool != tool:
            self.tool = tool
            self.toolChanged.emit(tool)

    def set_project(self, project: MidiProject):
        self.project = project
        self.quantization = max(1, min(self.quantization, project.ticks_per_beat * 4))
        self.grid_unit = self.quantization
        self.render_track()

    def set_track(self, index: int):
        self.track_index = max(0, min(index, len(self.project.tracks) - 1)) if self.project.tracks else 0
        self.render_track()

    def set_zoom(self, pixels_per_beat: float):
        self.pixels_per_beat = max(24.0, min(360.0, float(pixels_per_beat)))
        self.render_track()

    def set_vertical_zoom(self, row_height: float):
        new_height = max(8, min(30, int(round(row_height))))
        if new_height == self.row_height:
            return
        self.row_height = new_height
        self.render_track()

    def copy_selected_notes(self):
        notes = [self.project.find_note(self.track_index, item.note_id)
                 for item in self.selected_note_items()]
        notes = [n for n in notes if n is not None]
        if not notes:
            return False
        min_start = min(n.start for n in notes)
        self.note_clipboard = [
            (n.start - min_start, n.pitch, n.duration, n.velocity,
             getattr(n, "channel", None), getattr(n, "release_velocity", 0))
            for n in sorted(notes, key=lambda n: (n.start, n.pitch, n.note_id))
        ]
        return True

    def paste_notes(self, at_tick=None, duplicate=False):
        if not self.note_clipboard or not (0 <= self.track_index < len(self.project.tracks)):
            return False
        offset = self.playhead_tick if at_tick is None else max(0, int(at_tick))
        if self.snap_enabled:
            offset = self.snap_tick(offset)
        notes = []
        for entry in self.note_clipboard:
            if len(entry) >= 6:
                rel_start, pitch, duration, velocity, channel, release_velocity = entry[:6]
            elif len(entry) >= 5:
                rel_start, pitch, duration, velocity, channel = entry[:5]
                release_velocity = 0
            else:
                rel_start, pitch, duration, velocity = entry
                channel = None
                release_velocity = 0
            notes.append(self.project.create_note(
                offset + rel_start, duration, pitch, velocity,
                channel=channel, release_velocity=release_velocity))
        self.undo_stack.push(AddNotesCommand(
            self.project, self.track_index, notes, self.changed_callback,
            "快速复制音符" if duplicate else "粘贴音符"))
        pasted_ids = {n.note_id for n in notes}
        QTimer.singleShot(0, lambda ids=pasted_ids: self._select_note_ids(ids))
        return True

    def _select_note_ids(self, note_ids):
        ids = set(note_ids)
        for item in self.note_items():
            if item.track_index == self.track_index:
                item.setSelected(item.note_id in ids)
        self._emit_selection()

    def duplicate_selected_notes(self):
        selected = [self.project.find_note(self.track_index, item.note_id)
                    for item in self.selected_note_items()]
        selected = [n for n in selected if n is not None]
        if not selected:
            return False
        self.copy_selected_notes()
        start = min(n.start for n in selected)
        end = max(n.end for n in selected)
        return self.paste_notes(at_tick=start + max(self.grid_unit, end - start), duplicate=True)

    def delete_selected_notes(self):
        notes = [self.project.find_note(self.track_index, item.note_id)
                 for item in self.selected_note_items()]
        notes = [n for n in notes if n is not None]
        if notes:
            self.undo_stack.push(DeleteNotesCommand(
                self.project, self.track_index, notes, self.changed_callback))
            return len(notes)
        return 0

    def select_all_notes(self):
        for item in self.note_items():
            if item.track_index == self.track_index:
                item.setSelected(True)
        self._emit_selection()

    def set_selected_velocity(self, velocity: int):
        items = self.selected_note_items()
        if not items:
            return False
        old = {}
        new = {}
        for item in items:
            note = self.project.find_note(self.track_index, item.note_id)
            if note is not None:
                old[note.note_id] = note.velocity
                new[note.note_id] = max(1, min(127, int(velocity)))
        if old and old != new:
            self.undo_stack.push(VelocityNotesCommand(
                self.project, self.track_index, old, new, self.changed_callback))
            return True
        return False

    # ---------- 场景图元辅助 ----------
    def note_items(self) -> list[NoteItem]:
        return [item for item in self.items() if isinstance(item, NoteItem)]

    def selected_note_items(self) -> list[NoteItem]:
        return [item for item in self.selectedItems() if isinstance(item, NoteItem)
                and item.track_index == self.track_index]

    def note_item_by_id(self, note_id: int) -> NoteItem | None:
        return next((item for item in self.note_items()
                     if item.track_index == self.track_index and item.note_id == note_id), None)

    def apply_display_preferences(self, preferences: dict):
        """应用网格、音名、八度参考线、背景、跨轨道显示及定位线选项。"""
        self.display_preferences.update(preferences)
        self.render_track()
        self._update_crosshair()
        self.update()

    def set_mouse_position(self, scene_pos: QPointF):
        """更新鼠标定位；有选中音符时仍以选中音符为十字线锚点。"""
        bounds = self.sceneRect()
        self._crosshair_mouse_pos = QPointF(
            max(bounds.left(), min(bounds.right(), float(scene_pos.x()))),
            max(bounds.top(), min(bounds.bottom(), float(scene_pos.y()))),
        )
        self._crosshair_has_mouse_pos = True
        self._crosshair_mouse_inside = True
        self._update_crosshair()

    def set_mouse_inside(self, inside: bool):
        self._crosshair_mouse_inside = bool(inside)
        self._update_crosshair()

    def set_crosshair_hide_on_leave(self, enabled: bool):
        self.display_preferences["crosshair_hide_on_leave"] = bool(enabled)
        self._update_crosshair()

    def _update_crosshair(self):
        """无选中音符时跟随鼠标；有选中音符时锚定其起点和音高中心。"""
        selected = self.selected_note_items()
        focus_item = next((item for item in selected
                           if item.note_id == self._crosshair_focus_note_id), None)
        if focus_item is None and selected:
            focus_item = min(selected, key=lambda item: (
                item.sceneBoundingRect().left(), item.sceneBoundingRect().center().y(), item.note_id))
            self._crosshair_focus_note_id = focus_item.note_id

        hide_on_leave = bool(self.display_preferences.get("crosshair_hide_on_leave", False))
        if focus_item is not None:
            rect = focus_item.sceneBoundingRect()
            self._crosshair_pos = QPointF(rect.left(), rect.center().y())
            self._crosshair_visible = self._crosshair_mouse_inside or not hide_on_leave
        elif self._crosshair_has_mouse_pos:
            self._crosshair_pos = QPointF(self._crosshair_mouse_pos)
            self._crosshair_visible = self._crosshair_mouse_inside or not hide_on_leave
        else:
            self._crosshair_visible = False
        self.update()


    def render_track(self):
        """重绘轨道，但保留播放头位置、多选状态和十字线焦点音符。"""
        selected_ids = {item.note_id for item in self.selected_note_items()}
        focused_note_id = self._crosshair_focus_note_id
        self.clear()
        self.playhead_item = None
        beats_per_bar = self.project.numerator * (4 / self.project.denominator)
        minimum_width = self.pixels_per_beat * beats_per_bar * 128
        content_width = (self.project.length_ticks() / self.project.ticks_per_beat + beats_per_bar * 4) * self.pixels_per_beat
        width = max(minimum_width, content_width)
        height = (MAX_PITCH - MIN_PITCH + 1) * self.row_height
        self.setSceneRect(0, 0, width, height)

        # 当前轨道可编辑，其他轨道作为半透明参照层显示。
        for track_index, track in enumerate(self.project.tracks):
            if track_index == self.track_index:
                for note in track.notes:
                    item = NoteItem(self, track_index, note)
                    self.addItem(item)
                    if note.note_id in selected_ids:
                        item.setSelected(True)
            elif self.display_preferences.get("show_other_tracks", True):
                for note in track.notes:
                    ghost = NoteItem(self, track_index, note, editable=False)
                    ghost.setZValue(2)
                    self.addItem(ghost)

        # 播放头在音符图元上方；其命中由 Scene 按 x 坐标检测，便于整条线拖动。
        self.playhead_item = self.addLine(0, 0, 0, height, QPen(QColor(self.display_preferences.get("playhead_color", "#f5504b")), 2))
        self.playhead_item.setZValue(10000)
        self.playhead_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.set_playhead(self.playhead_tick)
        selected_now = {item.note_id for item in self.selected_note_items()}
        self._crosshair_focus_note_id = (
            focused_note_id if focused_note_id in selected_now else None
        )
        self._update_crosshair()

    def set_playhead(self, tick: int):
        self.playhead_tick = max(0, int(tick))
        if self.playhead_item is None:
            return
        x = self.tick_to_x(self.playhead_tick)
        self.playhead_item.setLine(x, 0, x, self.sceneRect().height())
        self.playhead_item.setZValue(10000)

    def selected_note(self):
        items = self.selected_note_items()
        if not items:
            return None
        return self.project.find_note(items[0].track_index, items[0].note_id)

    def _emit_selection(self):
        selected = self.selected_note_items()
        selected_ids = {item.note_id for item in selected}
        if self._crosshair_focus_note_id not in selected_ids:
            self._crosshair_focus_note_id = None
        self._update_crosshair()
        self.selectionInfoChanged.emit(self.selected_note())

    def nudge_selected_notes(self, semitones: int):
        """方向键移动当前选中音符；Ctrl 修饰由 View 转换为 ±12 半音。"""
        items = self.selected_note_items()
        if not items:
            return
        old_values, new_values = {}, {}
        for item in items:
            note = self.project.find_note(self.track_index, item.note_id)
            if note is None:
                continue
            new_pitch = max(0, min(127, note.pitch + int(semitones)))
            old_values[note.note_id] = (note.start, note.pitch)
            new_values[note.note_id] = (note.start, new_pitch)
        if new_values and new_values != old_values:
            self.undo_stack.push(MoveNotesCommand(self.project, self.track_index,
                                                  old_values, new_values, self.changed_callback))

    # ---------- 鼠标事件：统一委托给 EditState ----------
    def mousePressEvent(self, event):
        pos = event.scenePos()
        self.set_mouse_position(pos)
        button = event.button()

        if button == Qt.MouseButton.RightButton:
            item = self.itemAt(pos, QTransform())
            if isinstance(item, NoteItem):
                self._show_note_context_menu(item, event.screenPos())
                event.accept()
                return
            super().mousePressEvent(event)
            return

        if button != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        # 先检测播放头，再检测音符。播放头纵贯整张卷帘且处于最高图层。
        playhead_x = self.tick_to_x(self.playhead_tick)
        if abs(pos.x() - playhead_x) <= 6.0:
            self._start_state(PlayheadSeekEditState(self), pos, event)
            return

        item = self.itemAt(pos, QTransform())
        modifiers = event.modifiers()
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        if isinstance(item, NoteItem) and item.track_index != self.track_index and ctrl:
            # Ctrl+点击非活动轨道音符：通知主窗口同步轨道面板，再在新轨道中选中该音符。
            target_track, target_note = item.track_index, item.note_id
            self.crossTrackNoteRequested.emit(target_track, target_note)
            self.set_track(target_track)
            self._crosshair_focus_note_id = target_note
            item = self.note_item_by_id(target_note)
            if item is not None:
                item.setSelected(True)
                self._emit_selection()
            event.accept()
            return

        if isinstance(item, NoteItem) and item.track_index == self.track_index:
            # Alt+拖动音符主体用于复制；Alt+拖动右边缘仍保留原有的连锁缩放行为。
            local_pos = item.mapFromScene(pos)
            on_right_edge = item.rect().right() - local_pos.x() <= 8.0
            if (modifiers & Qt.KeyboardModifier.AltModifier) and not on_right_edge:
                if not item.isSelected():
                    self.clearSelection()
                    item.setSelected(True)
                self._crosshair_focus_note_id = item.note_id
                self._update_crosshair()
                self._start_state(NoteCopyMoveEditState(self, item), pos, event)
                return
            ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            if ctrl and item.isSelected():
                self._crosshair_focus_note_id = None
                item.setSelected(False)
                event.accept()
                return
            if not item.isSelected():
                if not ctrl:
                    self.clearSelection()
                item.setSelected(True)
            self._crosshair_focus_note_id = item.note_id
            self._update_crosshair()

            if on_right_edge:
                state = NoteResizeEditState(
                    self, item,
                    ripple=(bool(modifiers & Qt.KeyboardModifier.AltModifier)
                            and bool(self.alt_ripple_resize))
                )
            else:
                state = NoteMoveEditState(self, item)
            self._start_state(state, pos, event)
            return

        if not (0 <= self.track_index < len(self.project.tracks)):
            event.ignore()
            return
        if self.tool == PEN_TOOL:
            self._start_state(NoteDrawEditState(self), pos, event)
        else:
            additive = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self._start_state(SelectionEditState(self, additive=additive), pos, event)

    def _start_state(self, state: EditState, pos, event):
        self._active_state = state
        state.begin(pos, event)
        event.accept()

    def mouseMoveEvent(self, event):
        if self._active_state is not None:
            self._active_state.update(event.scenePos(), event)
            self._update_crosshair()
            event.accept()
            return
        self.set_mouse_position(event.scenePos())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._active_state is not None and event.button() == Qt.MouseButton.LeftButton:
            state = self._active_state
            self._active_state = None
            state.end(event.scenePos(), event)
            self._update_crosshair()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _show_note_context_menu(self, item: NoteItem, screen_pos):
        note = self.project.find_note(item.track_index, item.note_id)
        if note is None:
            return
        menu = QMenu()
        delete_action = menu.addAction("删除音符")
        velocity_action = menu.addAction("设置力度…")
        chosen = menu.exec(screen_pos)
        if chosen == delete_action:
            selected = self.selected_note_items() if item.isSelected() else []
            notes = [self.project.find_note(self.track_index, selected_item.note_id)
                     for selected_item in selected]
            notes = [selected_note for selected_note in notes if selected_note is not None]
            if len(notes) > 1:
                self.undo_stack.push(DeleteNotesCommand(
                    self.project, self.track_index, notes, self.changed_callback))
            else:
                self.undo_stack.push(DeleteNoteCommand(
                    self.project, item.track_index, note, self.changed_callback))
        elif chosen == velocity_action:
            value, ok = QInputDialog.getInt(None, "设置力度", "Velocity（1–127）：",
                                            note.velocity, 1, 127)
            if ok and value != note.velocity:
                self.undo_stack.push(VelocityCommand(
                    self.project, item.track_index, note.note_id,
                    note.velocity, value, self.changed_callback
                ))

    def drawBackground(self, painter: QPainter, rect: QRectF):
        """绘制 OpenUtau 风格底网格：音高底色、量化线、拍线和小节线。

        QGraphicsScene 的背景绘制发生在普通音符图元之前，因此网格不会覆盖音符。
        所有时间线均按 MIDI tick 计算，缩放时会自动跟随 pixels_per_beat。
        """
        painter.save()
        bg = QColor(self.display_preferences.get("background_color", "#1f2228"))
        painter.fillRect(rect, bg)
        if not self.display_preferences.get("show_grid", True):
            painter.restore()
            return

        row_h = self.row_height
        top = max(0, int(rect.top() // row_h) * row_h)
        bottom = min((MAX_PITCH - MIN_PITCH + 1) * row_h,
                     int(rect.bottom() // row_h + 1) * row_h)

        # 网格透明度只影响音高底色和参考线，不改变音符本身的不透明度。
        show_c_lines = self.display_preferences.get("show_c_octave_lines", True)
        grid_alpha = max(0, min(255, int(255 * max(0, min(100, int(
            self.display_preferences.get("grid_opacity", 100)))) / 100)))
        for y in range(top, bottom, row_h):
            row = int(y // row_h)
            pitch = MAX_PITCH - row
            if pitch % 12 == 0 and show_c_lines:
                fill = QColor(49, 57, 68, grid_alpha)
            elif pitch % 12 in (1, 3, 6, 8, 10):
                fill = QColor(35, 38, 44, grid_alpha)
            else:
                fill = QColor(43, 47, 54, grid_alpha)
            painter.fillRect(QRectF(rect.left(), y, rect.width(), row_h), fill)
            painter.setPen(QPen(QColor(66, 72, 82, grid_alpha), 0.7))
            painter.drawLine(QPoint(int(rect.left()), y), QPoint(int(rect.right()), y))
            if pitch % 12 == 0 and show_c_lines:
                painter.setPen(QPen(QColor(91, 105, 122, grid_alpha), 1.1))
                painter.drawLine(QPoint(int(rect.left()), y), QPoint(int(rect.right()), y))

        tpb = max(1, int(self.project.ticks_per_beat))
        ppb = max(1.0, self.pixels_per_beat)
        ticks_per_pixel = tpb / ppb
        left_tick = max(0, int(self.x_to_tick(rect.left())))
        right_tick = max(left_tick, int(self.x_to_tick(rect.right())))
        meter_ticks = list(self.project.iter_meter_ticks(left_tick, right_tick))
        meter_tick_set = {tick for tick, _is_bar, _bar, _beat in meter_ticks}

        # 量化细分线：仅跳过真正的拍点，不依赖一个固定的全局拍号。
        q = max(1, int(self.quantization))
        q_px = q / ticks_per_pixel
        if q_px >= 5.0 and self.display_preferences.get("show_subdivision_lines", True):
            first_q = left_tick // q
            last_q = right_tick // q + 1
            for qi in range(first_q, last_q + 1):
                tick = qi * q
                if tick in meter_tick_set:
                    continue
                x = self.tick_to_x(tick)
                if rect.left() - 1 <= x <= rect.right() + 1:
                    painter.setPen(QPen(QColor(54, 60, 69, grid_alpha), 0.6))
                    painter.drawLine(QPoint(int(round(x)), int(rect.top())),
                                     QPoint(int(round(x)), int(rect.bottom())))

        for tick, is_bar, _bar_number, _beat_number in meter_ticks:
            x = self.tick_to_x(tick)
            if x < rect.left() - 1 or x > rect.right() + 1:
                continue
            if is_bar and not self.display_preferences.get("show_bar_lines", True):
                continue
            if not is_bar and not self.display_preferences.get("show_beat_lines", True):
                continue
            color, width = ((QColor(139, 151, 168, grid_alpha), 1.5) if is_bar
                            else (QColor(91, 101, 116, grid_alpha), 0.9))
            painter.setPen(QPen(color, width))
            painter.drawLine(QPoint(int(round(x)), int(rect.top())),
                             QPoint(int(round(x)), int(rect.bottom())))

        painter.restore()


    def drawForeground(self, painter: QPainter, rect: QRectF):
        """在所有音符与播放头上方绘制不参与鼠标命中的细十字定位线。"""
        super().drawForeground(painter, rect)
        if not self._crosshair_visible:
            return
        bounds = self.sceneRect()
        x, y = self._crosshair_pos.x(), self._crosshair_pos.y()
        color = QColor(self.display_preferences.get("crosshair_color", "#83c9e8"))
        if not color.isValid():
            color = QColor("#83c9e8")
        color.setAlpha(205)
        pen = QPen(color, 0, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.save()
        painter.setPen(pen)
        if bounds.left() <= x <= bounds.right():
            painter.drawLine(QPointF(x, bounds.top()), QPointF(x, bounds.bottom()))
        if bounds.top() <= y <= bounds.bottom():
            painter.drawLine(QPointF(bounds.left(), y), QPointF(bounds.right(), y))
        painter.restore()


class PianoRollView(QGraphicsView):
    """卷帘视图：Ctrl+滚轮按鼠标所在位置缩放，并处理编辑快捷键。"""

    zoomRequested = pyqtSignal(float, QPoint)
    verticalZoomRequested = pyqtSignal(float, QPoint)
    transportToggleRequested = pyqtSignal()
    userScrolled = pyqtSignal()

    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        # 钢琴卷帘包含大量规则矩形；关闭几何抗锯齿可降低大工程绘制成本，文字仍保持抗锯齿。
        self.setRenderHints(QPainter.RenderHint.TextAntialiasing)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # 钢琴卷帘有播放头、网格和缩放变换；使用完整视口刷新避免局部刷新残影。
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheNone)
        # 让 QGraphicsScene.drawBackground() 负责绘制钢琴卷帘网格；
        # 不设置不透明的 View 背景笔刷，避免场景底网格被纯色背景遮蔽。
        self.setBackgroundBrush(QBrush(Qt.BrushStyle.NoBrush))
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self._crosshair_viewport_pos = QPoint(0, 0)
        self._crosshair_has_viewport_pos = False
        self._crosshair_mouse_inside = False
        self.horizontalScrollBar().valueChanged.connect(self._refresh_crosshair_from_viewport)
        self.verticalScrollBar().valueChanged.connect(self._refresh_crosshair_from_viewport)

    def _refresh_crosshair_from_viewport(self, *_):
        """视图滚动时保持十字线落在鼠标的屏幕位置，而非旧场景坐标。"""
        if not self._crosshair_mouse_inside or not self._crosshair_has_viewport_pos:
            return
        scene = self.scene()
        if isinstance(scene, PianoRollScene):
            scene.set_mouse_position(self.mapToScene(self._crosshair_viewport_pos))

    def viewportEvent(self, event):
        # 在 viewport 层跟踪鼠标，确保悬停事件不论落在音符上还是网格空白处都能更新定位线。
        result = super().viewportEvent(event)
        scene = self.scene()
        if isinstance(scene, PianoRollScene):
            event_type = event.type()
            if event_type in (QEvent.Type.MouseMove, QEvent.Type.Wheel):
                self._crosshair_viewport_pos = event.position().toPoint()
                self._crosshair_has_viewport_pos = True
                self._crosshair_mouse_inside = True
                scene.set_mouse_position(self.mapToScene(self._crosshair_viewport_pos))
            elif event_type == QEvent.Type.Enter:
                # Enter 通知不保证携带坐标；复用上次记录的 viewport 位置即可。
                self._crosshair_mouse_inside = True
                self._refresh_crosshair_from_viewport()
                scene.set_mouse_inside(True)
            elif event_type == QEvent.Type.Leave:
                self._crosshair_mouse_inside = False
                scene.set_mouse_inside(False)
        return result

    def wheelEvent(self, event):
        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier and modifiers & Qt.KeyboardModifier.ShiftModifier:
            factor = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
            self.verticalZoomRequested.emit(factor, event.position().toPoint())
            event.accept()
        elif modifiers & Qt.KeyboardModifier.ControlModifier:
            factor = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
            self.zoomRequested.emit(factor, event.position().toPoint())
            event.accept()
        else:
            # 只有水平滚动才暂停播放头跟随；普通滚轮上下滚动只改变音高范围。
            delta = event.angleDelta()
            horizontal_gesture = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier) or delta.x() != 0
            if horizontal_gesture:
                self.userScrolled.emit()
            super().wheelEvent(event)

    def keyPressEvent(self, event):
        scene: PianoRollScene = self.scene()
        key = event.key()
        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_A:
                scene.select_all_notes(); event.accept(); return
            if key == Qt.Key.Key_C:
                scene.copy_selected_notes(); event.accept(); return
            if key == Qt.Key.Key_X:
                if scene.copy_selected_notes(): scene.delete_selected_notes()
                event.accept(); return
            if key == Qt.Key.Key_V:
                scene.paste_notes(); event.accept(); return
            if key == Qt.Key.Key_D:
                scene.duplicate_selected_notes(); event.accept(); return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = 12 if modifiers & Qt.KeyboardModifier.ControlModifier else 1
            if key == Qt.Key.Key_Down:
                step = -step
            scene.nudge_selected_notes(step)
            event.accept()
            return
        super().keyPressEvent(event)


class RulerWidget(QWidget):
    """带 Tempo Map 直接编辑能力的时间标尺。顶部 14px 为速度事件编辑区。"""
    seekRequested = pyqtSignal(int)
    tempoEditStarted = pyqtSignal()
    tempoEditFinished = pyqtSignal(bool)

    def __init__(self, project: MidiProject, parent=None):
        super().__init__(parent)
        self.project = project
        self.scroll_value = 0
        self.pixels_per_beat = 96.0
        self.playhead_tick = 0
        self._dragging = False
        self._tempo_drag_tick = None
        self._tempo_drag_value = None
        self._tempo_drag_changed = False
        self.snap_enabled = True
        self.snap_ticks = max(1, int(project.ticks_per_beat // 4))
        self.setFixedHeight(42)
        self.setMouseTracking(True)
        self.setToolTip("顶部紫色标记：拖动可移动速度事件；双击可修改 BPM；右键可编辑或删除。顶部空白处单击可添加速度事件。")

    def set_view_state(self, scroll_value: int, pixels_per_beat: float):
        self.scroll_value = scroll_value
        self.pixels_per_beat = pixels_per_beat
        self.update()

    def set_project(self, project: MidiProject):
        self.project = project
        self.update()

    def set_playhead(self, tick: int):
        self.playhead_tick = max(0, int(tick))
        self.update()

    def set_snap_settings(self, enabled: bool, ticks: int):
        self.snap_enabled = bool(enabled)
        self.snap_ticks = max(1, int(ticks))

    def _tick_at(self, x: float) -> int:
        scene_x = max(0.0, float(x) + self.scroll_value)
        raw_tick = scene_x / max(1.0, self.pixels_per_beat) * self.project.ticks_per_beat
        if self.snap_enabled:
            raw_tick = round(raw_tick / self.snap_ticks) * self.snap_ticks
        return max(0, int(round(raw_tick)))

    def _tempo_event_at(self, x: float, tolerance: float = 9.0):
        tpb = max(1, int(self.project.ticks_per_beat))
        candidates = []
        for tick, tempo_us in self.project.tempo_changes:
            marker_x = tick / tpb * self.pixels_per_beat - self.scroll_value
            distance = abs(marker_x - float(x))
            if distance <= tolerance:
                candidates.append((distance, int(tick), int(tempo_us)))
        if not candidates:
            return None
        _, tick, tempo_us = min(candidates, key=lambda item: item[0])
        return tick, tempo_us

    def _ask_bpm(self, title: str, initial: float):
        return QInputDialog.getDouble(self, title, "速度（BPM）：", float(initial), 1.0, 1000.0, 2)

    def _add_tempo_at(self, x: float):
        tick = self._tick_at(x)
        initial = 60_000_000 / max(1, self.project.tempo_at_tick(tick))
        self.tempoEditStarted.emit()
        bpm, ok = self._ask_bpm("添加速度事件", initial)
        if ok:
            self.project.set_tempo_at_tick(tick, bpm)
            self.update()
        self.tempoEditFinished.emit(bool(ok))

    def _edit_tempo(self, tick: int, tempo_us: int):
        self.tempoEditStarted.emit()
        bpm, ok = self._ask_bpm("编辑速度事件", 60_000_000 / max(1, tempo_us))
        if ok:
            self.project.set_tempo_at_tick(tick, bpm)
            self.update()
        self.tempoEditFinished.emit(bool(ok))

    def _seek_at(self, x: float):
        scene_x = max(0.0, float(x) + self.scroll_value)
        tick = int(round(scene_x / max(1.0, self.pixels_per_beat) * self.project.ticks_per_beat))
        self.playhead_tick = tick
        self.seekRequested.emit(tick)
        self.update()

    def mousePressEvent(self, event):
        pos = event.position()
        if event.button() == Qt.MouseButton.RightButton:
            if pos.y() <= 14:
                found = self._tempo_event_at(pos.x())
                menu = QMenu(self)
                if found:
                    tick, tempo_us = found
                    edit_action = menu.addAction("编辑速度（BPM）…")
                    delete_action = menu.addAction("删除速度事件")
                    delete_action.setEnabled(tick != 0)
                    chosen = menu.exec(event.globalPosition().toPoint())
                    if chosen is not None:
                        self.tempoEditStarted.emit()
                        if chosen == edit_action:
                            bpm, ok = self._ask_bpm("编辑速度事件", 60_000_000 / max(1, tempo_us))
                            if ok:
                                self.project.set_tempo_at_tick(tick, bpm)
                                self.update()
                        elif chosen == delete_action and tick != 0:
                            self.project.tempo_changes = [(t, us) for t, us in self.project.tempo_changes if t != tick]
                            self.update()
                        else:
                            ok = False
                        self.tempoEditFinished.emit(bool(ok) if chosen == edit_action else chosen == delete_action)
                else:
                    add_action = menu.addAction("在此处添加速度事件…")
                    chosen = menu.exec(event.globalPosition().toPoint())
                    if chosen == add_action:
                        self._add_tempo_at(pos.x())
                event.accept()
                return
        if event.button() == Qt.MouseButton.LeftButton:
            if pos.y() <= 14:
                found = self._tempo_event_at(pos.x())
                if found:
                    tick, tempo_us = found
                    self.tempoEditStarted.emit()
                    self._tempo_drag_tick = tick
                    self._tempo_drag_value = tempo_us
                    self._tempo_drag_changed = False
                    event.accept()
                    return
                self._add_tempo_at(pos.x())
                event.accept()
                return
            self._dragging = True
            self._seek_at(pos.x())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        pos = event.position()
        if event.button() == Qt.MouseButton.LeftButton and pos.y() <= 14:
            found = self._tempo_event_at(pos.x())
            if found:
                self._edit_tempo(found[0], found[1])
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        if self._tempo_drag_tick is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            old_tick = int(self._tempo_drag_tick)
            if old_tick == 0:
                return
            new_tick = self._tick_at(event.position().x())
            occupied = {int(t) for t, _ in self.project.tempo_changes if int(t) != old_tick}
            if new_tick in occupied:
                return
            if new_tick != old_tick:
                self.project.tempo_changes = [(t, us) for t, us in self.project.tempo_changes if int(t) != old_tick]
                self.project.tempo_changes.append((new_tick, int(self._tempo_drag_value)))
                self.project.tempo_changes.sort(key=lambda item: item[0])
                self._tempo_drag_tick = new_tick
                self._tempo_drag_changed = True
                self.update()
            event.accept()
            return
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            self._seek_at(event.position().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._tempo_drag_tick is not None:
            changed = self._tempo_drag_changed
            self._tempo_drag_tick = None
            self._tempo_drag_value = None
            self._tempo_drag_changed = False
            self.tempoEditFinished.emit(changed)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._seek_at(event.position().x())
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(27, 29, 34))
        ppb = self.pixels_per_beat
        left = self.scroll_value
        painter.setFont(QFont("Arial", 8))
        # 直尺刻度按每个拍号区段独立绘制；拍号变化点会重新开始小节计数。
        tpb = max(1, int(self.project.ticks_per_beat))
        left_tick = max(0, int(left / max(1.0, ppb) * tpb))
        right_tick = max(left_tick, int((left + self.width()) / max(1.0, ppb) * tpb))
        meter_beats = list(self.project.iter_meter_ticks(left_tick, right_tick))
        for beat_tick, is_bar, bar_number, beat_number in meter_beats:
            beat_px = (self.project.beat_ticks_at_tick(beat_tick) / tpb) * ppb
            if beat_px >= 280:
                subdivisions = 8
            elif beat_px >= 100:
                subdivisions = 4
            elif beat_px >= 52:
                subdivisions = 2
            elif beat_px >= 26:
                subdivisions = 2
            else:
                subdivisions = 1
            sub_ticks = max(1.0, self.project.beat_ticks_at_tick(beat_tick) / subdivisions)
            step_px = beat_px / subdivisions
            for sub_index in range(subdivisions):
                tick = int(round(beat_tick + sub_index * sub_ticks))
                x = tick / tpb * ppb - left
                if x < -1 or x > self.width() + 1:
                    continue
                is_subdivision = sub_index > 0
                is_beat = sub_index == 0
                if is_bar and is_beat:
                    color, y0, y1 = QColor(170, 175, 185), 15, 39
                elif is_beat:
                    color, y0, y1 = QColor(125, 135, 150), 23, 39
                else:
                    color, y0, y1 = QColor(75, 83, 96), 31 if subdivisions >= 4 else 27, 39
                painter.setPen(QPen(color, 1 if is_beat else 0.7))
                painter.drawLine(int(round(x)), y0, int(round(x)), y1)
                if step_px >= 18 and is_subdivision:
                    label = f"{beat_number}.{sub_index}"
                    if x + 28 < self.width():
                        painter.setPen(QColor(125, 133, 145))
                        painter.drawText(int(x + 3), 29, label)
                if is_beat and x + 24 < self.width():
                    painter.setPen(QColor(190, 196, 205))
                    painter.drawText(int(x + 3), 13, str(beat_number))
                if is_bar and is_beat:
                    painter.setPen(QColor(220, 224, 232))
                    painter.drawText(int(x + 3), 11, f"{bar_number}小节")
        painter.setPen(QPen(QColor(75, 79, 87), 1))
        painter.drawLine(0, 40, self.width(), 40)

        # Tempo Map 事件标记：紫色竖线和 BPM 标签，位置与音符时间轴一致。
        for tempo_tick, tempo_us in self.project.tempo_changes:
            x = tempo_tick / tpb * ppb - left
            if -2 <= x <= self.width() + 2:
                bpm = 60_000_000 / max(1, tempo_us)
                painter.setPen(QPen(QColor(190, 125, 245), 1.4))
                painter.drawLine(int(round(x)), 14, int(round(x)), 40)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(190, 125, 245))
                painter.drawPolygon(QPolygon([QPoint(int(x - 5), 7),
                                             QPoint(int(x + 5), 7),
                                             QPoint(int(x), 14)]))
                painter.setPen(QColor(215, 175, 255))
                painter.drawText(int(x + 3), 24, f"♩{bpm:.0f}")

        # 标尺播放头：顶部红色三角 + 短竖线，与卷帘中的红色播放头同步。
        head_x = self.playhead_tick / max(1, self.project.ticks_per_beat) * ppb - left
        if -8 <= head_x <= self.width() + 8:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(245, 80, 75))
            painter.drawPolygon(QPolygon([QPoint(int(head_x - 6), 0),
                                         QPoint(int(head_x + 6), 0),
                                         QPoint(int(head_x), 7)]))
            painter.setPen(QPen(QColor(245, 80, 75), 1))
            painter.drawLine(int(head_x), 7, int(head_x), 40)


class KeyboardWidget(QWidget):
    """固定在左侧的钢琴键盘；支持点击试听、短暂高亮并随垂直滚动/缩放同步。"""
    notePressed = pyqtSignal(int)
    noteReleased = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(KEYBOARD_WIDTH)
        self.scroll_value = 0
        self.row_height = ROW_HEIGHT
        self.active_pitch = None
        self.show_note_names = True
        self._highlight_timer = QTimer(self)
        self._highlight_timer.setSingleShot(True)
        self._highlight_timer.timeout.connect(self._clear_highlight)
        self.setMinimumHeight(200)
        self.setMouseTracking(True)
        self.setToolTip("点击琴键试听音高；按住时持续发声，松开停止。")

    def set_scroll_value(self, value: int):
        self.scroll_value = value
        self.update()

    def set_row_height(self, value: int):
        self.row_height = max(8, int(value))
        self.update()

    def set_show_note_names(self, enabled: bool):
        self.show_note_names = bool(enabled)
        self.update()

    def pitch_at(self, y: int):
        row = int((y + self.scroll_value) // max(1, self.row_height))
        return max(0, min(127, 127 - row))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pitch = self.pitch_at(int(event.position().y()))
            self._highlight_timer.stop()
            self.active_pitch = pitch
            self.update()
            self.notePressed.emit(pitch)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.active_pitch is not None:
            pitch = self.active_pitch
            self.noteReleased.emit(pitch)
            self._highlight_timer.start(160)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _clear_highlight(self):
        self.active_pitch = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(25, 27, 31))
        row_h = max(1, self.row_height)
        first_row = max(0, int(self.scroll_value // row_h))
        last_row = min(128, int((self.scroll_value + self.height()) // row_h) + 2)
        for row in range(first_row, last_row):
            pitch = 127 - row
            y = row * row_h - self.scroll_value
            black = pitch % 12 in (1, 3, 6, 8, 10)
            key_width = 43 if black else KEYBOARD_WIDTH - 2
            if pitch == self.active_pitch:
                color = QColor(75, 170, 230) if not black else QColor(35, 115, 175)
            else:
                color = QColor(48, 51, 58) if black else QColor(224, 226, 230)
            painter.fillRect(1, y, key_width, row_h - 1, color)
            painter.setPen(QPen(QColor(105, 108, 115), 0.6))
            painter.drawRect(1, y, key_width, row_h - 1)
            if self.show_note_names and pitch % 12 == 0 and row_h >= 10:
                painter.setPen(QColor(20, 22, 25) if not black else QColor(245, 245, 245))
                painter.setFont(QFont("Arial", max(6, min(8, row_h - 3))))
                painter.drawText(46, y + max(8, row_h - 3), note_name(pitch))


class PianoRollWidget(QWidget):
    """钢琴卷帘整体控件：标尺、键盘、滚动视图和编辑/播放信号。"""

    noteSelectionChanged = pyqtSignal(object)
    keyboardPreviewPressed = pyqtSignal(int)
    keyboardPreviewReleased = pyqtSignal(int)
    playheadSeekRequested = pyqtSignal(int)
    transportToggleRequested = pyqtSignal()
    toolChanged = pyqtSignal(str)
    snapEnabledChanged = pyqtSignal(bool)
    crossTrackNoteRequested = pyqtSignal(int, int)
    tempoEditStarted = pyqtSignal()
    tempoEditFinished = pyqtSignal(bool)

    def __init__(self, project: MidiProject, undo_stack, changed_callback, parent=None):
        super().__init__(parent)
        self.project = project
        self.undo_stack = undo_stack
        self.changed_callback = changed_callback
        # 用普通 Python 回调通知主窗口保存视图状态，避免自定义 Qt 信号连接异常。
        self.view_state_callback = None
        self.scene = PianoRollScene(project, undo_stack, changed_callback, self)
        self.view = PianoRollView(self.scene, self)
        self.ruler = RulerWidget(project, self)
        self.ruler.set_snap_settings(self.scene.snap_enabled, self.scene.grid_unit)
        self.keyboard = KeyboardWidget(self)
        self.controller_lane = ControllerLaneWidget(self, project, undo_stack, changed_callback, self)
        self.keyboard.notePressed.connect(self.keyboardPreviewPressed.emit)
        self.keyboard.noteReleased.connect(self.keyboardPreviewReleased.emit)
        initial_num, initial_den = project.time_signature_at_tick(0)
        self.ruler_label = QLabel(f"{initial_num}/{initial_den}")
        self.ruler_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ruler_label.setFixedWidth(KEYBOARD_WIDTH)

        self.scene.selectionInfoChanged.connect(self.noteSelectionChanged.emit)
        self.scene.crossTrackNoteRequested.connect(self.crossTrackNoteRequested.emit)
        self.ruler.seekRequested.connect(self.playheadSeekRequested.emit)
        self.ruler.tempoEditStarted.connect(self.tempoEditStarted.emit)
        self.ruler.tempoEditFinished.connect(self.tempoEditFinished.emit)
        self.scene.playheadSeekRequested.connect(self.playheadSeekRequested.emit)
        self.scene.playheadSeekStarted.connect(self._suspend_follow)
        self.scene.playheadSeekFinished.connect(self._resume_follow)
        self.scene.toolChanged.connect(self.toolChanged.emit)
        self.scene.snapEnabledChanged.connect(self.snapEnabledChanged.emit)
        self.view.zoomRequested.connect(self._zoom)
        self.view.verticalZoomRequested.connect(self._vertical_zoom)
        self.follow_suspended = False
        self.view.userScrolled.connect(self._suspend_follow)
        self.view.horizontalScrollBar().sliderPressed.connect(self._suspend_follow)
        # 标尺点击定位是一次性操作，恢复跟随；播放头拖动则由专门的
        # Started/Finished 信号管理，拖动期间绝不能被每次 seek 重新开启跟随。
        self.ruler.seekRequested.connect(self._resume_follow)
        self.view.transportToggleRequested.connect(self.transportToggleRequested.emit)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        ruler_row = QHBoxLayout()
        ruler_row.setSpacing(0)
        ruler_row.addWidget(self.ruler_label)
        ruler_row.addWidget(self.ruler, 1)
        root.addLayout(ruler_row)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.keyboard)
        body.addWidget(self.view, 1)
        root.addLayout(body, 1)
        controller_row = QHBoxLayout()
        controller_row.setSpacing(0)
        controller_spacer = QWidget(self)
        controller_spacer.setFixedWidth(KEYBOARD_WIDTH)
        controller_row.addWidget(controller_spacer)
        controller_row.addWidget(self.controller_lane, 1)
        root.addLayout(controller_row)
        self.view.horizontalScrollBar().valueChanged.connect(self._sync_ruler)
        self.view.horizontalScrollBar().valueChanged.connect(self._sync_controller_lane)
        self.view.verticalScrollBar().valueChanged.connect(self.keyboard.set_scroll_value)
        self.keyboard.set_row_height(self.scene.row_height)
        self.view.horizontalScrollBar().valueChanged.connect(self._notify_view_state_changed)
        self.view.verticalScrollBar().valueChanged.connect(self._notify_view_state_changed)
        self._sync_ruler()

    def _notify_view_state_changed(self, *_):
        callback = self.view_state_callback
        if callable(callback):
            callback()

    def _suspend_follow(self):
        self.follow_suspended = True

    def _resume_follow(self, *_):
        self.follow_suspended = False

    def _sync_ruler(self, *_):
        self.ruler.set_view_state(self.view.horizontalScrollBar().value(), self.scene.pixels_per_beat)

    def _sync_controller_lane(self, *_):
        self.controller_lane.set_view_state(self.view.horizontalScrollBar().value(),
                                            self.scene.pixels_per_beat)

    def _zoom(self, factor: float, viewport_pos: QPoint):
        self.zoom_by_factor(factor, viewport_pos)

    def zoom_by_factor(self, factor: float, viewport_pos: QPoint | None = None):
        """缩放时保持 viewport_pos 所指向的时间点在原屏幕坐标不变。"""
        if viewport_pos is None:
            viewport_pos = QPoint(max(0, self.view.viewport().width() // 2),
                                  max(0, self.view.viewport().height() // 2))
        old_ppb = self.scene.pixels_per_beat
        anchor_scene_x = self.view.mapToScene(viewport_pos).x()
        anchor_beats = anchor_scene_x / max(1.0, old_ppb)
        self.scene.set_zoom(old_ppb * factor)
        new_scene_x = anchor_beats * self.scene.pixels_per_beat
        target_scroll = int(round(new_scene_x - viewport_pos.x()))
        self.view.horizontalScrollBar().setValue(max(0, target_scroll))
        self._sync_ruler()
        self._sync_controller_lane()
        self._notify_view_state_changed()

    def _vertical_zoom(self, factor: float, viewport_pos: QPoint):
        old_height = self.scene.row_height
        anchor_scene_y = self.view.mapToScene(viewport_pos).y()
        anchor_row = anchor_scene_y / max(1, old_height)
        self.scene.set_vertical_zoom(old_height * factor)
        self.keyboard.set_row_height(self.scene.row_height)
        new_scene_y = anchor_row * self.scene.row_height
        target = int(round(new_scene_y - viewport_pos.y()))
        self.view.verticalScrollBar().setValue(max(0, target))
        self.keyboard.set_scroll_value(self.view.verticalScrollBar().value())
        self._notify_view_state_changed()

    def fit_pitch_range(self):
        """按当前工程所有轨道的实际音域调整行高，并将使用音域完整放入视口。"""
        pitches = [n.pitch for track in self.project.tracks for n in track.notes]
        if not pitches:
            low, high = 48, 84
        else:
            low, high = max(0, min(pitches) - 2), min(127, max(pitches) + 2)
        rows = max(1, high - low + 1)
        viewport_h = max(120, self.view.viewport().height())
        target_row_h = max(8, min(30, int(viewport_h // rows)))
        self.scene.set_vertical_zoom(target_row_h)
        self.keyboard.set_row_height(target_row_h)
        top_row = 127 - high
        target_scroll = top_row * target_row_h
        self.view.verticalScrollBar().setValue(max(0, target_scroll))
        self.keyboard.set_scroll_value(self.view.verticalScrollBar().value())
        self._notify_view_state_changed()

    def set_project(self, project: MidiProject):
        self.project = project
        self.scene.set_project(project)
        self.ruler.set_project(project)
        self.ruler.set_snap_settings(self.scene.snap_enabled, self.scene.grid_unit)
        self.ruler_label.setText(f"{project.numerator}/{project.denominator}")
        self._sync_ruler()
        self.controller_lane.set_project(project)
        self._sync_controller_lane()

    def set_track(self, index: int):
        self.scene.set_track(index)
        self.controller_lane.set_track(index)
        self.view.viewport().update()

    def set_quantization(self, ticks: int):
        self.scene.set_quantization(ticks)
        self.ruler.set_snap_settings(self.scene.snap_enabled, self.scene.grid_unit)
        self.controller_lane.canvas.update()

    def set_snap_enabled(self, enabled: bool):
        self.scene.set_snap_enabled(enabled)
        self.ruler.set_snap_settings(self.scene.snap_enabled, self.scene.grid_unit)

    def set_tool(self, tool: str):
        self.scene.set_tool(tool)

    def refresh(self):
        self.scene.render_track()
        self.controller_lane.refresh()
        self.keyboard.set_row_height(self.scene.row_height)
        self.keyboard.update()
        self.ruler.update()

    def set_playhead(self, tick: int):
        self.scene.set_playhead(tick)
        self.ruler.set_playhead(tick)
        numerator, denominator = self.project.time_signature_at_tick(tick)
        label = f"{numerator}/{denominator}"
        if self.ruler_label.text() != label:
            self.ruler_label.setText(label)

    def apply_display_preferences(self, preferences: dict):
        self.scene.apply_display_preferences(preferences)
        self.keyboard.set_show_note_names(bool(preferences.get("show_note_names", True)))

    def ensure_playhead_visible(self, tick: int):
        """仅在播放头位于视口外时定位；位于可见范围内时完全保持当前视图。"""
        bar = self.view.horizontalScrollBar()
        viewport_width = max(1, self.view.viewport().width())
        scene_x = (max(0, int(tick)) / max(1, self.project.ticks_per_beat)) * self.scene.pixels_per_beat
        screen_x = scene_x - bar.value()
        if screen_x < 0 or screen_x > viewport_width:
            target = int(scene_x - viewport_width * 0.5)
            bar.setValue(max(bar.minimum(), min(target, bar.maximum())))

    def follow_playhead(self, tick: int, mode: str = "edge", trigger_percent: int = 85):
        """播放期间按偏好设置滚动视图；不改变播放计时或音符数据。"""
        if mode == "off":
            return
        bar = self.view.horizontalScrollBar()
        viewport_width = max(1, self.view.viewport().width())
        scene_x = (max(0, int(tick)) / max(1, self.project.ticks_per_beat)) * self.scene.pixels_per_beat
        screen_x = scene_x - bar.value()
        if mode == "center":
            target = int(scene_x - viewport_width * 0.5)
            if abs(target - bar.value()) > 2:
                bar.setValue(max(bar.minimum(), min(target, bar.maximum())))
        else:
            threshold = viewport_width * max(0.60, min(0.98, trigger_percent / 100.0))
            # 只在播放头接近右侧触发线时推进视图，避免每个定时器 tick 都改滚动条。
            if screen_x >= threshold:
                target = int(scene_x - threshold)
                if target > bar.value() + 1:
                    bar.setValue(min(target, bar.maximum()))

    def focus_editor(self):
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)
