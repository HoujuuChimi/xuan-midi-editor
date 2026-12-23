"""Controller automation MIDI import/export regression tests (requires mido)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import mido

from midi_model import MidiProject


class ControllerMidiRoundTripTests(unittest.TestCase):
    def test_all_supported_controller_types_round_trip(self):
        project = MidiProject()
        track = project.tracks[0]
        track.name = "Controller Test"
        track.notes.append(project.create_note(240, 480, 64, 93))
        source = [
            (0, "cc1", 12),
            (120, "cc7", 96),
            (240, "cc10", 32),
            (360, "cc11", 88),
            (480, "pitch_bend", 16383),
            (600, "sustain", 127),
            (720, "sustain", 0),
            (960, "pitch_bend", 8192),
        ]
        for tick, kind, value in source:
            track.controller_events.append(project.create_controller_event(tick, kind, value))

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "controller_test.mid"
            project.save(str(path))
            restored = MidiProject()
            restored.load(str(path))

        restored_events = [(event.tick, event.kind, event.value)
                           for event in restored.tracks[0].controller_events]
        # CC7/CC10 baseline messages are also serialized at Tick 0 as track properties.
        expected = [
            (0, "cc7", 100), (0, "cc10", 64),
            (0, "cc1", 12), (120, "cc7", 96), (240, "cc10", 32),
            (360, "cc11", 88), (480, "pitch_bend", 16383),
            (600, "sustain", 127), (720, "sustain", 0),
            (960, "pitch_bend", 8192),
        ]
        self.assertEqual(restored_events, expected)
        self.assertEqual([(n.start, n.duration, n.pitch, n.velocity)
                          for n in restored.tracks[0].notes], [(240, 480, 64, 93)])
        self.assertGreaterEqual(restored.length_ticks(), 960)

    def test_pitch_bend_uses_signed_midi_wire_range(self):
        project = MidiProject()
        project.tracks[0].controller_events.extend([
            project.create_controller_event(0, "pitch_bend", 0),
            project.create_controller_event(120, "pitch_bend", 8192),
            project.create_controller_event(240, "pitch_bend", 16383),
        ])
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "pitch_bend.mid"
            project.save(str(path))
            midi = mido.MidiFile(str(path))
        bend_values = [message.pitch for message in midi.tracks[0] if message.type == "pitchwheel"]
        self.assertEqual(bend_values, [-8192, 0, 8191])


if __name__ == "__main__":
    unittest.main()
