"""左侧轨道管理面板。"""
from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QColor, QBrush
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
                             QPushButton, QFormLayout, QLineEdit, QSpinBox, QCheckBox, QLabel, QComboBox)
from midi_model import MidiProject, GM_PROGRAMS, GM_PROGRAMS_ZH


class ReorderableTrackList(QListWidget):
    orderChanged = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def dropEvent(self, event):
        super().dropEvent(event)
        order = [self.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.count())]
        if all(isinstance(i, int) for i in order):
            self.orderChanged.emit(order)


class TrackPanel(QWidget):
    trackSelected = pyqtSignal(int)
    addTrackRequested = pyqtSignal()
    deleteTrackRequested = pyqtSignal(int)
    trackPropertiesChangeRequested = pyqtSignal(int, object, object)
    tracksReordered = pyqtSignal(object)

    def __init__(self, project: MidiProject, parent=None):
        super().__init__(parent)
        self.project = project
        self._loading = False
        self.setMinimumWidth(220)

        root = QVBoxLayout(self)
        root.addWidget(QLabel("轨道"))
        self.list_widget = ReorderableTrackList()
        self.list_widget.currentRowChanged.connect(self._on_selected)
        self.list_widget.orderChanged.connect(self.tracksReordered.emit)
        root.addWidget(self.list_widget, 1)

        buttons = QHBoxLayout()
        self.add_button = QPushButton("＋ 添加")
        self.delete_button = QPushButton("－ 删除")
        self.add_button.clicked.connect(self.addTrackRequested.emit)
        self.delete_button.clicked.connect(self._request_delete)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.delete_button)
        root.addLayout(buttons)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.program_combo = QComboBox()
        self.program_combo.setMaxVisibleItems(20)
        for zh, en in zip(GM_PROGRAMS_ZH, GM_PROGRAMS):
            self.program_combo.addItem(f"{zh}（{en}）")
        self.program_combo.setMinimumContentsLength(22)
        self.program_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.volume_spin = QSpinBox(); self.volume_spin.setRange(0, 127)
        self.pan_spin = QSpinBox(); self.pan_spin.setRange(0, 127)
        self.channel_spin = QSpinBox(); self.channel_spin.setRange(1, 16)
        self.drum_check = QCheckBox("鼓组模式（MIDI 通道 10）")
        self.drum_kit_combo = QComboBox()
        self.drum_kits = [
            ("标准鼓组（Standard）", 0), ("房间鼓组（Room）", 8),
            ("力量鼓组（Power）", 16), ("电子鼓组（Electronic）", 24),
            ("TR-808 鼓组（TR-808）", 25), ("爵士鼓组（Jazz）", 32),
            ("刷子鼓组（Brush）", 40), ("管弦打击乐（Orchestra）", 48),
            ("音效鼓组（SFX）", 56),
        ]
        for label, program in self.drum_kits:
            self.drum_kit_combo.addItem(label, program)
        self.mute_check = QCheckBox("静音")
        self.solo_check = QCheckBox("独奏")
        form.addRow("名称", self.name_edit)
        form.addRow("音色（快捷选择）", self.program_combo)
        form.addRow("音量", self.volume_spin)
        form.addRow("声像", self.pan_spin)
        form.addRow("MIDI 通道", self.channel_spin)
        form.addRow(self.drum_check)
        form.addRow("鼓组音色", self.drum_kit_combo)
        form.addRow(self.mute_check, self.solo_check)
        root.addLayout(form)

        self.name_edit.editingFinished.connect(self._apply_properties)
        self.program_combo.currentIndexChanged.connect(self._apply_properties)
        for widget in (self.volume_spin, self.pan_spin, self.channel_spin):
            widget.valueChanged.connect(self._apply_properties)
        self.drum_check.stateChanged.connect(self._drum_mode_changed)
        self.drum_kit_combo.currentIndexChanged.connect(self._apply_properties)
        self.mute_check.stateChanged.connect(self._apply_properties)
        self.solo_check.stateChanged.connect(self._apply_properties)
        self.refresh()

    def set_project(self, project: MidiProject):
        self.project = project
        self.refresh()

    @staticmethod
    def _program_display(program: int) -> str:
        index = int(program)
        if 0 <= index < min(len(GM_PROGRAMS_ZH), len(GM_PROGRAMS)):
            return f"{GM_PROGRAMS_ZH[index]}（{GM_PROGRAMS[index]}）"
        return "未知音色（Unknown）"

    def _drum_kit_display(self, program: int) -> str:
        index = self.drum_kit_combo.findData(int(program))
        if index >= 0:
            return self.drum_kit_combo.itemText(index)
        return f"未知鼓组（Program {int(program) + 1}）"

    def refresh(self, select_index: int | None = None):
        self._loading = True
        current = self.list_widget.currentRow() if select_index is None else select_index
        self.list_widget.clear()
        channel_counts = {}
        for track in self.project.tracks:
            channel_counts[int(track.channel)] = channel_counts.get(int(track.channel), 0) + 1
        for i, track in enumerate(self.project.tracks):
            program = (self._drum_kit_display(track.program) if int(track.channel) == 9
                       else self._program_display(track.program))
            state = " [M]" if track.mute else ""
            state += " [S]" if track.solo else ""
            if channel_counts.get(int(track.channel), 0) > 1:
                state += f" [共享通道 {int(track.channel) + 1}]"
            item = QListWidgetItem(f"{i + 1}. {track.name}\n   {program}{state}")
            item.setData(Qt.ItemDataRole.UserRole, i)
            color = QColor(getattr(track, "color", "#d66b75"))
            if not color.isValid():
                color = QColor("#d66b75")
            # 未选中时降低饱和度；当前选中轨道使用更鲜明的颜色。
            if i != current:
                h, sat, val, alpha = color.getHsv()
                color.setHsv(h, max(35, int(sat * 0.38)), min(225, int(val * 0.92)), alpha)
            item.setForeground(QBrush(color))
            self.list_widget.addItem(item)
        if self.project.tracks:
            self.list_widget.setCurrentRow(max(0, min(current, len(self.project.tracks) - 1)))
        else:
            self._set_controls_enabled(False)
        self._loading = False
        self._load_selected_properties()


    def _update_row_colors(self, selected_row: int):
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            track_index = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(track_index, int) or not 0 <= track_index < len(self.project.tracks):
                continue
            color = QColor(getattr(self.project.tracks[track_index], "color", "#d66b75"))
            if not color.isValid():
                color = QColor("#d66b75")
            if row != selected_row:
                h, sat, val, alpha = color.getHsv()
                color.setHsv(h, max(35, int(sat * 0.38)), min(225, int(val * 0.92)), alpha)
            item.setForeground(QBrush(color))

    def _set_controls_enabled(self, enabled: bool):
        for widget in (self.name_edit, self.program_combo, self.volume_spin, self.pan_spin,
                       self.channel_spin, self.drum_check, self.drum_kit_combo,
                       self.mute_check, self.solo_check):
            widget.setEnabled(enabled)

    def _on_selected(self, row: int):
        if self._loading:
            return
        self._update_row_colors(row)
        self._load_selected_properties()
        if row >= 0:
            self.trackSelected.emit(row)

    def _load_selected_properties(self):
        index = self.list_widget.currentRow()
        valid = 0 <= index < len(self.project.tracks)
        self._set_controls_enabled(valid)
        if not valid:
            return
        track = self.project.tracks[index]
        self._loading = True
        self.name_edit.setText(track.name)
        self.program_combo.setCurrentIndex(max(0, min(127, int(track.program))))
        self.volume_spin.setValue(track.volume)
        self.pan_spin.setValue(track.pan)
        self.channel_spin.setValue(track.channel + 1)
        self.drum_check.setChecked(track.channel == 9)
        drum_index = self.drum_kit_combo.findData(int(track.program))
        if track.channel == 9 and drum_index < 0:
            self.drum_kit_combo.addItem(f"自定义鼓组（Program {int(track.program) + 1}）", int(track.program))
            drum_index = self.drum_kit_combo.findData(int(track.program))
        self.drum_kit_combo.setCurrentIndex(max(0, drum_index))
        self.channel_spin.setEnabled(track.channel != 9)
        self.drum_kit_combo.setEnabled(track.channel == 9)
        self.program_combo.setEnabled(track.channel != 9)
        self.mute_check.setChecked(track.mute)
        self.solo_check.setChecked(track.solo)
        self._loading = False

    @staticmethod
    def _snapshot(track):
        return {
            "name": track.name, "program": int(track.program),
            "channel": int(track.channel), "volume": int(track.volume),
            "pan": int(track.pan), "mute": bool(track.mute),
            "solo": bool(track.solo),
        }

    def _drum_mode_changed(self, checked):
        if self._loading:
            return
        self.channel_spin.setEnabled(not bool(checked))
        self.program_combo.setEnabled(not bool(checked))
        self.drum_kit_combo.setEnabled(bool(checked))
        if checked:
            self.drum_kit_combo.setCurrentIndex(max(0, self.drum_kit_combo.findData(0)))
        else:
            current = self.channel_spin.value()
            if current == 10:
                self.channel_spin.setValue(1)
        self._apply_properties()

    def _apply_properties(self, *_):
        if self._loading:
            return
        index = self.list_widget.currentRow()
        if not 0 <= index < len(self.project.tracks):
            return
        track = self.project.tracks[index]
        old_values = self._snapshot(track)
        is_drum = self.drum_check.isChecked()
        new_values = {
            "name": self.name_edit.text().strip() or f"Track {index + 1}",
            "program": int(self.drum_kit_combo.currentData() or 0) if is_drum else self.program_combo.currentIndex(),
            "channel": 9 if is_drum else self.channel_spin.value() - 1,
            "volume": self.volume_spin.value(),
            "pan": self.pan_spin.value(),
            "mute": self.mute_check.isChecked(),
            "solo": self.solo_check.isChecked(),
        }
        if old_values != new_values:
            self.trackPropertiesChangeRequested.emit(index, old_values, new_values)

    def _request_delete(self):
        index = self.list_widget.currentRow()
        if len(self.project.tracks) > 1 and index >= 0:
            self.deleteTrackRequested.emit(index)
