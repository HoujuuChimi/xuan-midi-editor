"""主窗口：菜单、工具栏、轨道面板、钢琴卷帘窗和走带控制。"""
from __future__ import annotations

from pathlib import Path
from collections import defaultdict, deque
import copy
import time
import mido
from PyQt6.QtCore import Qt, QSignalBlocker, QTimer
from PyQt6.QtGui import QAction, QKeySequence, QUndoStack, QPalette
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
                             QFileDialog, QMessageBox, QToolBar, QSpinBox, QComboBox,
                             QSlider, QLabel, QStatusBar, QToolButton, QCheckBox)

from midi_model import MidiProject, TrackData, GM_PROGRAMS, GM_PROGRAMS_ZH
from player import MidiPlayer
from track_panel import TrackPanel
from piano_roll import PianoRollWidget
from commands import (AddTrackCommand, DeleteTrackCommand, VelocityCommand, DeleteNoteCommand,
                      TempoMapCommand, TrackPropertiesCommand, ReorderTracksCommand,
                      AddNoteToTrackCommand, TrackControllerEventsCommand, TrackRawEventsCommand)
from settings.settings_manager import SettingsManager
from settings.settings_dialog import SettingsDialog
from project.recovery_manager import RecoveryManager
from instrument_dialog import InstrumentDialog
from tempo_dialog import TempoEditorDialog
from recording_utils import quantize_note_range, compensate_input_latency_tick
from recording_dialogs import RecordChannelRoutingDialog


def TrackPropertiesCommandSnapshot(track):
    return {
        "name": track.name, "program": int(track.program),
        "channel": int(track.channel), "volume": int(track.volume),
        "pan": int(track.pan), "mute": bool(track.mute),
        "solo": bool(track.solo),
    }


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = SettingsManager()
        self.recovery = RecoveryManager()
        default_channel = max(1, min(16, int(self.settings.get("midi", "default_channel", 1)))) - 1
        self.project = MidiProject(default_channel=default_channel)
        self.undo_stack = QUndoStack(self)
        self.player = MidiPlayer(self.project, self)
        self._velocity_old = None
        self._selected_note_id = None
        self._project_dirty = False
        self._refresh_queued = False
        self._preferred_track_index = None
        self._selected_track_index = 0
        self._recording = False
        self._record_active = False
        self._record_track_index = 0
        self._record_track_ref = None
        self._record_open_notes = defaultdict(deque)
        self._live_input_channels = defaultdict(deque)
        # 记录当前被实时监听打开的 Sustain 通道，防止设备断开/停止监听时踏板卡住。
        self._live_input_sustain_channels = set()
        self._record_macro_open = False
        self._record_quantize_enabled = True
        self._record_quantize_grid = max(1, self.project.ticks_per_beat // 4)
        self._record_route_tracks = {}
        self._record_controller_buffers = {}
        self._record_raw_buffers = {}
        self._record_open_sustain = {}
        self._record_source_order = 0
        self._record_take_index = 1
        self._record_take_count = 0
        self._record_punch_range = None
        self._record_previous_loop_settings = None
        self._closing_after_save = False
        self._closing = False
        self._skip_follow_once = False
        self._restoring_project_view = False
        self._view_restore_generation = 0
        self._view_capture_timer = QTimer(self)
        self._view_capture_timer.setSingleShot(True)
        self._view_capture_timer.setInterval(500)
        self._view_capture_timer.timeout.connect(self._capture_project_view)
        self.setWindowTitle("Xuan MIDI Editor")
        self.resize(1320, 820)

        self._create_actions()
        self._create_menus()
        self._create_toolbar()
        self._create_central_ui()
        self.setStatusBar(QStatusBar(self))
        self.player.positionChanged.connect(self._update_position_status)
        self.player.outputStatusChanged.connect(self.statusBar().showMessage)
        self.player.midiInputMessageReceived.connect(self._on_midi_input_message)
        self.player.countInBeatChanged.connect(self._on_count_in_beat)
        self.player.countInFinished.connect(self._on_count_in_finished)
        self.player.playbackFinished.connect(self._on_playback_finished)
        self.player.looped.connect(self._on_record_looped)
        self.player.recordingRangeFinished.connect(self._on_record_range_finished)
        self.player.backendChanged.connect(self._sync_backend_combo)
        self.player.playbackFinished.connect(lambda: self.statusBar().showMessage("播放结束", 2500))
        self.track_panel.trackSelected.connect(self._on_track_selected)
        self.piano_roll.crossTrackNoteRequested.connect(self._on_cross_track_note_requested)
        self.track_panel.addTrackRequested.connect(self._add_track)
        self.track_panel.deleteTrackRequested.connect(self._delete_track)
        self.track_panel.trackPropertiesChangeRequested.connect(self._on_track_properties_change_requested)
        self.track_panel.tracksReordered.connect(self._on_tracks_reordered)
        self.piano_roll.noteSelectionChanged.connect(self._on_note_selected)
        self.piano_roll.keyboardPreviewPressed.connect(self._preview_keyboard_note)
        self.piano_roll.keyboardPreviewReleased.connect(self._stop_keyboard_preview)
        self._keyboard_preview_pitch = None
        self._keyboard_preview_channel = None
        self._keyboard_preview_program = None
        self._keyboard_preview_timer = QTimer(self)
        self._keyboard_preview_timer.setSingleShot(True)
        self._keyboard_preview_timer.timeout.connect(self._stop_keyboard_preview_timeout)
        self.piano_roll.playheadSeekRequested.connect(self.player.seek)
        self.piano_roll.tempoEditStarted.connect(self._on_ruler_tempo_edit_started)
        self.piano_roll.tempoEditFinished.connect(self._on_ruler_tempo_edit_finished)
        self.piano_roll.transportToggleRequested.connect(self._toggle_playback)
        self.piano_roll.toolChanged.connect(self._sync_tool_buttons)
        self.piano_roll.snapEnabledChanged.connect(self._on_snap_changed)
        self.piano_roll.view_state_callback = self._schedule_capture_project_view
        self.undo_stack.cleanChanged.connect(self._on_undo_clean_changed)
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self._autosave_project)
        self._configure_autosave_timer()
        self._restore_window_geometry()
        self._apply_preferences()
        self._refresh_recent_menu()
        QTimer.singleShot(0, self._offer_recovery)
        self._sync_tool_buttons(self.piano_roll.scene.tool)
        self._update_title()
        # 空白工程启动时明确从时间轴起点显示，避免 QGraphicsView 初始布局
        # 将视口落在场景中部；若存在恢复快照，则由恢复流程决定视图位置。
        if not self.recovery.has_recovery():
            QTimer.singleShot(0, self._reset_initial_piano_roll_view)
        self.statusBar().showMessage(self.player.output_status, 5000)

    def _reset_initial_piano_roll_view(self):
        if self.project.file_path:
            return
        horizontal_zoom = max(25, min(375, int(self.settings.get("piano_roll", "horizontal_zoom", 100))))
        vertical_zoom = max(60, min(214, int(self.settings.get("piano_roll", "vertical_zoom", 100))))
        low = max(0, min(127, int(self.settings.get("piano_roll", "default_low_note", 36))))
        high = max(0, min(127, int(self.settings.get("piano_roll", "default_high_note", 96))))
        if low > high:
            low, high = high, low

        self.piano_roll.scene.set_zoom(96.0 * horizontal_zoom / 100.0)
        # 垂直缩放百分比直接决定音符行高；不要再为了把整个默认音域
        # 强行塞进视口而压低缩放，否则默认 100% 会常常变成最小 8–9 px。
        row_height = max(8, min(30, int(round(14.0 * vertical_zoom / 100.0))))
        self.piano_roll.scene.set_vertical_zoom(row_height)
        self.piano_roll.keyboard.set_row_height(self.piano_roll.scene.row_height)
        self.piano_roll.keyboard.set_show_note_names(bool(self.settings.get("piano_roll", "show_note_names", True)))
        self.piano_roll.view.horizontalScrollBar().setValue(0)
        self.piano_roll.view.verticalScrollBar().setValue(
            self._default_vertical_scroll_value(self.piano_roll, low, high, row_height))
        self.piano_roll.keyboard.set_scroll_value(self.piano_roll.view.verticalScrollBar().value())
        self.piano_roll._sync_ruler()
        self.piano_roll._sync_controller_lane()

    @staticmethod
    def _default_vertical_scroll_value(roll, low: int, high: int, row_height: int | None = None) -> int:
        """以默认音域中点定位视口，同时严格保留用户设置的纵向缩放。"""
        height = int(row_height if row_height is not None else roll.scene.row_height)
        center_pitch = (float(low) + float(high)) * 0.5
        center_y = (127.0 - center_pitch) * height + height * 0.5
        viewport_height = max(1, roll.view.viewport().height())
        return max(0, int(round(center_y - viewport_height * 0.5)))

    def _on_undo_clean_changed(self, _clean=False):
        # 窗口关闭/对象析构阶段不再触碰标题或撤销栈。
        if not self._closing:
            self._update_title()

    def is_dirty(self) -> bool:
        """统一判断撤销栈与非命令属性编辑造成的工程修改。"""
        if self._closing:
            return False
        return (not self.undo_stack.isClean()) or self._project_dirty

    def _configure_autosave_timer(self):
        enabled = self.settings.get("general", "autosave_enabled", True)
        minutes = max(1, int(self.settings.get("general", "autosave_interval_minutes", 5)))
        self.autosave_timer.stop()
        if enabled:
            self.autosave_timer.start(minutes * 60 * 1000)

    def _autosave_project(self):
        if not self.is_dirty():
            return
        try:
            self.recovery.write(self.project)
            self.statusBar().showMessage("自动恢复快照已更新", 2500)
        except Exception as exc:
            self.statusBar().showMessage(f"自动保存失败：{exc}", 6000)

    def _offer_recovery(self):
        if not self.recovery.has_recovery():
            return
        meta = self.recovery.metadata()
        stamp = meta.get("saved_at", "未知时间")
        original = meta.get("original_path") or "未命名工程"
        answer = QMessageBox.question(
            self, "发现自动恢复文件",
            f"检测到上次未正常结束时留下的恢复数据。\n工程：{Path(original).name if original != '未命名工程' else original}\n恢复时间：{stamp}\n\n是否恢复？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if answer == QMessageBox.StandardButton.Yes:
            try:
                recovered = self.recovery.load()
                self._replace_project(recovered)
                self._project_dirty = True
                self._update_title()
                self.statusBar().showMessage("已恢复自动保存的工程；请另行保存以覆盖原文件", 6000)
            except Exception as exc:
                QMessageBox.critical(self, "恢复失败", f"无法读取恢复文件：\n{exc}")
        else:
            self.recovery.clear()

    def _restore_window_geometry(self):
        geometry = self.settings.get("general", "window_geometry", "")
        if geometry:
            try:
                from PyQt6.QtCore import QByteArray
                self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
            except Exception:
                pass

    @staticmethod
    def _project_view_key(path):
        if not path:
            return None
        try:
            # Windows 路径不区分大小写；统一规范化，避免同一工程出现两个键。
            import os
            return os.path.normcase(str(Path(path).expanduser().resolve()))
        except Exception:
            return str(path)

    def _schedule_capture_project_view(self, *_):
        if self._closing or self._restoring_project_view or not self.project.file_path:
            return
        # 缩放/滚动时做防抖保存；即使用户未切换文件，也不会只依赖 closeEvent。
        self._view_capture_timer.start()

    def _capture_project_view(self):
        if not self.project.file_path or not hasattr(self, "piano_roll"):
            return
        try:
            view = self.piano_roll.view
            viewport = view.viewport()
            hbar, vbar = view.horizontalScrollBar(), view.verticalScrollBar()
            ppb = float(self.piano_roll.scene.pixels_per_beat)
            views = dict(self.settings.get("general", "project_views", {}) or {})
            key = self._project_view_key(self.project.file_path)
            if not key:
                return
            # 同时保存中心时间（拍）/中心音高坐标和旧版滚动值。
            # 中心坐标比裸滚动条值更能适应窗口尺寸变化。
            views[key] = {
                "horizontal": int(hbar.value()),
                "vertical": int(vbar.value()),
                "center_beat": (float(hbar.value()) + viewport.width() * 0.5) / max(1.0, ppb),
                "center_y": float(vbar.value()) + viewport.height() * 0.5,
                "pixels_per_beat": ppb,
                "row_height": int(self.piano_roll.scene.row_height),
            }
            if len(views) > 20:
                views = dict(list(views.items())[-20:])
            self.settings.set("general", "project_views", views)
            self.settings.save()
        except (RuntimeError, OSError, TypeError, ValueError):
            # 退出或布局销毁阶段不让视图记录影响正常关闭。
            return

    def _restore_project_view(self, path):
        """在布局稳定后按中心时间、中心音高恢复该工程的独立视图。"""
        self._view_restore_generation += 1
        generation = self._view_restore_generation
        restore_enabled = bool(self.settings.get("general", "restore_last_project_view", True))
        views = self.settings.get("general", "project_views", {}) or {}
        key = self._project_view_key(path)
        view_state = views.get(key) if key and restore_enabled else None
        if view_state is None and path and restore_enabled:
            view_state = views.get(str(path))
        use_saved_view = view_state is not None
        if use_saved_view:
            view_state = dict(view_state)
        else:
            view_state = {}
        self._restoring_project_view = True

        def apply_restore(final=False):
            if self._closing or generation != self._view_restore_generation:
                return
            try:
                roll = self.piano_roll
                if not use_saved_view:
                    horizontal_zoom = max(25, min(375, int(self.settings.get("piano_roll", "horizontal_zoom", 100))))
                    vertical_zoom = max(60, min(214, int(self.settings.get("piano_roll", "vertical_zoom", 100))))
                    low = max(0, min(127, int(self.settings.get("piano_roll", "default_low_note", 36))))
                    high = max(0, min(127, int(self.settings.get("piano_roll", "default_high_note", 96))))
                    if low > high:
                        low, high = high, low
                    # 无历史视图的工程按偏好设置恢复实际行高，不再自动缩到音域刚好适配。
                    row_height = max(8, min(30, int(round(14.0 * vertical_zoom / 100.0))))
                    view_state.update({
                        "horizontal": 0,
                        "vertical": self._default_vertical_scroll_value(roll, low, high, row_height),
                        "pixels_per_beat": 96.0 * horizontal_zoom / 100.0,
                        "row_height": row_height,
                    })
                else:
                    view_state.setdefault("horizontal", 0)
                    view_state.setdefault("vertical", 0)
                    view_state.setdefault("pixels_per_beat", 96.0)
                    view_state.setdefault("row_height", 14)
                roll.scene.set_zoom(float(view_state.get("pixels_per_beat", 96.0)))
                roll.scene.set_vertical_zoom(float(view_state.get("row_height", 14)))
                roll.keyboard.set_row_height(roll.scene.row_height)
                roll.keyboard.set_show_note_names(bool(self.settings.get("piano_roll", "show_note_names", True)))
                # setSceneRect / resize 可能在后续事件循环才更新滚动范围，故在布局稳定后重算位置。
                QTimer.singleShot(0, lambda: apply_position(final))
            except (RuntimeError, TypeError, ValueError):
                self._restoring_project_view = False

        def apply_position(final=False):
            if self._closing or generation != self._view_restore_generation:
                return
            try:
                roll = self.piano_roll
                viewport = roll.view.viewport()
                hbar, vbar = roll.view.horizontalScrollBar(), roll.view.verticalScrollBar()
                if "center_beat" in view_state:
                    h_value = int(round(float(view_state["center_beat"]) * roll.scene.pixels_per_beat - viewport.width() * 0.5))
                else:
                    h_value = int(view_state.get("horizontal", 0))
                if "center_y" in view_state:
                    v_value = int(round(float(view_state["center_y"]) - viewport.height() * 0.5))
                else:
                    v_value = int(view_state.get("vertical", 0))
                hbar.setValue(max(hbar.minimum(), min(h_value, hbar.maximum())))
                vbar.setValue(max(vbar.minimum(), min(v_value, vbar.maximum())))
                roll._sync_ruler()
                if final:
                    self._restoring_project_view = False
                    # 恢复后立即把最终实际位置写回，确保窗口尺寸变化时也能稳定记忆。
                    self._capture_project_view()
                else:
                    QTimer.singleShot(180, lambda: apply_position(True))
            except (RuntimeError, TypeError, ValueError):
                self._restoring_project_view = False

        # 分两帧让视图先完成 set_project 后的布局，再执行缩放和位置恢复。
        QTimer.singleShot(0, apply_restore)

    def _refresh_recent_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        paths = self.settings.get("general", "recent_files", [])
        existing = [p for p in paths if Path(p).exists()]
        self.settings.set("general", "recent_files", existing[:15])
        for path in existing[:15]:
            action = QAction(Path(path).name, self)
            action.setToolTip(path)
            action.triggered.connect(lambda checked=False, p=path: self._open_recent_file(p))
            self.recent_menu.addAction(action)
        if not existing:
            empty = self.recent_menu.addAction("（暂无记录）")
            empty.setEnabled(False)
        self.recent_menu.addSeparator()
        clear = self.recent_menu.addAction("清空最近记录")
        clear.triggered.connect(self._clear_recent_files)

    def _remember_recent_file(self, path):
        if not path:
            return
        files = [p for p in self.settings.get("general", "recent_files", []) if p != path and Path(p).exists()]
        files.insert(0, path)
        self.settings.set("general", "recent_files", files[:15])
        self.settings.save()
        self._refresh_recent_menu()

    def _clear_recent_files(self):
        self.settings.set("general", "recent_files", [])
        self.settings.save(); self._refresh_recent_menu()

    def _open_recent_file(self, path):
        if not self._confirm_save_changes():
            return
        try:
            self._capture_project_view()
            project = MidiProject(); project.load(path)
            self._replace_project(project); self._remember_recent_file(path)
        except Exception as exc:
            QMessageBox.critical(self, "打开失败", f"无法读取 MIDI 文件：\n{exc}")

    def _apply_preferences(self):
        self._configure_autosave_timer()
        # 默认通道只影响之后创建的轨道，不改写当前工程已有轨道/音符的 Channel。
        self.project.default_channel = max(1, min(16, int(
            self.settings.get("midi", "default_channel", 1)))) - 1
        self.player.loop_enabled = bool(self.settings.get("playback", "loop_enabled", False))
        self.player.metronome_enabled = bool(self.settings.get("playback", "metronome_enabled", False))
        if hasattr(self, "loop_button"):
            self.loop_button.setChecked(self.player.loop_enabled)
            self.metro_button.setChecked(self.player.metronome_enabled)
        if hasattr(self, "piano_roll"):
            display = {
                "show_other_tracks": self.settings.get("piano_roll", "show_other_tracks", True),
                "show_note_names": self.settings.get("piano_roll", "show_note_names", True),
                "show_c_octave_lines": self.settings.get("piano_roll", "show_c_octave_lines", True),
                "crosshair_hide_on_leave": self.settings.get("piano_roll", "crosshair_hide_on_leave", False),
                "show_bar_lines": self.settings.get("piano_roll", "show_bar_lines", True),
                "show_beat_lines": self.settings.get("piano_roll", "show_beat_lines", True),
                "show_subdivision_lines": self.settings.get("piano_roll", "show_subdivision_lines", True),
                "show_grid": self.settings.get("grid", "show_grid", True),
                "grid_opacity": self.settings.get("grid", "grid_opacity", 100),
                "active_note_color": self.settings.get("appearance", "active_note_color", "#419bd7"),
                "inactive_note_color": self.settings.get("appearance", "inactive_note_color", "#58758a"),
                "background_color": self.settings.get("appearance", "background_color", "#1f2228"),
                "playhead_color": self.settings.get("appearance", "playhead_color", "#f5504b"),
            }
            self.piano_roll.apply_display_preferences(display)
            self.piano_roll.set_tool(self.settings.get("editing", "default_tool", "cursor"))
            self.piano_roll.scene.default_note_length = max(1, int(self.settings.get("editing", "default_note_length", 120)))
            self.piano_roll.scene.snap_on_move = bool(self.settings.get("editing", "snap_on_move", True))
            self.piano_roll.scene.alt_ripple_resize = bool(self.settings.get("editing", "alt_ripple_resize", True))
            quant_label = self.settings.get("editing", "default_quantization", "1/4 拍")
            quant_index = self.quant_combo.findText(quant_label)
            if quant_index >= 0:
                self.quant_combo.setCurrentIndex(quant_index)
            self.piano_roll.set_snap_enabled(bool(self.settings.get("grid", "snap_enabled", True)))
        # 播放后端设置：默认保持原有 MIDI 输出；只有配置了有效 SoundFont 才启用 FluidSynth。
        requested_backend = self.settings.get("playback", "backend", "midi")
        if requested_backend == "fluidsynth":
            soundfont = self._configured_soundfont_path()
            if soundfont and Path(soundfont).is_file():
                was_playing = False
                try:
                    old_soundfont = str(Path(self.player.soundfont_path).expanduser().resolve()) if self.player.soundfont_path else ""
                    new_soundfont = str(Path(soundfont).expanduser().resolve())
                    was_playing = bool(self.player.playing and old_soundfont and old_soundfont != new_soundfont)
                    if was_playing:
                        self.player.pause()
                    gain = float(self.settings.get("playback", "fluid_gain_percent", 70)) / 100.0
                    self.player.initialize_fluidsynth(soundfont, gain, self._fluid_effect_settings())
                    self.player.set_backend("fluidsynth")
                    if was_playing:
                        self.player.play()
                except Exception as exc:
                    self.player.set_backend("midi")
                    self.settings.set("playback", "backend", "midi")
                    self.settings.save()
                    if was_playing:
                        self.player.play()
                    self.statusBar().showMessage(f"FluidSynth 初始化失败，已切回 MIDI：{exc}", 8000)
            else:
                self.player.set_backend("midi")
                self.settings.set("playback", "backend", "midi")
                self.settings.save()
                if hasattr(self, "statusBar"):
                    self.statusBar().showMessage("未找到 GM SoundFont，已使用原有 MIDI 输出。可在偏好设置中选择 .sf2/.sf3 文件。", 8000)
        else:
            self.player.set_backend("midi")
        # 若 FluidSynth 已初始化，设置窗口中的主音量与效果参数立即应用，
        # 不要求用户重新切换播放后端。
        try:
            self.player.set_fluidsynth_gain(
                float(self.settings.get("playback", "fluid_gain_percent", 70)) / 100.0)
            self.player.set_fluidsynth_effects(self._fluid_effect_settings())
        except Exception as exc:
            if hasattr(self, "statusBar"):
                self.statusBar().showMessage(f"FluidSynth 音效设置应用失败：{exc}", 7000)
        if hasattr(self, "backend_combo"):
            with QSignalBlocker(self.backend_combo):
                self.backend_combo.setCurrentIndex(max(0, self.backend_combo.findData(self.player.backend_mode)))

        theme = str(self.settings.get("appearance", "theme", "dark"))
        if theme == "system":
            palette = self.palette()
            is_light = palette.color(QPalette.ColorRole.Window).lightness() >= 128
        else:
            is_light = theme == "light"
        if is_light:
            self.setStyleSheet("QMainWindow, QWidget { background: #f2f2f2; color: #202020; } QLineEdit, QSpinBox, QComboBox, QListWidget { background: white; color: #202020; }")
        else:
            self.setStyleSheet("")
        shortcuts = self.settings.data.get("shortcuts", {})
        for action, key in [(getattr(self,"save_action",None),"save"),(getattr(self,"undo_action",None),"undo"),(getattr(self,"redo_action",None),"redo"),(getattr(self,"delete_action",None),"delete")]:
            if action and shortcuts.get(key): action.setShortcut(QKeySequence(shortcuts[key]))
        for action, key, default in (
            (getattr(self, "cursor_tool_action", None), "cursor_tool", "1"),
            (getattr(self, "pen_tool_action", None), "pen_tool", "2"),
            (getattr(self, "toggle_snap_action", None), "toggle_snap", "P"),
        ):
            if action:
                action.setShortcut(QKeySequence(shortcuts.get(key, default)))
        if hasattr(self, "play_pause_action"):
            self.play_pause_action.setShortcut(QKeySequence(shortcuts.get("play_pause", "Space")))
        if hasattr(self, "playback_speed_combo"):
            speed = float(self.settings.get("playback", "playback_speed", 1.0))
            index = self.playback_speed_combo.findData(speed)
            with QSignalBlocker(self.playback_speed_combo):
                self.playback_speed_combo.setCurrentIndex(max(0, index))
            self.player.set_playback_speed(float(self.playback_speed_combo.currentData() or 1.0))
            self.count_in_spin.setValue(max(0, min(8, int(self.settings.get("playback", "count_in_beats", 1)))))
            self.record_quantize_check.setChecked(bool(self.settings.get("playback", "record_quantize", True)))
            self.midi_monitor_check.setChecked(bool(self.settings.get("playback", "monitor_input", True)))
            self._refresh_midi_devices()

    def open_settings(self):
        dialog = SettingsDialog(self.settings, self)
        dialog.settingsApplied.connect(self._apply_preferences)
        if dialog.exec():
            self._apply_preferences()
            self.statusBar().showMessage("偏好设置已保存", 2500)

    def _create_actions(self):
        self.new_action = QAction("新建", self); self.new_action.setShortcut(QKeySequence.StandardKey.New)
        self.open_action = QAction("打开…", self); self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.save_action = QAction("保存", self); self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_as_action = QAction("另存为…", self); self.save_as_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.exit_action = QAction("退出", self); self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.play_pause_action = QAction("播放/暂停", self)
        self.play_pause_action.setShortcut(QKeySequence("Space"))
        self.play_pause_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.addAction(self.play_pause_action)
        self.play_pause_action.triggered.connect(self._toggle_playback)
        self.undo_action = self.undo_stack.createUndoAction(self, "撤销")
        self.redo_action = self.undo_stack.createRedoAction(self, "重做")
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.redo_action.setShortcut(QKeySequence.StandardKey.Redo)
        self.delete_action = QAction("删除选中音符", self); self.delete_action.setShortcut(QKeySequence("Delete"))
        self.cursor_tool_action = QAction("选择工具", self)
        self.pen_tool_action = QAction("画笔工具", self)
        self.toggle_snap_action = QAction("切换网格吸附", self)
        for action in (self.cursor_tool_action, self.pen_tool_action, self.toggle_snap_action):
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            self.addAction(action)
        self.cursor_tool_action.triggered.connect(lambda: self.piano_roll.set_tool("cursor"))
        self.pen_tool_action.triggered.connect(lambda: self.piano_roll.set_tool("pen"))
        # piano_roll 在 _create_central_ui() 中才创建；使用延迟查找，避免启动阶段访问未初始化属性。
        self.toggle_snap_action.triggered.connect(lambda: self.piano_roll.scene.toggle_snap())
        self.zoom_in_action = QAction("放大", self); self.zoom_in_action.setShortcut(QKeySequence("Ctrl+="))
        self.zoom_out_action = QAction("缩小", self); self.zoom_out_action.setShortcut(QKeySequence("Ctrl+-"))
        self.fit_pitch_action = QAction("自动适应音域", self)
        self.fit_pitch_action.triggered.connect(lambda: self.piano_roll.fit_pitch_range())
        self.vertical_zoom_in_action = QAction("垂直放大", self)
        self.vertical_zoom_in_action.triggered.connect(lambda: self.piano_roll._vertical_zoom(1.12, self.piano_roll.view.viewport().rect().center()))
        self.vertical_zoom_out_action = QAction("垂直缩小", self)
        self.vertical_zoom_out_action.triggered.connect(lambda: self.piano_roll._vertical_zoom(1 / 1.12, self.piano_roll.view.viewport().rect().center()))
        self.about_action = QAction("关于", self)
        self.settings_action = QAction("偏好设置…", self)
        self.new_action.triggered.connect(self.new_project)
        self.open_action.triggered.connect(self.open_project)
        self.save_action.triggered.connect(self.save_project)
        self.save_as_action.triggered.connect(self.save_project_as)
        self.exit_action.triggered.connect(self.close)
        self.delete_action.triggered.connect(self.delete_selected_note)
        self.zoom_in_action.triggered.connect(lambda: self.piano_roll.zoom_by_factor(1.15))
        self.zoom_out_action.triggered.connect(lambda: self.piano_roll.zoom_by_factor(1 / 1.15))
        self.about_action.triggered.connect(self.show_about)
        self.settings_action.triggered.connect(self.open_settings)

    def _create_menus(self):
        file_menu = self.menuBar().addMenu("文件")
        for action in (self.new_action, self.open_action, self.save_action, self.save_as_action):
            file_menu.addAction(action)
        self.recent_menu = file_menu.addMenu("最近打开的工程")
        file_menu.addSeparator(); file_menu.addAction(self.exit_action)
        edit_menu = self.menuBar().addMenu("编辑")
        edit_menu.addAction(self.undo_action); edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator(); edit_menu.addAction(self.delete_action)
        view_menu = self.menuBar().addMenu("视图")
        view_menu.addAction(self.zoom_in_action); view_menu.addAction(self.zoom_out_action)
        view_menu.addSeparator()
        view_menu.addAction(self.vertical_zoom_in_action); view_menu.addAction(self.vertical_zoom_out_action)
        view_menu.addAction(self.fit_pitch_action)
        tools_menu = self.menuBar().addMenu("工具")
        self.instrument_action = QAction("GM 乐器选择…", self)
        self.instrument_action.triggered.connect(self.open_instrument_dialog)
        tools_menu.addAction(self.instrument_action)
        self.tempo_action = QAction("速度事件编辑器…", self)
        self.tempo_action.triggered.connect(self.open_tempo_editor)
        tools_menu.addAction(self.tempo_action)
        settings_menu = self.menuBar().addMenu("设置")
        settings_menu.addAction(self.settings_action)
        help_menu = self.menuBar().addMenu("帮助")
        help_menu.addAction(self.about_action)

    def _create_toolbar(self):
        toolbar = QToolBar("主工具栏", self)
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        for action in (self.new_action, self.open_action, self.save_action):
            toolbar.addAction(action)
        toolbar.addSeparator()
        self.play_button = QToolButton(); self.play_button.setText("▶ 播放")
        self.pause_button = QToolButton(); self.pause_button.setText("Ⅱ 暂停")
        self.stop_button = QToolButton(); self.stop_button.setText("■ 停止")
        self.play_button.clicked.connect(self._start_playback)
        self.pause_button.clicked.connect(self._pause_transport)
        self.stop_button.clicked.connect(self._stop_transport)
        toolbar.addWidget(self.play_button); toolbar.addWidget(self.pause_button); toolbar.addWidget(self.stop_button)
        toolbar.addSeparator()
        self.loop_button = QToolButton(); self.loop_button.setText("循环"); self.loop_button.setCheckable(True)
        self.loop_button.toggled.connect(lambda checked: setattr(self.player, "loop_enabled", checked))
        self.metro_button = QToolButton(); self.metro_button.setText("节拍器"); self.metro_button.setCheckable(True)
        self.metro_button.toggled.connect(lambda checked: setattr(self.player, "metronome_enabled", checked))
        toolbar.addWidget(self.loop_button); toolbar.addWidget(self.metro_button)
        toolbar.addSeparator()
        toolbar.addWidget(QLabel(" 音源 "))
        self.backend_combo = QComboBox()
        self.backend_combo.addItem("MIDI 输出", "midi")
        self.backend_combo.addItem("FluidSynth", "fluidsynth")
        self.backend_combo.currentIndexChanged.connect(self._on_backend_combo_changed)
        toolbar.addWidget(self.backend_combo)
        self.instrument_button = QToolButton(); self.instrument_button.setText("乐器选择…")
        self.instrument_button.clicked.connect(self.open_instrument_dialog)
        toolbar.addWidget(self.instrument_button)
        toolbar.addSeparator()
        toolbar.addWidget(QLabel(" BPM "))
        self.bpm_spin = QSpinBox(); self.bpm_spin.setRange(20, 300); self.bpm_spin.setValue(self.project.tempo_bpm)
        self.bpm_spin.valueChanged.connect(self._on_bpm_changed)
        toolbar.addWidget(self.bpm_spin)
        toolbar.addWidget(QLabel(" 量化 "))
        self.quant_combo = QComboBox()
        self.quant_combo.addItem("1 拍", 480)
        self.quant_combo.addItem("1/2 拍", 240)
        self.quant_combo.addItem("1/4 拍", 120)
        self.quant_combo.addItem("1/8 拍", 60)
        self.quant_combo.addItem("1/16 拍", 30)
        self.quant_combo.currentIndexChanged.connect(self._on_quantization_changed)
        toolbar.addWidget(self.quant_combo)
        toolbar.addSeparator()
        self.cursor_tool_button = QToolButton(); self.cursor_tool_button.setText("选择 1")
        self.cursor_tool_button.setCheckable(True); self.cursor_tool_button.setChecked(True)
        self.pen_tool_button = QToolButton(); self.pen_tool_button.setText("画笔 2")
        self.pen_tool_button.setCheckable(True)
        self.cursor_tool_button.clicked.connect(lambda: self.piano_roll.set_tool("cursor"))
        self.pen_tool_button.clicked.connect(lambda: self.piano_roll.set_tool("pen"))
        toolbar.addWidget(self.cursor_tool_button); toolbar.addWidget(self.pen_tool_button)

        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        device_toolbar = QToolBar("MIDI 设备与录音", self)
        device_toolbar.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, device_toolbar)
        device_toolbar.addWidget(QLabel(" 输入 "))
        self.input_device_combo = QComboBox()
        self.input_device_combo.setMinimumWidth(170)
        self.input_device_combo.currentIndexChanged.connect(self._on_input_device_changed)
        device_toolbar.addWidget(self.input_device_combo)
        device_toolbar.addWidget(QLabel(" 输出 "))
        self.output_device_combo = QComboBox()
        self.output_device_combo.setMinimumWidth(170)
        self.output_device_combo.currentIndexChanged.connect(self._on_output_device_changed)
        device_toolbar.addWidget(self.output_device_combo)
        self.refresh_devices_button = QToolButton(); self.refresh_devices_button.setText("刷新设备")
        self.refresh_devices_button.clicked.connect(self._refresh_midi_devices)
        device_toolbar.addWidget(self.refresh_devices_button)
        device_toolbar.addSeparator()
        self.record_button = QToolButton(); self.record_button.setText("● 录音")
        self.record_button.setCheckable(True)
        self.record_button.toggled.connect(self._toggle_recording)
        device_toolbar.addWidget(self.record_button)
        self.record_routing_button = QToolButton(); self.record_routing_button.setText("通道路由…")
        self.record_routing_button.clicked.connect(self._open_record_routing_dialog)
        device_toolbar.addWidget(self.record_routing_button)
        device_toolbar.addWidget(QLabel(" 延迟补偿 ms "))
        self.record_latency_spin = QSpinBox()
        self.record_latency_spin.setRange(-500, 500)
        self.record_latency_spin.setSingleStep(5)
        self.record_latency_spin.setValue(int(self.settings.get("recording", "input_latency_ms", 0)))
        self.record_latency_spin.setToolTip(
            "正数：输入设备/驱动延迟较晚，录音事件向前校正；负数：向后移动。"
            "补偿按 Tempo Map 和当前播放倍率换算。")
        self.record_latency_spin.valueChanged.connect(
            lambda value: self._save_recording_setting("input_latency_ms", int(value)))
        device_toolbar.addWidget(self.record_latency_spin)
        self.punch_enabled_check = QCheckBox("Punch")
        self.punch_enabled_check.setChecked(bool(self.settings.get("recording", "punch_enabled", False)))
        self.punch_enabled_check.setToolTip("只录制指定 Tick 区间；播放从 Punch In 开始，到 Punch Out 结束。")
        self.punch_enabled_check.toggled.connect(
            lambda value: self._save_recording_setting("punch_enabled", bool(value)))
        device_toolbar.addWidget(self.punch_enabled_check)
        device_toolbar.addWidget(QLabel(" In "))
        self.punch_in_spin = QSpinBox(); self.punch_in_spin.setRange(0, 10000000)
        self.punch_in_spin.setFixedWidth(82)
        self.punch_in_spin.setValue(int(self.settings.get("recording", "punch_in_tick", 0)))
        self.punch_in_spin.valueChanged.connect(
            lambda value: self._save_recording_setting("punch_in_tick", int(value)))
        device_toolbar.addWidget(self.punch_in_spin)
        device_toolbar.addWidget(QLabel(" Out "))
        self.punch_out_spin = QSpinBox(); self.punch_out_spin.setRange(1, 10000000)
        self.punch_out_spin.setFixedWidth(82)
        self.punch_out_spin.setValue(int(self.settings.get("recording", "punch_out_tick", 7680)))
        self.punch_out_spin.valueChanged.connect(
            lambda value: self._save_recording_setting("punch_out_tick", int(value)))
        device_toolbar.addWidget(self.punch_out_spin)
        self.record_loop_check = QCheckBox("循环录音")
        self.record_loop_check.setChecked(bool(self.settings.get("recording", "loop_recording", False)))
        self.record_loop_check.setToolTip("启用后在 Punch 区间（或整个工程）循环，每轮作为独立 Take 录制。")
        self.record_loop_check.toggled.connect(
            lambda value: self._save_recording_setting("loop_recording", bool(value)))
        device_toolbar.addWidget(self.record_loop_check)
        self.record_take_label = QLabel("Take -")
        device_toolbar.addWidget(self.record_take_label)
        device_toolbar.addWidget(QLabel(" 预备拍 "))
        self.count_in_spin = QSpinBox(); self.count_in_spin.setRange(0, 8); self.count_in_spin.setValue(1)
        self.count_in_spin.setToolTip("录音开始前的预备拍数量；0 表示不倒数")
        self.count_in_spin.valueChanged.connect(lambda value: self._save_playback_setting("count_in_beats", int(value)))
        device_toolbar.addWidget(self.count_in_spin)
        self.record_quantize_check = QCheckBox("录音量化")
        self.record_quantize_check.setChecked(True)
        self.record_quantize_check.setToolTip("录制的音符起点和终点吸附到上方量化网格")
        self.record_quantize_check.toggled.connect(lambda value: self._save_playback_setting("record_quantize", bool(value)))
        device_toolbar.addWidget(self.record_quantize_check)
        self.midi_monitor_check = QCheckBox("实时监听")
        self.midi_monitor_check.setChecked(True)
        self.midi_monitor_check.setToolTip("将外部 MIDI 键盘演奏实时转发到当前播放后端")
        self.midi_monitor_check.toggled.connect(self._on_monitor_input_changed)
        device_toolbar.addWidget(self.midi_monitor_check)
        device_toolbar.addSeparator()
        device_toolbar.addWidget(QLabel(" 播放倍率 "))
        self.playback_speed_combo = QComboBox()
        for speed in (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0):
            self.playback_speed_combo.addItem(f"{speed:g}×", speed)
        self.playback_speed_combo.setCurrentIndex(2)
        self.playback_speed_combo.currentIndexChanged.connect(self._on_playback_speed_changed)
        device_toolbar.addWidget(self.playback_speed_combo)

    def _save_playback_setting(self, key: str, value):
        self.settings.set("playback", key, value)
        self.settings.save()

    def _save_recording_setting(self, key: str, value):
        self.settings.set("recording", key, value)
        self.settings.save()

    def _open_record_routing_dialog(self):
        routes = self.settings.get("recording", "channel_routes", {}) or {}
        dialog = RecordChannelRoutingDialog(self.project.tracks, routes, self)
        if dialog.exec():
            self.settings.set("recording", "channel_routes",
                              {str(ch): index for ch, index in dialog.selected_routes().items()})
            self.settings.save()
            self.statusBar().showMessage("MIDI 输入通道路由已保存；下次录音时生效。", 3500)

    def _refresh_midi_devices(self):
        """重新枚举 RtMidi 输入/输出端口，并尽量保留当前选择。"""
        input_names = self.player.list_input_names()
        output_names = self.player.list_output_names()
        preferred_input = str(self.settings.get("midi", "input_device", "") or "")
        preferred_output = str(self.settings.get("midi", "output_device", "") or "")
        if preferred_input not in input_names:
            preferred_input = self.player.input_name if self.player.input_name in input_names else ""
        if preferred_output not in output_names:
            preferred_output = self.player.output_name if self.player.output_name in output_names else ""
        if not preferred_output and output_names:
            preferred_output = output_names[0]

        with QSignalBlocker(self.input_device_combo):
            self.input_device_combo.clear()
            self.input_device_combo.addItem("不连接输入", "")
            for name in input_names:
                self.input_device_combo.addItem(name, name)
            self.input_device_combo.setCurrentIndex(max(0, self.input_device_combo.findData(preferred_input)))
        with QSignalBlocker(self.output_device_combo):
            self.output_device_combo.clear()
            self.output_device_combo.addItem("不连接输出", "")
            for name in output_names:
                self.output_device_combo.addItem(name, name)
            self.output_device_combo.setCurrentIndex(max(0, self.output_device_combo.findData(preferred_output)))

        chosen_input = self.input_device_combo.currentData() or ""
        if self._recording and chosen_input != self.player.input_name:
            self._stop_recording(self.player.tick_at_time(time.perf_counter()))
        if chosen_input != self.player.input_name:
            self._release_live_input_notes()
        try:
            self.player.select_input_device(chosen_input)
        except Exception as exc:
            self.statusBar().showMessage(f"MIDI 输入设备打开失败：{exc}", 7000)
            with QSignalBlocker(self.input_device_combo):
                current = self.player.input_name if self.player.input else ""
                self.input_device_combo.setCurrentIndex(max(0, self.input_device_combo.findData(current)))
        try:
            self.player.select_output_device(self.output_device_combo.currentData() or "")
        except Exception as exc:
            self.statusBar().showMessage(f"MIDI 输出设备打开失败：{exc}", 7000)
            with QSignalBlocker(self.output_device_combo):
                current = self.player.output_name if self.player.output else ""
                self.output_device_combo.setCurrentIndex(max(0, self.output_device_combo.findData(current)))
        self.settings.set("midi", "input_device", self.player.input_name if self.player.input else "")
        self.settings.set("midi", "output_device", self.player.output_name if self.player.output else "")
        self.settings.save()
        if not input_names and not output_names:
            self.statusBar().showMessage("没有检测到 RtMidi 设备；请确认已安装 python-rtmidi 并连接设备。", 7000)

    def _on_input_device_changed(self, _index):
        if not hasattr(self, "input_device_combo"):
            return
        if self._recording:
            self._stop_recording(self.player.tick_at_time(time.perf_counter()))
        self._release_live_input_notes()
        name = self.input_device_combo.currentData() or ""
        try:
            self.player.select_input_device(name)
            self.settings.set("midi", "input_device", name)
            self.settings.save()
        except Exception as exc:
            self.statusBar().showMessage(f"MIDI 输入设备切换失败：{exc}", 7000)
            with QSignalBlocker(self.input_device_combo):
                current = self.player.input_name if self.player.input else ""
                self.input_device_combo.setCurrentIndex(max(0, self.input_device_combo.findData(current)))

    def _on_output_device_changed(self, _index):
        if not hasattr(self, "output_device_combo"):
            return
        name = self.output_device_combo.currentData() or ""
        try:
            self.player.select_output_device(name)
            self.settings.set("midi", "output_device", name)
            self.settings.save()
        except Exception as exc:
            self.statusBar().showMessage(f"MIDI 输出设备切换失败：{exc}", 7000)
            with QSignalBlocker(self.output_device_combo):
                self.output_device_combo.setCurrentIndex(max(0, self.output_device_combo.findData(self.player.output_name)))

    def _on_playback_speed_changed(self, _index):
        speed = self.playback_speed_combo.currentData()
        if speed is None:
            return
        self.player.set_playback_speed(float(speed))
        self.settings.set("playback", "playback_speed", float(speed))
        self.settings.save()
        self.statusBar().showMessage(f"播放速度倍率：{float(speed):g}×（不改变工程 BPM）", 3000)

    def _toggle_recording(self, checked: bool):
        if checked:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        if self.player.input is None:
            QMessageBox.warning(self, "无法开始录音", "请先在工具栏选择并连接 MIDI 输入设备。")
            with QSignalBlocker(self.record_button):
                self.record_button.setChecked(False)
            return
        if self._recording:
            return
        if self.player.playing:
            self.player._update_position()
            self.player.pause()
        elif self.player.current_tick >= self.project.length_ticks():
            self.player.seek(0)

        punch_enabled = self.punch_enabled_check.isChecked()
        punch_start = int(self.punch_in_spin.value())
        punch_end = int(self.punch_out_spin.value())
        if punch_enabled and punch_end <= punch_start:
            QMessageBox.warning(self, "录音范围无效", "Punch Out 必须大于 Punch In。")
            with QSignalBlocker(self.record_button):
                self.record_button.setChecked(False)
            return

        self._release_live_input_notes()
        self._recording = True
        self._record_active = False
        self._record_track_index = max(0, min(self._selected_track_index, len(self.project.tracks) - 1))
        self._record_track_ref = self.project.tracks[self._record_track_index]
        configured_routes = self.settings.get("recording", "channel_routes", {}) or {}
        self._record_route_tracks = {}
        for channel_text, track_index in configured_routes.items():
            try:
                channel, index = int(channel_text), int(track_index)
                if 0 <= channel <= 15 and 0 <= index < len(self.project.tracks):
                    self._record_route_tracks[channel] = self.project.tracks[index]
            except (TypeError, ValueError):
                continue
        self._record_open_notes.clear()
        self._record_controller_buffers.clear()
        self._record_raw_buffers.clear()
        self._record_open_sustain.clear()
        existing_orders = [
            int(event.order) for track in self.project.tracks for event in track.raw_events
        ] + [
            int(event.source_order) for track in self.project.tracks
            for event in track.controller_events
            if getattr(event, "source_order", None) is not None
        ] + [
            int(order) for track in self.project.tracks for note in track.notes
            for order in (getattr(note, "source_on_order", None),
                          getattr(note, "source_off_order", None))
            if order is not None
        ]
        self._record_source_order = max(existing_orders, default=0)
        self._record_take_count = 0
        self._record_take_index = 1
        self._record_macro_open = False
        self._record_quantize_enabled = self.record_quantize_check.isChecked()
        self._record_quantize_grid = self._record_grid()
        self._record_punch_range = (punch_start, punch_end) if punch_enabled else None

        self._record_previous_loop_settings = (
            bool(self.player.loop_enabled),
            int(self.player.loop_start_tick),
            self.player.loop_end_tick,
        )
        if punch_enabled:
            range_start, range_end = punch_start, punch_end
            self.player.seek(range_start)
        else:
            range_start = 0 if self.record_loop_check.isChecked() else max(0, self.player.current_tick)
            range_end = self.project.length_ticks()
            if self.record_loop_check.isChecked():
                self.player.seek(range_start)
        self.player.set_loop_range(range_start, range_end)
        self.player.loop_enabled = bool(self.record_loop_check.isChecked())
        self._begin_record_take()

        beats = self.count_in_spin.value()
        self.record_button.setText("预备拍…" if beats else "录音中…")
        description = (f"Punch：{range_start}–{range_end} Tick" if punch_enabled
                       else f"从 Tick {range_start} 开始")
        self.statusBar().showMessage(
            f"录音准备中：{description}；{ '循环录音' if self.record_loop_check.isChecked() else '单轮录音' }",
            4000)
        self.player.start_count_in(beats, self._activate_recording)

    def _begin_record_take(self):
        self._record_take_index = max(1, int(self._record_take_index))
        self.record_take_label.setText(f"Take {self._record_take_index}")

    def _activate_recording(self):
        if not self._recording:
            return
        self._record_active = True
        self.record_button.setText(f"■ 结束录音 · Take {self._record_take_index}")
        self.player.recording_mode = True
        self.player.play()
        track_name = self._record_track_ref.name if self._record_track_ref is not None else "未知轨道"
        route_count = len(self._record_route_tracks)
        self.statusBar().showMessage(
            f"正在录音：{track_name}；{route_count} 条输入通道路由；当前 Take {self._record_take_index}。",
            5000)

    def _ensure_record_macro(self):
        if not self._record_macro_open:
            self.undo_stack.beginMacro(f"MIDI 录音 Take {self._record_take_index}")
            self._record_macro_open = True

    def _record_tick_for_timestamp(self, timestamp: float) -> int:
        tick = self.player.tick_at_time(timestamp)
        return compensate_input_latency_tick(
            self.project, tick,
            float(self.settings.get("recording", "input_latency_ms", 0)),
            self.player.playback_speed,
        )

    def _record_tick_in_range(self, tick: int) -> bool:
        if self._record_punch_range is None:
            return True
        start, end = self._record_punch_range
        return start <= int(tick) <= end

    def _buffer_for_track(self, buffer, track_ref):
        return buffer.setdefault(id(track_ref), [track_ref, []])[1]

    def _record_controller_message(self, message, timestamp: float, input_channel: int):
        track_ref = self._record_route_tracks.get(input_channel, self._record_track_ref)
        if track_ref is None or not any(item is track_ref for item in self.project.tracks):
            return
        tick = self._record_tick_for_timestamp(timestamp)
        if not self._record_tick_in_range(tick):
            return
        target_channel = int(track_ref.channel)
        self._record_source_order += 1
        source_order = self._record_source_order
        msg_type = getattr(message, "type", "")
        if msg_type == "control_change":
            control = int(message.control)
            kind = {1: "cc1", 7: "cc7", 10: "cc10", 11: "cc11", 64: "sustain"}.get(control)
            if kind is not None:
                value = (127 if int(message.value) >= 64 else 0) if kind == "sustain" else int(message.value)
                event = self.project.create_controller_event(
                    tick, kind, value, channel=target_channel, source_order=source_order)
                self._buffer_for_track(self._record_controller_buffers, track_ref).append(event)
                sustain_key = (id(track_ref), target_channel)
                if kind == "sustain":
                    if value >= 64:
                        self._record_open_sustain[sustain_key] = (track_ref, target_channel)
                    else:
                        self._record_open_sustain.pop(sustain_key, None)
                return
        elif msg_type == "pitchwheel":
            event = self.project.create_controller_event(
                tick, "pitch_bend", int(message.pitch) + 8192,
                channel=target_channel, source_order=source_order)
            self._buffer_for_track(self._record_controller_buffers, track_ref).append(event)
            return

        # 任意 CC、Aftertouch、Polyphonic Key Pressure、Program Change 等不丢弃，
        # 仍以原始 MIDI Channel Message 保存；消息通道映射到目标工程轨道的通道。
        routed_message = message
        if hasattr(message, "channel"):
            routed_message = message.copy(channel=target_channel, time=0)
        event = self.project.create_raw_event(
            track_ref, tick, routed_message, order=source_order, append=False)
        self._buffer_for_track(self._record_raw_buffers, track_ref).append(event)

    def _flush_record_take(self, end_tick: int):
        """结束当前 Take：封闭未松开的音符，并将控制器/原始事件作为可撤销宏提交。"""
        range_end = self._record_punch_range[1] if self._record_punch_range else max(0, int(end_tick))
        closing_tick = min(max(0, int(end_tick)), range_end)
        had_content = False
        for key, pending in list(self._record_open_notes.items()):
            while pending:
                start_tick, velocity, track_ref, pitch, source_on_order = pending.popleft()
                self._record_source_order += 1
                self._commit_recorded_note(
                    track_ref, pitch, velocity, start_tick, max(start_tick + 1, closing_tick),
                    source_on_order=source_on_order,
                    source_off_order=self._record_source_order)
                had_content = True
            self._record_open_notes.pop(key, None)

        self._release_live_input_notes(closing_tick)

        # 若仍有未闭合的 Sustain（例如没有监听状态的输入路径），再补发 CC64=0。
        # 工程在后续播放时一直保持延音踏板状态。
        for track_ref, channel in tuple(self._record_open_sustain.values()):
            self._record_source_order += 1
            release_event = self.project.create_controller_event(
                closing_tick, "sustain", 0, channel=channel,
                source_order=self._record_source_order)
            self._buffer_for_track(self._record_controller_buffers, track_ref).append(release_event)
        self._record_open_sustain.clear()

        for _key, (track_ref, events) in list(self._record_controller_buffers.items()):
            if not events or not any(item is track_ref for item in self.project.tracks):
                continue
            old_events = copy.deepcopy(track_ref.controller_events)
            new_events = old_events + copy.deepcopy(events)
            self._ensure_record_macro()
            self.undo_stack.push(TrackControllerEventsCommand(
                self.project, track_ref, old_events, new_events, self.refresh_after_command))
            had_content = True

        for _key, (track_ref, events) in list(self._record_raw_buffers.items()):
            if not events or not any(item is track_ref for item in self.project.tracks):
                continue
            old_events = copy.deepcopy(track_ref.raw_events)
            new_events = old_events + copy.deepcopy(events)
            self._ensure_record_macro()
            self.undo_stack.push(TrackRawEventsCommand(
                self.project, track_ref, old_events, new_events, self.refresh_after_command))
            had_content = True

        self._record_controller_buffers.clear()
        self._record_raw_buffers.clear()
        had_content = had_content or self._record_macro_open
        if self._record_macro_open:
            self.undo_stack.endMacro()
            self._record_macro_open = False
        if had_content:
            self._record_take_count += 1
        return had_content

    def _on_record_looped(self, loop_start_tick: int):
        if not self._recording or not self._record_active:
            return
        loop_end = (self._record_punch_range[1] if self._record_punch_range
                    else self.player.loop_end_tick or self.project.length_ticks())
        self._flush_record_take(loop_end)
        self._record_take_index += 1
        self._begin_record_take()
        self.record_button.setText(f"■ 结束录音 · Take {self._record_take_index}")
        self.statusBar().showMessage(
            f"循环录音：已完成 {self._record_take_count} 个 Take，正在录制 Take {self._record_take_index}。",
            3000)

    def _on_record_range_finished(self, end_tick: int):
        if self._recording:
            self._stop_recording(end_tick)

    def _stop_recording(self, end_tick: int | None = None):
        if not self._recording:
            return
        if self.player.counting_in:
            self.player.cancel_count_in()
        tick = self.player.tick_at_time(time.perf_counter()) if end_tick is None else max(0, int(end_tick))
        self._flush_record_take(tick)
        self._record_active = False
        self._recording = False
        self.player.recording_mode = False
        if self._record_previous_loop_settings is not None:
            old_enabled, old_start, old_end = self._record_previous_loop_settings
            self.player.loop_enabled = old_enabled
            self.player.set_loop_range(old_start, old_end)
            self._record_previous_loop_settings = None
        self._record_punch_range = None
        self._record_route_tracks.clear()
        self._record_track_ref = None
        with QSignalBlocker(self.record_button):
            self.record_button.setChecked(False)
        self.record_button.setText("● 录音")
        self.record_take_label.setText(
            f"{self._record_take_count} 个 Take" if self._record_take_count else "Take -")
        self.statusBar().showMessage(
            f"录音结束：完成 {self._record_take_count} 个 Take；每轮 Take 均可单独撤销/重做。",
            5000)

    def _on_count_in_beat(self, current: int, total: int):
        if self._recording:
            self.statusBar().showMessage(f"预备拍：{current}/{total}")

    def _on_count_in_finished(self):
        if self._recording:
            self.statusBar().showMessage("预备拍结束，开始录音…", 2000)

    def _on_playback_finished(self):
        if self._recording:
            self._stop_recording(self.project.length_ticks())

    def _stop_transport(self):
        if self._recording:
            self._stop_recording(self.player.tick_at_time(time.perf_counter()))
        reset = bool(self.settings.get("playback", "stop_returns_to_zero", True))
        self.player.stop(reset_position=reset)

    def _pause_transport(self):
        if self._recording:
            self._stop_recording(self.player.tick_at_time(time.perf_counter()))
        self.player.pause()

    def _record_grid(self) -> int:
        value = self.quant_combo.currentData() if hasattr(self, "quant_combo") else 120
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            return 120

    def _quantize_recorded_range(self, start_tick: int, end_tick: int) -> tuple[int, int]:
        return quantize_note_range(start_tick, end_tick, self._record_quantize_grid,
                                   self._record_quantize_enabled)

    def _commit_recorded_note(self, track_ref, pitch: int, velocity: int,
                              start_tick: int, end_tick: int,
                              release_velocity: int = 0,
                              source_on_order: int | None = None,
                              source_off_order: int | None = None):
        if track_ref is None or not any(item is track_ref for item in self.project.tracks):
            return
        start, duration = self._quantize_recorded_range(start_tick, end_tick)
        note = self.project.create_note(
            start, duration, pitch, velocity, channel=int(track_ref.channel),
            source_on_order=source_on_order, source_off_order=source_off_order,
            release_velocity=max(0, min(127, int(release_velocity))))
        self._ensure_record_macro()
        self.undo_stack.push(AddNoteToTrackCommand(
            self.project, track_ref, note, self.refresh_after_command))

    def _release_live_input_notes(self, record_tick: int | None = None):
        """释放监听音符与延音踏板；录音中途关闭监听时同步录入 Sustain Off。"""
        for key, queued in list(self._live_input_channels.items()):
            pitch = int(key[1])
            while queued:
                try:
                    channel, _program = queued.popleft()
                    self.player.send_live_note(pitch, 0, channel, False)
                except (AttributeError, TypeError, ValueError):
                    break
        self._live_input_channels.clear()
        for channel in tuple(self._live_input_sustain_channels):
            try:
                self.player.send_live_message(mido.Message(
                    "control_change", channel=int(channel), control=64, value=0))
            except (AttributeError, TypeError, ValueError):
                pass
        self._live_input_sustain_channels.clear()

        # 实时监听关闭或输入设备断开时，不能只释放监听输出；录音工程也要在
        # 此刻记录 Sustain Off，不能等到 Take 结束才延长踏板状态。
        if self._recording and self._record_active and self._record_open_sustain:
            release_tick = (max(0, int(record_tick)) if record_tick is not None
                            else self._record_tick_for_timestamp(time.perf_counter()))
            if self._record_punch_range is not None:
                release_tick = min(release_tick, self._record_punch_range[1])
            for track_ref, channel in tuple(self._record_open_sustain.values()):
                if not any(item is track_ref for item in self.project.tracks):
                    continue
                self._record_source_order += 1
                event = self.project.create_controller_event(
                    release_tick, "sustain", 0, channel=channel,
                    source_order=self._record_source_order)
                self._buffer_for_track(self._record_controller_buffers, track_ref).append(event)
            self._record_open_sustain.clear()

    def _on_monitor_input_changed(self, checked: bool):
        self._save_playback_setting("monitor_input", bool(checked))
        if not checked:
            tick = (self._record_tick_for_timestamp(time.perf_counter())
                    if self._recording and self._record_active else None)
            self._release_live_input_notes(tick)

    def _record_target_track_for_channel(self, input_channel: int):
        if self._recording:
            track = self._record_route_tracks.get(int(input_channel), self._record_track_ref)
        else:
            if not self.project.tracks:
                return None
            index = max(0, min(self._selected_track_index, len(self.project.tracks) - 1))
            track = self.project.tracks[index]
        return track if any(item is track for item in self.project.tracks) else None

    def _on_midi_input_message(self, message, timestamp: float):
        """在 GUI 线程处理 MIDI 输入；RtMidi 回调线程不直接访问工程或控件。"""
        message_type = str(getattr(message, "type", ""))
        if not self.project.tracks:
            return
        input_channel = max(0, min(15, int(getattr(message, "channel", 0))))
        target_track = self._record_target_track_for_channel(input_channel)
        if target_track is None:
            return
        target_channel = int(target_track.channel)
        is_note_message = message_type in ("note_on", "note_off")
        if is_note_message:
            incoming_velocity = int(getattr(message, "velocity", 0))
            is_note_on = message_type == "note_on" and incoming_velocity > 0
            pitch = max(0, min(127, int(message.note)))
            key = (input_channel, pitch)
            monitored = self._live_input_channels.get(key)
            if is_note_on:
                if self.midi_monitor_check.isChecked():
                    self.player.send_live_note(
                        pitch, incoming_velocity, target_channel, True,
                        program=int(target_track.program))
                    self._live_input_channels[key].append(
                        (target_channel, int(target_track.program)))
            else:
                if monitored:
                    monitor_channel, _program = monitored.popleft()
                    self.player.send_live_note(pitch, 0, monitor_channel, False)
                    if not monitored:
                        self._live_input_channels.pop(key, None)

            if not self._recording or not self._record_active:
                return
            event_tick = self._record_tick_for_timestamp(timestamp)
            self._record_source_order += 1
            source_order = self._record_source_order
            if is_note_on:
                if self._record_tick_in_range(event_tick):
                    self._record_open_notes[key].append((
                        event_tick, max(1, min(127, incoming_velocity)),
                        target_track, pitch, source_order))
            else:
                pending = self._record_open_notes.get(key)
                if pending:
                    start_tick, velocity, track_ref, recorded_pitch, source_on_order = pending.popleft()
                    if not pending:
                        self._record_open_notes.pop(key, None)
                    if self._record_punch_range is not None:
                        event_tick = min(event_tick, self._record_punch_range[1])
                    self._commit_recorded_note(
                        track_ref, recorded_pitch, velocity, start_tick, event_tick,
                        release_velocity=max(0, min(127, int(getattr(message, "velocity", 0)))),
                        source_on_order=source_on_order,
                        source_off_order=source_order)
            return

        # CC / Pitch Bend / Aftertouch 等在实时监听开启时也转发到路由目标通道。
        if self.midi_monitor_check.isChecked():
            routed_message = message
            if hasattr(message, "channel"):
                routed_message = message.copy(channel=target_channel, time=0)
            self.player.send_live_message(routed_message)
            if message_type == "control_change" and int(message.control) == 64:
                if int(message.value) >= 64:
                    self._live_input_sustain_channels.add(target_channel)
                else:
                    self._live_input_sustain_channels.discard(target_channel)

        if self._recording and self._record_active:
            self._record_controller_message(message, timestamp, input_channel)

    def _create_central_ui(self):
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(6, 6, 6, 6)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.track_panel = TrackPanel(self.project, splitter)
        self.piano_roll = PianoRollWidget(self.project, self.undo_stack, self.refresh_after_command, splitter)
        splitter.addWidget(self.track_panel)
        splitter.addWidget(self.piano_roll)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([245, 1000])
        layout.addWidget(splitter, 1)

        velocity_row = QHBoxLayout()
        velocity_row.addWidget(QLabel("选中音符力度 Velocity："))
        self.velocity_slider = QSlider(Qt.Orientation.Horizontal)
        self.velocity_slider.setRange(1, 127)
        self.velocity_slider.setValue(100)
        self.velocity_slider.setMaximumWidth(360)
        self.velocity_label = QLabel("100")
        self.velocity_slider.sliderPressed.connect(self._velocity_pressed)
        self.velocity_slider.valueChanged.connect(lambda value: self.velocity_label.setText(str(value)))
        self.velocity_slider.sliderReleased.connect(self._velocity_released)
        velocity_row.addWidget(self.velocity_slider)
        velocity_row.addWidget(self.velocity_label)
        velocity_row.addStretch(1)
        layout.addLayout(velocity_row)
        self.setCentralWidget(central)
        self._on_quantization_changed()

    def _update_title(self):
        path = Path(self.project.file_path).name if self.project.file_path else "未命名"
        dirty = " *" if self.is_dirty() else ""
        self.setWindowTitle(f"Xuan MIDI Editor — {path}{dirty}")

    def _replace_project(self, project: MidiProject):
        if self._recording:
            self._stop_recording(self.player.tick_at_time(time.perf_counter()))
        self.player.stop()
        # 工程中的既有轨道通道来自 MIDI 文件；default_channel 只决定之后新增轨道的起始分配。
        project.default_channel = max(1, min(16, int(
            self.settings.get("midi", "default_channel", 1)))) - 1
        self.project = project
        self._project_dirty = False
        self.undo_stack.clear()
        self.undo_stack.setClean()
        self.track_panel.set_project(project)
        self.piano_roll.set_project(project)
        self._refresh_quantization_options()
        self.player.set_project(project)
        self._selected_track_index = 0
        if project.tracks:
            self.track_panel.list_widget.setCurrentRow(0)
            self.piano_roll.set_track(0)
        with QSignalBlocker(self.bpm_spin):
            self.bpm_spin.setValue(project.tempo_bpm)
        self._restore_project_view(project.file_path)
        self._update_title()
        self._on_note_selected(None)

    def refresh_after_command(self):
        """撤销栈命令执行后延迟刷新，避免在图元鼠标事件中立即销毁当前图元。"""
        if not self._refresh_queued:
            self._refresh_queued = True
            QTimer.singleShot(0, self._refresh_after_command_now)

    def _refresh_after_command_now(self):
        self._refresh_queued = False
        selected = self.track_panel.list_widget.currentRow() if hasattr(self, "track_panel") else 0
        if self._preferred_track_index is not None:
            selected = self._preferred_track_index
            self._preferred_track_index = None
        self.track_panel.refresh(selected)
        self.piano_roll.set_project(self.project)
        if self.project.tracks:
            self._selected_track_index = max(0, min(selected, len(self.project.tracks) - 1))
            self.piano_roll.set_track(self._selected_track_index)
        self._on_note_selected(None)
        # 音符编辑/撤销/重做后，若正在播放则从当前播放位置重建事件队列，
        # 使刚刚修改的音符无需暂停即可参与后续播放。
        self.player.refresh_live_mix()
        self._update_title()

    def _on_track_selected(self, index: int):
        self._selected_track_index = index
        self.piano_roll.set_track(index)
        self._on_note_selected(None)

    def _on_cross_track_note_requested(self, index: int, note_id: int):
        """响应钢琴卷帘 Ctrl+点击其他轨道音符，同步左侧轨道列表。"""
        if 0 <= index < len(self.project.tracks):
            self.track_panel.list_widget.setCurrentRow(index)
            # setCurrentRow 会同步切换 Scene；具体音符由 Scene 随后恢复选择。
            self._selected_track_index = index

    def _add_track(self):
        channel = self.project.next_track_channel()
        index = len(self.project.tracks)
        palette = ["#d66b75", "#d49a55", "#b6a34d", "#72a66b", "#4fa99b",
                   "#4f9dbb", "#668bd0", "#8b79c7", "#b176bd", "#bd7892",
                   "#9a8a72", "#7e9b9a", "#a58bca", "#c18465", "#7193b5"]
        track = TrackData(name=f"Track {index + 1}", channel=channel,
                          color=palette[index % len(palette)])
        self._preferred_track_index = index
        self.undo_stack.push(AddTrackCommand(self.project, track, self.refresh_after_command))
        shared = [i + 1 for i, item in enumerate(self.project.tracks[:-1])
                  if int(item.channel) == channel]
        if shared:
            self.statusBar().showMessage(
                f"已创建轨道：MIDI 通道 {channel + 1} 已被轨道 {', '.join(map(str, shared))} 共用。", 5000)

    def _on_tracks_reordered(self, order):
        order = [int(i) for i in order]
        if len(order) != len(self.project.tracks) or sorted(order) != list(range(len(self.project.tracks))):
            self.track_panel.refresh()
            return
        current_item = self.track_panel.list_widget.currentItem()
        selected_old_index = (current_item.data(Qt.ItemDataRole.UserRole)
                              if current_item is not None else None)
        new_selected = order.index(selected_old_index) if selected_old_index in order else 0
        self._preferred_track_index = new_selected
        self.undo_stack.push(ReorderTracksCommand(self.project, order, self.refresh_after_command))

    def _delete_track(self, index: int):
        if len(self.project.tracks) <= 1:
            return
        if self._recording and 0 <= index < len(self.project.tracks):
            deleting_track = self.project.tracks[index]
            routed = deleting_track is self._record_track_ref or any(
                item is deleting_track for item in self._record_route_tracks.values())
            if routed:
                self._stop_recording(self.player.tick_at_time(time.perf_counter()))
                self.statusBar().showMessage(
                    "录音目标轨道已结束录音，现在可以删除。", 4000)
        self.undo_stack.push(DeleteTrackCommand(self.project, index, self.refresh_after_command))

    def _refresh_quantization_options(self):
        tpb = self.project.ticks_per_beat
        values = [("1 拍", tpb), ("1/2 拍", max(1, tpb // 2)),
                  ("1/4 拍", max(1, tpb // 4)), ("1/8 拍", max(1, tpb // 8)),
                  ("1/16 拍", max(1, tpb // 16))]
        with QSignalBlocker(self.quant_combo):
            self.quant_combo.clear()
            for label, ticks in values:
                self.quant_combo.addItem(label, ticks)
            self.quant_combo.setCurrentIndex(2)
        self._on_quantization_changed()

    def _on_quantization_changed(self, *_):
        ticks = self.quant_combo.currentData() or max(1, self.project.ticks_per_beat // 4)
        self.piano_roll.set_quantization(int(ticks))

    def _on_bpm_changed(self, value: int):
        self.project.tempo_bpm = value
        self.player.set_bpm(value)
        self._project_dirty = True
        self._update_title()

    def _on_track_properties_change_requested(self, index: int, old_values: dict, new_values: dict):
        if not 0 <= index < len(self.project.tracks):
            return
        new_channel = int(new_values.get("channel", 0))
        old_channel = int(old_values.get("channel", 0))
        if old_values == new_values:
            return
        shared_tracks = [i + 1 for i, track in enumerate(self.project.tracks)
                         if i != index and int(track.channel) == new_channel]
        channel_level_fields = ("program", "volume", "pan")
        channel_level_changed = any(old_values.get(key) != new_values.get(key)
                                    for key in channel_level_fields)
        if shared_tracks and channel_level_changed:
            self.statusBar().showMessage(
                f"提示：当前轨道与轨道 {', '.join(map(str, shared_tracks))} 共用 MIDI 通道 {new_channel + 1}；"
                "音色、音量和声像等通道级设置可能相互影响。", 6000)
        self._preferred_track_index = index
        self.undo_stack.push(TrackPropertiesCommand(
            self.project, index, old_values, new_values, self.refresh_after_command))

    def _on_track_properties_changed(self, _index: int):
        # 兼容旧调用入口；属性编辑统一通过 TrackPropertiesCommand。
        self._project_dirty = True
        if self.player.playing:
            self.player.refresh_live_mix()
        self._update_title()

    def _start_playback(self):
        if self._recording and not self._record_active:
            self.player.cancel_count_in()
            self._activate_recording()
            return
        self.piano_roll._resume_follow()
        self._skip_follow_once = True
        self.player.play()
        self._skip_follow_once = False
        if (self.player.playing
                and self.settings.get("piano_roll", "follow_playhead", True)
                and self.settings.get("playback", "follow_during_playback", True)
                and self.settings.get("piano_roll", "follow_mode", "edge") != "off"):
            # 只在播放头确实位于视口外时定位；可见时不改变当前视图。
            self.piano_roll.ensure_playhead_visible(self.player.current_tick)

    def _toggle_playback(self):
        if self.player.playing:
            self._pause_transport()
        else:
            self._start_playback()

    def _fluid_effect_settings(self):
        get = self.settings.get
        return {
            "reverb_enabled": bool(get("playback", "fluid_reverb_enabled", True)),
            "reverb_room_size": int(get("playback", "fluid_reverb_room_size", 20)) / 100.0,
            "reverb_damping": int(get("playback", "fluid_reverb_damping", 0)) / 100.0,
            "reverb_width": float(get("playback", "fluid_reverb_width", 100)),
            "reverb_level": int(get("playback", "fluid_reverb_level", 70)) / 100.0,
            "chorus_enabled": bool(get("playback", "fluid_chorus_enabled", True)),
            "chorus_voices": int(get("playback", "fluid_chorus_voices", 3)),
            "chorus_level": int(get("playback", "fluid_chorus_level", 35)) / 100.0,
            "chorus_speed": int(get("playback", "fluid_chorus_speed_tenths", 30)) / 10.0,
            "chorus_depth": int(get("playback", "fluid_chorus_depth_tenths_ms", 80)) / 10.0,
            "chorus_waveform": str(get("playback", "fluid_chorus_waveform", "sine")),
        }

    def _configured_soundfont_path(self):
        configured = str(self.settings.get("playback", "soundfont_path", "") or "").strip()
        if configured and Path(configured).is_file():
            return configured
        bundled = Path(__file__).resolve().parent / "soundfonts" / "GeneralUser-GS.sf2"
        if bundled.is_file():
            self.settings.set("playback", "soundfont_path", str(bundled))
            return str(bundled)
        return configured

    def _sync_backend_combo(self, mode: str):
        if hasattr(self, "backend_combo"):
            with QSignalBlocker(self.backend_combo):
                self.backend_combo.setCurrentIndex(max(0, self.backend_combo.findData(mode)))

    def _on_backend_combo_changed(self, _index):
        if not hasattr(self, "backend_combo"):
            return
        mode = self.backend_combo.currentData() or "midi"
        try:
            if mode == "fluidsynth":
                # 先暂停旧后端，避免加载大型 SoundFont 时旧 MIDI 仍继续播放。
                if self.player.playing:
                    self.player.pause()
                soundfont = self._configured_soundfont_path()
                if not soundfont or not Path(soundfont).is_file():
                    soundfont, _ = QFileDialog.getOpenFileName(
                        self, "选择 GM SoundFont", "",
                        "SoundFont 文件 (*.sf2 *.sf3);;所有文件 (*.*)")
                    if not soundfont:
                        with QSignalBlocker(self.backend_combo):
                            self.backend_combo.setCurrentIndex(max(0, self.backend_combo.findData(self.player.backend_mode)))
                        return
                    self.settings.set("playback", "soundfont_path", soundfont)
                gain = float(self.settings.get("playback", "fluid_gain_percent", 70)) / 100.0
                self.player.initialize_fluidsynth(soundfont, gain, self._fluid_effect_settings())
            self.player.set_backend(mode)
            self.settings.set("playback", "backend", mode)
            self.settings.save()
            self.statusBar().showMessage("播放后端已切换；播放头位置已保留，请按播放继续。", 4000)
        except Exception as exc:
            QMessageBox.warning(self, "切换播放后端失败", str(exc))
            with QSignalBlocker(self.backend_combo):
                self.backend_combo.setCurrentIndex(max(0, self.backend_combo.findData(self.player.backend_mode)))

    def _on_ruler_tempo_edit_started(self):
        """时间标尺开始直接编辑速度事件；先暂停并记住播放状态/位置。"""
        if getattr(self, "_ruler_tempo_edit_state", None) is not None:
            return
        was_playing = bool(self.player.playing)
        if was_playing:
            self.player.pause()
        self._ruler_tempo_edit_state = {
            "was_playing": was_playing,
            "tick": int(self.player.current_tick),
            "old_changes": list(self.project.tempo_changes),
        }

    def _on_ruler_tempo_edit_finished(self, changed: bool):
        state = getattr(self, "_ruler_tempo_edit_state", None)
        if state is None:
            return
        if changed:
            new_changes = sorted({int(t): int(us) for t, us in self.project.tempo_changes}.items())
            old_changes = sorted({int(t): int(us) for t, us in state["old_changes"]}.items())
            if not old_changes or old_changes[0][0] != 0:
                old_changes.insert(0, (0, 500000))
            if not new_changes or new_changes[0][0] != 0:
                new_changes.insert(0, (0, 500000))
            if new_changes != old_changes:
                # 先恢复旧状态，再由 QUndoStack.push() 执行 redo，确保编辑成为一条命令。
                self.project.tempo_changes = list(old_changes)
                self.project.tempo_bpm = max(1, round(60_000_000 / old_changes[0][1]))
                self.undo_stack.push(TempoMapCommand(
                    self.project, old_changes, new_changes,
                    self._on_tempo_map_command_changed, "编辑速度事件"))
        self.player.current_tick = int(state["tick"])
        self.player.positionChanged.emit(self.player.current_tick)
        self._ruler_tempo_edit_state = None
        if state["was_playing"]:
            self.player.play()

    def _on_tempo_map_command_changed(self):
        """Tempo Map 命令的统一回调，供执行、撤销和重做使用。"""
        if not self.project.tempo_changes:
            self.project.tempo_changes = [(0, 500000)]
        self.project.tempo_changes = sorted(
            {int(t): int(us) for t, us in self.project.tempo_changes}.items())
        if self.project.tempo_changes[0][0] != 0:
            self.project.tempo_changes.insert(0, (0, 500000))
        self.project.tempo_bpm = max(
            1, round(60_000_000 / max(1, self.project.tempo_changes[0][1])))
        self.player.bpm = self.project.tempo_bpm
        with QSignalBlocker(self.bpm_spin):
            self.bpm_spin.setValue(self.project.tempo_bpm)
        self.piano_roll.ruler.update()
        self.player.refresh_live_mix()
        # Tempo Map 已纳入 QUndoStack；不设置独立 dirty 标记，撤销回保存点后应恢复干净状态。
        self._update_title()
        self.statusBar().showMessage("速度事件已更新（可使用 Ctrl+Z / Ctrl+Y 撤销和重做）", 3000)

    def open_tempo_editor(self):
        """打开 Tempo Map 编辑器；确认后的整体修改作为一条撤销命令。"""
        was_playing = self.player.playing
        if was_playing:
            self.player.pause()
        saved_tick = self.player.current_tick
        old_changes = list(self.project.tempo_changes)
        dialog = TempoEditorDialog(self.project, saved_tick, self)
        if dialog.exec():
            new_changes = sorted({int(t): int(us) for t, us in self.project.tempo_changes}.items())
            if not new_changes or new_changes[0][0] != 0:
                new_changes.insert(0, (0, 500000))
            old_normalized = sorted({int(t): int(us) for t, us in old_changes}.items())
            if not old_normalized or old_normalized[0][0] != 0:
                old_normalized.insert(0, (0, 500000))
            if new_changes != old_normalized:
                self.project.tempo_changes = list(old_normalized)
                self.project.tempo_bpm = max(1, round(60_000_000 / old_normalized[0][1]))
                self.undo_stack.push(TempoMapCommand(
                    self.project, old_normalized, new_changes,
                    self._on_tempo_map_command_changed, "编辑速度事件（对话框）"))
        else:
            self.project.tempo_changes = list(old_changes)
        self.player.current_tick = saved_tick
        self.player.positionChanged.emit(saved_tick)
        if was_playing:
            self.player.play()

    def open_instrument_dialog(self):
        index = self._selected_track_index
        if not 0 <= index < len(self.project.tracks):
            return
        soundfont = self._configured_soundfont_path()
        use_fluidsynth = self.player.backend_mode == "fluidsynth"
        if use_fluidsynth and (not soundfont or not Path(soundfont).is_file()):
            soundfont, _ = QFileDialog.getOpenFileName(
                self, "选择 GM SoundFont", "",
                "SoundFont 文件 (*.sf2 *.sf3);;所有文件 (*.*)")
            if not soundfont:
                return
            self.settings.set("playback", "soundfont_path", soundfont)
            self.settings.save()
        interrupt_playback = bool(self.settings.get("playback", "interrupt_playback_on_instrument_select", True))
        was_playing = self.player.playing
        if was_playing and interrupt_playback:
            self.player.pause()
        if use_fluidsynth:
            try:
                gain = float(self.settings.get("playback", "fluid_gain_percent", 70)) / 100.0
                self.player.initialize_fluidsynth(soundfont, gain, self._fluid_effect_settings())
            except Exception as exc:
                QMessageBox.warning(self, "FluidSynth 初始化失败", str(exc))
                if was_playing and interrupt_playback:
                    self._start_playback()
                return
        dialog = InstrumentDialog(
            self.player, self.project.tracks[index], index, soundfont or "",
            self._apply_instrument_to_track, interrupt_playback, self
        )
        dialog.exec()
        if was_playing and interrupt_playback:
            self._start_playback()

    def _apply_instrument_to_track(self, track_index: int, program: int):
        if not 0 <= track_index < len(self.project.tracks):
            return
        track = self.project.tracks[track_index]
        shared_tracks = [i + 1 for i, other in enumerate(self.project.tracks)
                         if i != track_index and int(other.channel) == int(track.channel)]
        if shared_tracks and int(track.program) != max(0, min(127, int(program))):
            QMessageBox.warning(self, "轨道共享 MIDI 通道",
                f"当前轨道与轨道 {', '.join(map(str, shared_tracks))} 共用 MIDI 通道 {int(track.channel) + 1}。\n"
                "请先为当前轨道分配独立通道，再修改音色。")
            return
        old_values = TrackPropertiesCommandSnapshot(track)
        new_values = dict(old_values)
        new_values["program"] = max(0, min(127, int(program)))
        self._preferred_track_index = track_index
        self.undo_stack.push(TrackPropertiesCommand(
            self.project, track_index, old_values, new_values, self.refresh_after_command))
        self.statusBar().showMessage(
            f"已将轨道 {track_index + 1} 的音色设为：{GM_PROGRAMS_ZH[new_values['program']]}（{GM_PROGRAMS[new_values['program']]}）", 3000)

    def _sync_tool_buttons(self, tool: str):
        with QSignalBlocker(self.cursor_tool_button), QSignalBlocker(self.pen_tool_button):
            self.cursor_tool_button.setChecked(tool == "cursor")
            self.pen_tool_button.setChecked(tool == "pen")

    def _on_snap_changed(self, enabled: bool):
        self.statusBar().showMessage(
            "网格吸附：开启（P 切换）" if enabled else "网格吸附：关闭（P 切换）", 2000
        )

    def _on_note_selected(self, note):
        if note is None:
            self._selected_note_id = None
            self.statusBar().showMessage("未选择音符")
            return
        self._selected_note_id = note.note_id
        with QSignalBlocker(self.velocity_slider):
            self.velocity_slider.setValue(note.velocity)
        self.velocity_label.setText(str(note.velocity))
        beat = note.start / self.project.ticks_per_beat
        self.statusBar().showMessage(
            f"音符：{note_name_safe(note.pitch)}  |  起点：{beat:.2f} 拍  |  长度：{note.duration} tick  |  Velocity：{note.velocity}")

    def _velocity_pressed(self):
        # 力度滑块作用于当前选中的全部音符；命令在释放时一次性提交。
        return

    def _velocity_released(self):
        self.piano_roll.scene.set_selected_velocity(self.velocity_slider.value())

    def delete_selected_note(self):
        self.piano_roll.scene.delete_selected_notes()

    def _preview_keyboard_note(self, pitch: int):
        self._stop_keyboard_preview()
        if not self.project.tracks:
            return
        track_index = max(0, min(self._selected_track_index, len(self.project.tracks) - 1))
        track = self.project.tracks[track_index]
        soundfont = self._configured_soundfont_path()
        try:
            self.player.preview_note(track.program, track.channel, int(pitch), 100,
                                     soundfont, restore_program=track.program)
            self._keyboard_preview_pitch = int(pitch)
            self._keyboard_preview_channel = int(track.channel)
            self._keyboard_preview_program = int(track.program)
            self._keyboard_preview_timer.start(1200)
        except Exception as exc:
            self._keyboard_preview_pitch = None
            self.statusBar().showMessage(f"键盘试听失败：{exc}", 4000)

    def _stop_keyboard_preview_timeout(self):
        self._stop_keyboard_preview(self._keyboard_preview_pitch)

    def _stop_keyboard_preview(self, pitch=None):
        self._keyboard_preview_timer.stop()
        active = self._keyboard_preview_pitch
        if active is None:
            return
        if pitch is not None and int(pitch) != active:
            return
        channel = self._keyboard_preview_channel
        program = self._keyboard_preview_program
        try:
            if channel is not None:
                self.player.stop_preview(channel, active, restore_program=program)
        except Exception:
            pass
        self._keyboard_preview_pitch = None
        self._keyboard_preview_channel = None
        self._keyboard_preview_program = None

    def _update_position_status(self, tick: int):
        bar, beat = self.project.bar_beat_position(tick)
        seconds = self.project.tick_to_seconds(tick)
        self.piano_roll.set_playhead(tick)
        if self._skip_follow_once:
            self._skip_follow_once = False
        elif self.player.playing and not self.piano_roll.follow_suspended and self.settings.get("piano_roll", "follow_playhead", True) and self.settings.get("playback", "follow_during_playback", True):
            self.piano_roll.follow_playhead(tick, self.settings.get("piano_roll", "follow_mode", "edge"),
                                            int(self.settings.get("piano_roll", "follow_trigger_percent", 85)))
        self.statusBar().showMessage(f"播放位置：{bar} 小节 / {beat:.2f} 拍    时间：{seconds:.2f} s")

    def new_project(self):
        if not self._confirm_save_changes():
            return
        self._capture_project_view()
        self.settings.save()
        default_channel = max(1, min(16, int(self.settings.get("midi", "default_channel", 1)))) - 1
        project = MidiProject(default_channel=default_channel)
        project.tempo_bpm = int(self.settings.get("playback", "default_bpm", 120))
        project.set_tempo_at_tick(0, project.tempo_bpm)
        self._replace_project(project)
        QTimer.singleShot(0, self._reset_initial_piano_roll_view)

    def open_project(self):
        filename, _ = QFileDialog.getOpenFileName(self, "打开 MIDI", "", "MIDI 文件 (*.mid *.midi)")
        if not filename:
            return
        if not self._confirm_save_changes():
            return
        try:
            self._capture_project_view()
            project = MidiProject(); project.load(filename)
            self._replace_project(project)
            self._remember_recent_file(filename)
            self.statusBar().showMessage(f"已打开：{filename}", 4000)
        except Exception as exc:
            QMessageBox.critical(self, "打开失败", f"无法读取 MIDI 文件：\n{exc}")

    def save_project(self):
        if not self.project.file_path:
            return self.save_project_as()
        try:
            self.project.save(self.project.file_path)
            self.undo_stack.setClean(); self._project_dirty = False
            self.recovery.clear(); self._remember_recent_file(self.project.file_path)
            self._update_title(); self.statusBar().showMessage("保存成功", 2500)
            return True
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"无法保存 MIDI 文件：\n{exc}")
            return False

    def save_project_as(self):
        filename, _ = QFileDialog.getSaveFileName(self, "另存为 MIDI", "untitled.mid", "MIDI 文件 (*.mid *.midi)")
        if not filename:
            return False
        if not Path(filename).suffix:
            filename += ".mid"
        try:
            self.project.save(filename)
            self.undo_stack.setClean(); self._project_dirty = False
            self.recovery.clear(); self._remember_recent_file(filename)
            self._update_title(); self.statusBar().showMessage(f"已保存：{filename}", 3500)
            return True
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"无法保存 MIDI 文件：\n{exc}")
            return False

    def _confirm_save_changes(self) -> bool:
        if not self.is_dirty():
            return True
        if not self.settings.get("general", "confirm_on_close", True):
            self.recovery.clear()
            return True
        box = QMessageBox(self)
        box.setWindowTitle("工程尚未保存")
        box.setText("当前工程存在尚未保存的修改，是否保存？")
        save_btn = box.addButton("保存", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton("不保存", QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_btn); box.exec()
        clicked = box.clickedButton()
        if clicked is save_btn:
            return bool(self.save_project())
        if clicked is discard_btn:
            self.recovery.clear()
            return True
        return False

    def show_about(self):
        QMessageBox.about(self, "关于", "Xuan MIDI Editor V0.9.0（开发中）\n基于 PyQt6、mido、python-rtmidi、pygame 和可选 FluidSynth。\n\n钢琴卷帘支持音符编辑；下方控制器轨道支持 Velocity、CC1、CC7、CC10、CC11、Pitch Bend 和 Sustain Pedal。\nMIDI 录音支持 Note On/Off、CC1/7/10/11/64、Pitch Bend、Aftertouch、输入通道路由、输入延迟补偿、Punch In/Out 和循环 Take。\n循环的每轮录音可独立撤销/重做；Take 选择与合并管理仍在开发中。\nCtrl + 鼠标滚轮缩放时间轴；Ctrl + Shift + 鼠标滚轮缩放音高行高。")

    def closeEvent(self, event):
        if self._recording:
            self._stop_recording(self.player.tick_at_time(time.perf_counter()))
        if not self._confirm_save_changes():
            event.ignore(); return
        # 先保存最后一次视图状态，再阻止退出阶段的 Qt 信号回调访问已销毁对象。
        self._view_capture_timer.stop()
        self._capture_project_view()
        try:
            from PyQt6.QtCore import QByteArray
            self.settings.set("general", "window_geometry", bytes(self.saveGeometry().toBase64()).decode("ascii"))
            self.settings.save()
        except Exception as exc:
            self.statusBar().showMessage(f"保存偏好设置失败：{exc}", 5000)
        self._closing = True
        try:
            self.undo_stack.cleanChanged.disconnect(self._on_undo_clean_changed)
        except (TypeError, RuntimeError):
            pass
        self.autosave_timer.stop()
        self.player.close()
        event.accept()


def note_name_safe(pitch: int) -> str:
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    return f"{names[pitch % 12]}{pitch // 12 - 1}"
