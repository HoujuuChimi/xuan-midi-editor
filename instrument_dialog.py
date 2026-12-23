"""GM 128 乐器选择窗口；支持 MIDI 输出与 FluidSynth 两种试听方式。"""
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QComboBox, QListWidget, QListWidgetItem, QSpinBox, QPushButton, QMessageBox, QCheckBox)
from midi_model import GM_PROGRAMS, GM_PROGRAMS_ZH

GM_CATEGORIES = [
    "钢琴与键盘", "敲击键盘", "风琴", "吉他", "贝斯", "弦乐", "合奏与人声", "铜管",
    "簧片", "吹管", "合成主音", "合成铺底", "合成效果", "民族乐器", "打击乐器", "音效",
]

class InstrumentDialog(QDialog):
    def __init__(self, player, track, track_index: int, soundfont_path: str,
                 apply_callback, interrupt_playback=True, parent=None):
        super().__init__(parent)
        self.player = player
        self.track = track
        self.track_index = track_index
        self.soundfont_path = soundfont_path or ""
        self.apply_callback = apply_callback
        self.interrupt_playback = bool(interrupt_playback)
        self._previewing = False
        self._active_preview_pitch = 60
        self._active_preview_channel = int(track.channel)
        self._preview_restore_program = int(track.program)
        self.setWindowTitle("GM 乐器选择")
        self.resize(570, 590)

        root = QVBoxLayout(self)
        root.addWidget(QLabel(f"当前轨道：{track_index + 1}. {track.name}"))
        if int(track.channel) == 9:
            warning = QLabel("提示：当前使用 MIDI 通道 10（GM 打击乐通道），通常由鼓组映射控制；旋律乐器可能不会按预期发声。")
            warning.setWordWrap(True); root.addWidget(warning)
        form = QFormLayout()
        self.category_combo = QComboBox()
        self.drum_kits = [
            ("标准鼓组（Standard）", 0), ("房间鼓组（Room）", 8),
            ("力量鼓组（Power）", 16), ("电子鼓组（Electronic）", 24),
            ("TR-808 鼓组（TR-808）", 25), ("爵士鼓组（Jazz）", 32),
            ("刷子鼓组（Brush）", 40), ("管弦打击乐（Orchestra）", 48),
            ("音效鼓组（SFX）", 56),
        ]
        if int(track.channel) == 9:
            self.category_combo.addItem("GM 鼓组")
            self.category_combo.setEnabled(False)
        else:
            self.category_combo.addItems(GM_CATEGORIES)
            self.category_combo.setCurrentIndex(max(0, min(15, int(track.program) // 8)))
        self.category_combo.currentIndexChanged.connect(self._populate)
        form.addRow("乐器类别", self.category_combo)
        self.pitch_spin = QSpinBox(); self.pitch_spin.setRange(0, 127); self.pitch_spin.setValue(60)
        self.velocity_spin = QSpinBox(); self.velocity_spin.setRange(1, 127); self.velocity_spin.setValue(100)
        form.addRow("试听音高（MIDI）", self.pitch_spin); form.addRow("试听力度", self.velocity_spin)
        root.addLayout(form)
        self.list_widget = QListWidget(); self.list_widget.currentRowChanged.connect(self._selection_changed)
        self.list_widget.itemDoubleClicked.connect(lambda _item: self._apply())
        root.addWidget(self.list_widget, 1)
        self.description = QLabel(); self.description.setWordWrap(True); root.addWidget(self.description)

        buttons = QHBoxLayout()
        self.preview_button = QPushButton("▶ 试听"); self.stop_preview_button = QPushButton("■ 停止试听")
        self.apply_button = QPushButton("应用到当前轨道")
        buttons.addWidget(self.preview_button); buttons.addWidget(self.stop_preview_button)
        buttons.addStretch(1); buttons.addWidget(self.apply_button); root.addLayout(buttons)
        self.preview_button.clicked.connect(self._preview); self.stop_preview_button.clicked.connect(self._stop_preview)
        self.apply_button.clicked.connect(self._apply); self.stop_preview_button.setEnabled(False)
        self._preview_timer = QTimer(self); self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._stop_preview)
        self._populate()

    def _populate(self, *_):
        self._stop_preview()
        category = self.category_combo.currentIndex()
        self.list_widget.blockSignals(True); self.list_widget.clear()
        if int(self.track.channel) == 9:
            for label, program in self.drum_kits:
                item = QListWidgetItem(f"{program + 1:03d}  {label}")
                item.setData(Qt.ItemDataRole.UserRole, program)
                self.list_widget.addItem(item)
            selected = next((i for i, (_, program) in enumerate(self.drum_kits)
                             if program == int(self.track.program)), 0)
        else:
            start = category * 8
            for program in range(start, start + 8):
                english = GM_PROGRAMS[program] if program < len(GM_PROGRAMS) else f"Program {program + 1}"
                chinese = GM_PROGRAMS_ZH[program] if program < len(GM_PROGRAMS_ZH) else english
                item = QListWidgetItem(f"{program + 1:03d}  {chinese}（{english}）")
                item.setData(Qt.ItemDataRole.UserRole, program); self.list_widget.addItem(item)
            selected = max(start, min(start + 7, int(self.track.program))) - start
        self.list_widget.setCurrentRow(selected); self.list_widget.blockSignals(False)
        self._selection_changed(self.list_widget.currentRow())

    def selected_program(self):
        item = self.list_widget.currentItem()
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else 0

    def _selection_changed(self, _row):
        if self._previewing:
            self._stop_preview()
        program = self.selected_program()
        if int(self.track.channel) == 9:
            label = next((name for name, value in self.drum_kits if value == program), f"Program {program + 1}")
            self.description.setText(f"GM 打击乐 Bank 128 · {label}")
        elif 0 <= program < len(GM_PROGRAMS):
            self.description.setText(f"GM Program {program + 1} · {GM_PROGRAMS_ZH[program]}（{GM_PROGRAMS[program]}）")

    def _preview(self):
        self._stop_preview()
        try:
            self._active_preview_pitch = self.pitch_spin.value()
            self._active_preview_channel = int(self.track.channel)
            self._preview_restore_program = int(self.track.program)
            self.player.preview_note(self.selected_program(), self._active_preview_channel,
                self._active_preview_pitch, self.velocity_spin.value(), self.soundfont_path,
                restore_program=self._preview_restore_program)
            self._previewing = True; self.preview_button.setEnabled(False)
            self.stop_preview_button.setEnabled(True); self._preview_timer.start(1800)
        except Exception as exc:
            QMessageBox.warning(self, "试听失败", str(exc))

    def _stop_preview(self):
        self._preview_timer.stop()
        if self._previewing:
            try:
                self.player.stop_preview(self._active_preview_channel, self._active_preview_pitch,
                    restore_program=self._preview_restore_program)
            except Exception:
                pass
        self._previewing = False; self.preview_button.setEnabled(True); self.stop_preview_button.setEnabled(False)

    def _apply(self):
        self._stop_preview(); self.apply_callback(self.track_index, self.selected_program()); self.accept()

    def closeEvent(self, event):
        self._stop_preview(); super().closeEvent(event)
