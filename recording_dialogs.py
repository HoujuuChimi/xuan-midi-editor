"""MIDI 录音路由设置对话框。"""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QHBoxLayout, QComboBox,
    QPushButton, QDialogButtonBox, QLabel
)


class RecordChannelRoutingDialog(QDialog):
    """配置输入 MIDI Channel 到工程轨道的映射；-1 表示跟随录音开始时的当前轨道。"""

    def __init__(self, tracks, routes=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MIDI 输入通道路由")
        self.resize(520, 620)
        self.routes = {int(key): int(value) for key, value in (routes or {}).items()}
        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            "将外部 MIDI 键盘的输入通道分配到不同工程轨道。"
            "未指定的通道会录入录音开始时选中的轨道。"
        ))
        form_widget = QDialog(self)
        form = QFormLayout(form_widget)
        self.route_controls = {}
        for channel in range(16):
            combo = QComboBox(form_widget)
            combo.addItem("跟随当前录音轨道", -1)
            for index, track in enumerate(tracks):
                combo.addItem(f"轨道 {index + 1}：{track.name}", index)
            value = self.routes.get(channel, -1)
            combo.setCurrentIndex(max(0, combo.findData(value)))
            self.route_controls[channel] = combo
            form.addRow(f"输入通道 {channel + 1}", combo)
        root.addWidget(form_widget, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def selected_routes(self):
        return {
            channel: int(combo.currentData())
            for channel, combo in self.route_controls.items()
            if combo.currentData() is not None and int(combo.currentData()) >= 0
        }
