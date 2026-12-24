"""完整偏好设置框架。当前版本提供常用项编辑，其余类别保留扩展入口。"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget, QFormLayout,
    QCheckBox, QSpinBox, QComboBox, QLineEdit, QPushButton, QDialogButtonBox, QMessageBox, QLabel, QFileDialog)

class SettingsDialog(QDialog):
    settingsApplied = pyqtSignal()
    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.manager = settings_manager
        self.controls = {}
        self.setWindowTitle("偏好设置")
        self.resize(700, 760)
        root = QVBoxLayout(self)
        self.tabs = QTabWidget(); root.addWidget(self.tabs)
        self._build_general(); self._build_piano(); self._build_editing(); self._build_playback()
        self._build_appearance(); self._build_midi(); self._build_shortcuts()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Apply)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)
        reset = QPushButton("恢复默认")
        reset.clicked.connect(self.reset_defaults)
        row = QHBoxLayout(); row.addWidget(reset); row.addStretch(1); row.addWidget(buttons); root.addLayout(row)

    def _tab(self, name):
        page = QWidget(); form = QFormLayout(page); self.tabs.addTab(page, name); return form
    def _check(self, form, section, key, label):
        w = QCheckBox(); w.setChecked(bool(self.manager.get(section,key,False))); self.controls[(section,key)] = w; form.addRow(label,w); return w
    def _spin(self, form, section, key, label, lo, hi):
        w = QSpinBox(); w.setRange(lo,hi); w.setValue(int(self.manager.get(section,key,lo))); self.controls[(section,key)] = w; form.addRow(label,w); return w
    def _combo(self, form, section, key, label, items):
        w = QComboBox(); w.addItems(items); value=str(self.manager.get(section,key,items[0])); i=w.findText(value); w.setCurrentIndex(max(0,i)); self.controls[(section,key)] = w; form.addRow(label,w); return w
    def _build_general(self):
        f=self._tab("常规"); self._check(f,"general","confirm_on_close","关闭时提醒未保存工程"); self._check(f,"general","autosave_enabled","启用自动保存")
        self._spin(f,"general","autosave_interval_minutes","自动保存间隔（分钟）",1,60); self._check(f,"general","restore_last_project_view","恢复工程上次视图")
    def _build_piano(self):
        f = self._tab("钢琴卷帘")
        self._check(f, "piano_roll", "follow_playhead", "跟随播放头自动滚动")
        self._combo(f, "piano_roll", "follow_mode", "滚动模式", ["edge", "center", "off"])
        self._spin(f, "piano_roll", "follow_trigger_percent", "边缘触发位置（%）", 60, 98)
        self._check(f, "piano_roll", "show_other_tracks", "显示其他轨道音符")
        self._check(f, "piano_roll", "show_note_names", "在音符上显示音名")
        self._check(f, "piano_roll", "show_c_octave_lines", "突出显示 C 音八度参考线")
        self._check(f, "piano_roll", "crosshair_hide_on_leave", "鼠标离开钢琴卷帘时隐藏十字定位线")
        self._check(f, "grid", "show_grid", "显示钢琴卷帘网格")
        self._spin(f, "grid", "grid_opacity", "网格不透明度（%）", 0, 100)
        self._check(f, "piano_roll", "show_bar_lines", "显示小节线")
        self._check(f, "piano_roll", "show_beat_lines", "显示拍子线")
        self._check(f, "piano_roll", "show_subdivision_lines", "显示量化细分线")
        self._spin(f, "piano_roll", "default_low_note", "默认最低音高（MIDI）", 0, 127)
        self._spin(f, "piano_roll", "default_high_note", "默认最高音高（MIDI）", 0, 127)
        self._spin(f, "piano_roll", "horizontal_zoom", "默认水平缩放（%）", 25, 375)
        self._spin(f, "piano_roll", "vertical_zoom", "默认垂直缩放（%）", 60, 214)
    def _build_editing(self):
        f=self._tab("编辑"); self._combo(f,"editing","default_tool","默认工具",["cursor","pen"]); self._combo(f,"editing","default_quantization","默认量化",["1 拍","1/2 拍","1/4 拍","1/8 拍","1/16 拍"]); self._spin(f,"editing","default_note_length","默认音符长度（tick）",1,3840); self._check(f,"editing","snap_on_move","移动音符时吸附网格"); self._check(f,"editing","alt_ripple_resize","Alt 调整后续音符")
    def _build_playback(self):
        f = self._tab("播放")
        self._spin(f, "playback", "default_bpm", "默认 BPM", 20, 300)
        self._check(f, "playback", "loop_enabled", "默认循环播放")
        self._check(f, "playback", "metronome_enabled", "默认启用节拍器")
        self._check(f, "playback", "stop_returns_to_zero", "停止后播放头归零")
        self._check(f, "playback", "follow_during_playback", "播放期间自动跟随")
        self._spin(f, "playback", "count_in_beats", "录音预备拍数量（0–8）", 0, 8)
        self._check(f, "playback", "record_quantize", "MIDI 录音量化")
        self._check(f, "playback", "monitor_input", "MIDI 输入实时监听")
        speed = QComboBox()
        for multiplier in (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0):
            speed.addItem(f"{multiplier:g}×", multiplier)
        current_speed = float(self.manager.get("playback", "playback_speed", 1.0))
        speed.setCurrentIndex(max(0, speed.findData(current_speed)))
        self.controls[("playback", "playback_speed")] = speed
        f.addRow("默认播放速度倍率", speed)
        backend = QComboBox()
        backend.addItem("原有 MIDI 输出", "midi")
        backend.addItem("FluidSynth 软件音源", "fluidsynth")
        current = str(self.manager.get("playback", "backend", "midi"))
        backend.setCurrentIndex(max(0, backend.findData(current)))
        self.controls[("playback", "backend")] = backend
        f.addRow("默认播放后端", backend)
        path_row = QWidget(); path_layout = QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        soundfont = QLineEdit(str(self.manager.get("playback", "soundfont_path", "")))
        soundfont.setPlaceholderText("选择 .sf2 / .sf3 音色库")
        browse = QPushButton("浏览…")
        browse.clicked.connect(lambda: self._browse_soundfont(soundfont))
        path_layout.addWidget(soundfont, 1); path_layout.addWidget(browse)
        self.controls[("playback", "soundfont_path")] = soundfont
        f.addRow("GM SoundFont", path_row)
        self._spin(f, "playback", "fluid_gain_percent", "FluidSynth 主音量（%）", 5, 200)
        f.addRow(QLabel("混响（Reverb）"))
        self._check(f, "playback", "fluid_reverb_enabled", "启用混响")
        self._spin(f, "playback", "fluid_reverb_room_size", "混响空间大小（%）", 0, 100)
        self._spin(f, "playback", "fluid_reverb_damping", "混响高频阻尼（%）", 0, 100)
        self._spin(f, "playback", "fluid_reverb_width", "混响立体声宽度（%）", 0, 100)
        self._spin(f, "playback", "fluid_reverb_level", "混响效果强度（%）", 0, 100)
        f.addRow(QLabel("合唱（Chorus）"))
        self._check(f, "playback", "fluid_chorus_enabled", "启用合唱")
        self._spin(f, "playback", "fluid_chorus_voices", "合唱声部数量", 1, 99)
        self._spin(f, "playback", "fluid_chorus_level", "合唱效果强度（%）", 0, 100)
        self._spin(f, "playback", "fluid_chorus_speed_tenths", "合唱速度（0.1 Hz）", 1, 50)
        self._spin(f, "playback", "fluid_chorus_depth_tenths_ms", "合唱深度（0.1 ms）", 0, 210)
        self._combo(f, "playback", "fluid_chorus_waveform", "合唱波形", ["sine", "triangle"])
        self._check(f, "playback", "interrupt_playback_on_instrument_select", "打开乐器选择窗口时暂停工程播放")
        f.addRow("说明", QLabel("音效设置在 FluidSynth 后端运行时即时生效；MIDI 外接音源的音效由外部设备控制。需要安装 pyFluidSynth 和 FluidSynth 2.x 动态库。"))

    def _browse_soundfont(self, line_edit):
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择 GM SoundFont", line_edit.text(),
            "SoundFont 文件 (*.sf2 *.sf3);;所有文件 (*.*)")
        if filename:
            line_edit.setText(filename)
    def _build_appearance(self):
        f=self._tab("外观"); self._combo(f,"appearance","theme","主题",["dark","light","system"])
        for key,label in [("active_note_color","当前轨道音符颜色"),("inactive_note_color","其他轨道音符颜色"),("background_color","背景颜色"),("playhead_color","播放头颜色")]:
            w=QLineEdit(str(self.manager.get("appearance",key,""))); self.controls[("appearance",key)]=w; f.addRow(label,w)
    def _build_midi(self):
        f=self._tab("MIDI 设备"); self._spin(f,"midi","default_channel","默认 MIDI 通道",1,16)
        for key,label in [("input_device","输入设备名称"),("output_device","输出设备名称")]:
            w=QLineEdit(str(self.manager.get("midi",key,""))); self.controls[("midi",key)]=w; f.addRow(label,w)
        f.addRow("说明", QLabel("也可在主窗口第二行工具栏中刷新并选择 RtMidi 输入/输出端口；设备名称按系统枚举结果显示。"))
    def _build_shortcuts(self):
        f=self._tab("快捷键")
        for key,label in [("play_pause","播放/暂停"),("save","保存"),("undo","撤销"),("redo","重做"),("delete","删除"),("cursor_tool","选择工具"),("pen_tool","画笔工具"),("toggle_snap","切换吸附")]:
            w=QLineEdit(str(self.manager.get("shortcuts",key,""))); self.controls[("shortcuts",key)]=w; f.addRow(label,w)
    def apply(self):
        for (section,key),w in self.controls.items():
            value = (w.isChecked() if isinstance(w, QCheckBox) else
                     w.value() if isinstance(w, QSpinBox) else
                     (w.currentData() if w.currentData() is not None else w.currentText()) if isinstance(w, QComboBox) else
                     w.text())
            self.manager.set(section,key,value)
        self.manager.save()
        self.settingsApplied.emit()
    def accept(self):
        self.apply(); super().accept()
    def reset_defaults(self):
        answer=QMessageBox.question(self,"恢复默认设置","确定恢复全部偏好设置默认值吗？")
        if answer == QMessageBox.StandardButton.Yes:
            self.manager.reset(); self.controls.clear()
            while self.tabs.count(): self.tabs.removeTab(0)
            self._build_general(); self._build_piano(); self._build_editing(); self._build_playback(); self._build_appearance(); self._build_midi(); self._build_shortcuts()
