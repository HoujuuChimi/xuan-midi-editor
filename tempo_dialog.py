"""Tempo Map 编辑窗口：管理 MIDI 工程中的速度事件。"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTableWidget,
                             QTableWidgetItem, QPushButton, QLabel, QSpinBox,
                             QDoubleSpinBox, QFormLayout, QMessageBox, QHeaderView)


class TempoEditorDialog(QDialog):
    """以绝对 Tick 管理速度事件；Tick 0 的初始速度不可删除。"""

    def __init__(self, project, current_tick=0, parent=None):
        super().__init__(parent)
        self.project = project
        self._original_changes = list(project.tempo_changes)
        self._original_bpm = project.tempo_bpm
        self.setWindowTitle("速度事件编辑器（Tempo Map）")
        self.resize(620, 430)

        root = QVBoxLayout(self)
        root.addWidget(QLabel("管理整首 MIDI 的速度变化。位置使用绝对 Tick；同一 Tick 只允许一个速度事件。"))

        self.table = QTableWidget(0, 3, self)
        self.table.setHorizontalHeaderLabels(["位置（Tick）", "小节 / 拍", "速度（BPM）"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        root.addWidget(self.table, 1)

        form = QFormLayout()
        self.tick_spin = QSpinBox(self)
        self.tick_spin.setRange(0, 2_000_000_000)
        self.tick_spin.setValue(max(0, int(current_tick)))
        self.bpm_spin = QDoubleSpinBox(self)
        self.bpm_spin.setRange(1.0, 1000.0)
        self.bpm_spin.setDecimals(2)
        current_tempo = project.tempo_at_tick(max(0, int(current_tick)))
        self.bpm_spin.setValue(60_000_000 / max(1, current_tempo))
        form.addRow("事件位置（Tick）：", self.tick_spin)
        form.addRow("速度（BPM）：", self.bpm_spin)
        root.addLayout(form)

        buttons = QHBoxLayout()
        self.add_button = QPushButton("添加 / 更新事件")
        self.apply_button = QPushButton("修改选中事件")
        self.delete_button = QPushButton("删除选中事件")
        self.close_button = QPushButton("关闭")
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        root.addLayout(buttons)

        self.add_button.clicked.connect(self.add_or_update)
        self.apply_button.clicked.connect(self.update_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.close_button.clicked.connect(self.accept)
        self.table.itemSelectionChanged.connect(self._load_selection)
        self._refresh_table()

    def _bar_beat(self, tick):
        tpb = max(1, int(self.project.ticks_per_beat))
        beat_ticks = tpb * 4.0 / max(1, int(self.project.denominator))
        beats_per_bar = max(1, int(self.project.numerator))
        beat_index = max(0.0, tick / beat_ticks)
        bar = int(beat_index // beats_per_bar) + 1
        beat = (beat_index % beats_per_bar) + 1
        return f"{bar} / {beat:.2f}"

    def _refresh_table(self, select_tick=None):
        changes = sorted(self.project.tempo_changes)
        self.table.setRowCount(len(changes))
        for row, (tick, tempo_us) in enumerate(changes):
            bpm = 60_000_000 / max(1, tempo_us)
            values = (str(tick), self._bar_beat(tick), f"{bpm:.2f}")
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setData(Qt.ItemDataRole.UserRole, int(tick))
                self.table.setItem(row, col, item)
            if select_tick is not None and int(tick) == int(select_tick):
                self.table.selectRow(row)

    def _selected_tick(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _load_selection(self):
        tick = self._selected_tick()
        if tick is None:
            return
        self.tick_spin.setValue(tick)
        tempo_us = self.project.tempo_at_tick(tick)
        self.bpm_spin.setValue(60_000_000 / max(1, tempo_us))

    def add_or_update(self):
        tick = self.tick_spin.value()
        self.project.set_tempo_at_tick(tick, self.bpm_spin.value())
        self._refresh_table(tick)

    def update_selected(self):
        old_tick = self._selected_tick()
        if old_tick is None:
            QMessageBox.information(self, "提示", "请先选择一个速度事件。")
            return
        new_tick = self.tick_spin.value()
        bpm = self.bpm_spin.value()
        if old_tick == 0 and new_tick != 0:
            QMessageBox.warning(self, "无法移动", "Tick 0 是 MIDI 的初始速度位置，不能移动；可以直接修改它的 BPM。")
            return
        if old_tick != new_tick:
            self.project.tempo_changes = [(t, us) for t, us in self.project.tempo_changes if t != old_tick]
        self.project.set_tempo_at_tick(new_tick, bpm)
        self._refresh_table(new_tick)

    def delete_selected(self):
        tick = self._selected_tick()
        if tick is None:
            QMessageBox.information(self, "提示", "请先选择一个速度事件。")
            return
        if tick == 0:
            QMessageBox.warning(self, "无法删除", "Tick 0 的初始速度事件不能删除；可以修改它的 BPM。")
            return
        self.project.tempo_changes = [(t, us) for t, us in self.project.tempo_changes if t != tick]
        self._refresh_table()

    def reject(self):
        # 用户关闭窗口而未确认时，恢复打开前的 Tempo Map。
        self.project.tempo_changes = list(self._original_changes)
        self.project.tempo_bpm = self._original_bpm
        super().reject()
