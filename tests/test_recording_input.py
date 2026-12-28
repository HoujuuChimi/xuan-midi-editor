"""V0.9 MIDI input recording integration tests (offscreen Qt, no hardware)."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
_TEST_HOME = tempfile.TemporaryDirectory(prefix="xuan-midi-recording-tests-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TEST_HOME.name, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TEST_HOME.name, "data")

import mido
from PyQt6.QtWidgets import QApplication

from player import MidiPlayer
from midi_model import MidiProject
from main_window import MainWindow
from recording_dialogs import RecordChannelRoutingDialog


_APP = QApplication.instance() or QApplication([])


class RecordingInputIntegrationTests(unittest.TestCase):
    def setUp(self):
        patches = [
            patch.object(MidiPlayer, "_open_midi_output",
                         lambda self: self._set_output_status("CI: MIDI output mocked")),
            patch.object(MidiPlayer, "_init_metronome", lambda self: None),
            patch.object(MidiPlayer, "list_input_names", classmethod(lambda cls: [])),
            patch.object(MidiPlayer, "list_output_names", classmethod(lambda cls: [])),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.window = MainWindow()
        self.addCleanup(self._close_window)
        _APP.processEvents()
        self.window.settings.set("general", "confirm_on_close", False)
        self.window.midi_monitor_check.setChecked(False)
        self.track_a = self.window.project.tracks[0]
        self.window.project.add_track("Routed Track")
        self.track_b = self.window.project.tracks[1]
        self._prepare_recording()

    def _close_window(self):
        if getattr(self, "window", None) is not None:
            try:
                self.window.settings.set("general", "confirm_on_close", False)
                self.window.close()
                _APP.processEvents()
            except RuntimeError:
                pass

    def _prepare_recording(self):
        window = self.window
        window.settings.set("recording", "input_latency_ms", 0)
        window._recording = True
        window._record_active = True
        window._record_track_ref = self.track_a
        window._record_route_tracks = {1: self.track_b}
        window._record_punch_range = None
        window._record_take_index = 1
        window._record_take_count = 0
        window._record_macro_open = False
        window._record_source_order = 0
        window._record_open_notes.clear()
        window._record_controller_buffers.clear()
        window._record_raw_buffers.clear()
        window._record_open_sustain.clear()
        window._record_quantize_enabled = False
        window._record_quantize_grid = 120
        window._record_previous_loop_settings = None
        window.player.recording_mode = True
        window.player.tick_at_time = lambda _timestamp=None: 480

    def test_channel_routing_dialog_returns_selected_track_indices(self):
        dialog = RecordChannelRoutingDialog(self.window.project.tracks)
        self.assertEqual(len(dialog.route_controls), 16)
        self.assertEqual(dialog.selected_routes(), {})

        channel_two = dialog.route_controls[1]
        channel_two.setCurrentIndex(channel_two.findData(1))
        channel_sixteen = dialog.route_controls[15]
        channel_sixteen.setCurrentIndex(channel_sixteen.findData(0))
        self.assertEqual(dialog.selected_routes(), {1: 1, 15: 0})
        dialog.close()

    def test_note_events_follow_input_channel_route_and_keep_track_channel(self):
        self.window.player.tick_at_time = lambda timestamp=None: 480 if timestamp == 1.0 else 960
        self.window._on_midi_input_message(
            mido.Message("note_on", channel=1, note=64, velocity=91), 1.0)
        self.window._on_midi_input_message(
            mido.Message("note_off", channel=1, note=64, velocity=23), 2.0)

        self.assertEqual(self.track_a.notes, [])
        self.assertEqual(len(self.track_b.notes), 1)
        note = self.track_b.notes[0]
        self.assertEqual((note.start, note.duration, note.pitch, note.velocity),
                         (480, 480, 64, 91))
        self.assertEqual(note.channel, self.track_b.channel)
        self.assertEqual(note.release_velocity, 23)

        self.window._stop_recording(960)
        self.assertEqual(self.window._record_take_count, 1)
        self.assertTrue(self.window.undo_stack.canUndo())
        self.assertIn("Take 1", self.window.undo_stack.text(self.window.undo_stack.count() - 1))

    def test_same_tick_note_and_controller_source_order_is_preserved(self):
        self.window.player.tick_at_time = lambda _timestamp=None: 480
        self.window._on_midi_input_message(
            mido.Message("note_on", channel=1, note=65, velocity=87), 1.0)
        self.window._on_midi_input_message(
            mido.Message("control_change", channel=1, control=1, value=42), 1.1)
        self.window.player.tick_at_time = lambda _timestamp=None: 960
        self.window._on_midi_input_message(
            mido.Message("note_off", channel=1, note=65, velocity=19), 2.0)

        self.assertEqual(len(self.track_b.notes), 1)  # Note Off commits immediately to the take macro.
        self.window._stop_recording(960)
        note = self.track_b.notes[0]
        controller = next(event for event in self.track_b.controller_events if event.kind == "cc1")
        self.assertEqual(note.source_on_order, 1)
        self.assertEqual(controller.source_order, 2)
        self.assertEqual(note.source_off_order, 3)

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "same_tick_record_order.mid"
            self.window.project.save(str(path))
            midi = mido.MidiFile(str(path))
        source_track = next(
            track for track in midi.tracks
            if any(msg.type == "track_name" and msg.name == "Routed Track" for msg in track)
        )
        absolute_tick = 0
        tick_480_types = []
        for message in source_track:
            absolute_tick += int(message.time)
            if absolute_tick == 480 and message.type in ("note_on", "control_change"):
                if message.type == "note_on" and message.note == 65:
                    tick_480_types.append("note_on")
                elif message.type == "control_change" and message.control == 1:
                    tick_480_types.append("cc1")
        self.assertEqual(tick_480_types, ["note_on", "cc1"])

    def test_cc_pitch_bend_aftertouch_and_unknown_cc_are_recorded(self):
        messages = [
            mido.Message("control_change", channel=1, control=1, value=37),
            mido.Message("control_change", channel=1, control=64, value=88),
            mido.Message("pitchwheel", channel=1, pitch=-2048),
            mido.Message("aftertouch", channel=1, value=55),
            mido.Message("polytouch", channel=1, note=67, value=72),
            mido.Message("control_change", channel=1, control=74, value=99),
            mido.Message("control_change", channel=1, control=0, value=2),
        ]
        for message in messages:
            self.window._on_midi_input_message(message, 1.0)

        self.assertEqual(self.track_a.controller_events, [])
        self.assertEqual(len(self.window._record_controller_buffers[id(self.track_b)][1]), 3)
        self.assertEqual(len(self.window._record_raw_buffers[id(self.track_b)][1]), 4)

        self.window._stop_recording(480)
        kinds = [(event.kind, event.value, event.channel)
                 for event in self.track_b.controller_events]
        self.assertIn(("cc1", 37, self.track_b.channel), kinds)
        self.assertIn(("sustain", 127, self.track_b.channel), kinds)
        self.assertIn(("sustain", 0, self.track_b.channel), kinds)
        self.assertEqual(
            [value for kind, value, _channel in kinds if kind == "sustain"],
            [127, 0],
        )
        self.assertIn(("pitch_bend", 6144, self.track_b.channel), kinds)
        raw_types = [event.message["type"] for event in self.track_b.raw_events]
        self.assertEqual(raw_types, ["aftertouch", "polytouch", "control_change", "control_change"])
        self.assertEqual(
            [event.message.get("control") for event in self.track_b.raw_events
             if event.message["type"] == "control_change"],
            [74, 0],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "recorded_controllers.mid"
            self.window.project.save(str(path))
            restored = MidiProject()
            restored.load(str(path))
        restored_track = next(track for track in restored.tracks if track.name == "Routed Track")
        self.assertTrue(any(event.kind == "cc1" for event in restored_track.controller_events))
        self.assertTrue(any(event.message["type"] == "aftertouch" for event in restored_track.raw_events))
        self.assertTrue(any(event.message.get("control") == 74 for event in restored_track.raw_events))

    def test_live_sustain_is_released_when_monitoring_is_disabled(self):
        self.window.midi_monitor_check.setChecked(True)
        sent = []
        self.window.player.send_live_message = sent.append

        self.window._on_midi_input_message(
            mido.Message("control_change", channel=1, control=64, value=127), 1.0)
        self.assertIn(self.track_b.channel, self.window._live_input_sustain_channels)
        self.assertEqual([(msg.control, msg.value) for msg in sent], [(64, 127)])

        self.window.midi_monitor_check.setChecked(False)
        self.assertEqual(self.window._live_input_sustain_channels, set())
        self.assertEqual([(msg.control, msg.value) for msg in sent], [(64, 127), (64, 0)])

        buffered = self.window._record_controller_buffers[id(self.track_b)][1]
        self.assertEqual(
            [(event.kind, event.value) for event in buffered],
            [("sustain", 127), ("sustain", 0)],
        )
        self.window._stop_recording(480)
        self.assertEqual(
            [event.value for event in self.track_b.controller_events if event.kind == "sustain"],
            [127, 0],
        )

    def test_input_latency_compensation_and_punch_filtering_apply_to_controllers(self):
        self.window.settings.set("recording", "input_latency_ms", 100)
        self.window._record_punch_range = (300, 450)
        self.window.player.tick_at_time = lambda _timestamp=None: 480

        self.window._on_midi_input_message(
            mido.Message("control_change", channel=1, control=1, value=10), 1.0)
        buffered = self.window._record_controller_buffers[id(self.track_b)][1]
        self.assertEqual(buffered[0].tick, 384)

        self.window._record_punch_range = (420, 600)
        self.window._on_midi_input_message(
            mido.Message("control_change", channel=1, control=1, value=20), 1.0)
        # The same event compensates to Tick 384, outside the updated Punch In.
        self.assertEqual(len(buffered), 1)

        self.window._stop_recording(450)
        self.assertEqual([event.value for event in self.track_b.controller_events], [10])


class RecordingLoopTransportTests(unittest.TestCase):
    def setUp(self):
        self.player_patches = [
            patch.object(MidiPlayer, "_open_midi_output",
                         lambda self: self._set_output_status("CI: MIDI output mocked")),
            patch.object(MidiPlayer, "_init_metronome", lambda self: None),
        ]
        for item in self.player_patches:
            item.start()
            self.addCleanup(item.stop)
        self.player = MidiPlayer(MidiProject())
        self.addCleanup(self.player.close)

    def test_loop_range_restarts_at_punch_in_tick(self):
        self.player.set_loop_range(240, 960)
        self.player.loop_enabled = True
        self.player.recording_mode = True
        self.player.playing = True
        self.player._update_position = lambda: setattr(self.player, "current_tick", 960)
        calls = []
        self.player._start_from_tick = lambda tick, rebuild_events=True: calls.append(
            (tick, rebuild_events))
        looped = []
        self.player.looped.connect(looped.append)

        self.player._on_timer()

        self.assertEqual(calls, [(240, False)])
        self.assertEqual(looped, [240])

    def test_punch_out_emits_recording_range_finished_without_looping(self):
        self.player.set_loop_range(300, 900)
        self.player.loop_enabled = False
        self.player.recording_mode = True
        self.player.playing = True
        self.player._update_position = lambda: setattr(self.player, "current_tick", 900)
        self.player._all_notes_off = lambda: None
        finished = []
        self.player.recordingRangeFinished.connect(finished.append)

        self.player._on_timer()

        self.assertEqual(finished, [900])
        self.assertFalse(self.player.playing)
        self.assertEqual(self.player.current_tick, 900)


if __name__ == "__main__":
    unittest.main()
