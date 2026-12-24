"""V0.8.1 MIDI compatibility and event-order regression tests."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import mido

from midi_model import MidiProject


def absolute_messages(track):
    tick = 0
    result = []
    for message in track:
        tick += int(message.time)
        if message.type != "end_of_track":
            result.append((tick, message.copy(time=0)))
    return result


def raw_signature(track):
    result = []
    for event in track.raw_events:
        data = dict(event.message)
        message_type = data.pop("type")
        data.pop("time", None)
        for key, value in list(data.items()):
            if isinstance(value, list):
                data[key] = tuple(value)
        result.append((event.tick, message_type, tuple(sorted(data.items()))))
    return result


class MidiCompatibilityRoundTripTests(unittest.TestCase):
    def _make_source_file(self, path: Path):
        midi = mido.MidiFile(type=1, ticks_per_beat=480)

        conductor = mido.MidiTrack()
        midi.tracks.append(conductor)
        conductor.extend([
            mido.MetaMessage("track_name", name="Conductor", time=0),
            mido.MetaMessage("set_tempo", tempo=500000, time=0),
            mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0),
            mido.MetaMessage("set_tempo", tempo=400000, time=960),
            mido.MetaMessage("time_signature", numerator=3, denominator=4, time=960),
            mido.MetaMessage("time_signature", numerator=6, denominator=8, time=1440),
        ])

        track = mido.MidiTrack()
        midi.tracks.append(track)
        track.extend([
            mido.MetaMessage("track_name", name="Instrument Track", time=0),
            mido.Message("control_change", channel=0, control=0, value=1, time=0),
            mido.Message("control_change", channel=0, control=32, value=2, time=0),
            mido.Message("program_change", channel=0, program=10, time=0),
            mido.Message("note_on", channel=0, note=60, velocity=92, time=0),
            mido.Message("note_on", channel=1, note=67, velocity=80, time=0),
            mido.Message("control_change", channel=1, control=74, value=33, time=120),
            mido.Message("program_change", channel=0, program=20, time=0),
            mido.Message("aftertouch", channel=0, value=45, time=120),
            mido.Message("polytouch", channel=1, note=67, value=55, time=0),
            mido.Message("pitchwheel", channel=0, pitch=-1024, time=120),
            mido.Message("sysex", data=[1, 2, 3, 4], time=120),
            mido.Message("note_off", channel=0, note=60, velocity=37, time=0),
            mido.Message("note_off", channel=1, note=67, velocity=10, time=0),
            mido.MetaMessage("lyrics", text="preserve lyric", time=0),
            mido.MetaMessage("marker", text="section A", time=240),
            mido.Message("control_change", channel=0, control=7, value=76, time=240),
            mido.Message("note_off", channel=1, note=70, velocity=19, time=240),
        ])
        midi.save(path)

    def test_preserves_channels_program_bank_unknown_cc_aftertouch_sysex_and_meta(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_path = Path(temp_dir) / "source.mid"
            round_trip_path = Path(temp_dir) / "round_trip.mid"
            self._make_source_file(source_path)

            project = MidiProject()
            project.load(str(source_path))
            instrument = next(track for track in project.tracks if track.name == "Instrument Track")

            self.assertEqual(
                [(note.pitch, note.channel, note.velocity, note.release_velocity)
                 for note in instrument.notes],
                [(60, 0, 92, 37), (67, 1, 80, 10)],
            )
            self.assertEqual(instrument.volume, 100)
            self.assertEqual(
                [(event.tick, event.message["type"], event.message.get("control"),
                  event.message.get("value"), event.message.get("program"))
                 for event in instrument.raw_events
                 if event.message["type"] in ("program_change", "control_change")],
                [
                    (0, "control_change", 0, 1, None),
                    (0, "control_change", 32, 2, None),
                    (0, "program_change", None, None, 10),
                    (120, "control_change", 74, 33, None),
                    (120, "program_change", None, None, 20),
                ],
            )
            self.assertIn((960, "cc7", 76), [
                (event.tick, event.kind, event.value) for event in instrument.controller_events
            ])
            raw_types = {event.message["type"] for event in instrument.raw_events}
            self.assertTrue({"sysex", "aftertouch", "polytouch", "lyrics", "marker", "note_off"}.issubset(raw_types))

            project.save(str(round_trip_path))
            restored = MidiProject()
            restored.load(str(round_trip_path))
            restored_track = next(track for track in restored.tracks if track.name == "Instrument Track")

            self.assertEqual(
                [(note.pitch, note.channel, note.velocity, note.release_velocity)
                 for note in restored_track.notes],
                [(60, 0, 92, 37), (67, 1, 80, 10)],
            )
            self.assertEqual(raw_signature(restored_track), raw_signature(instrument))

            program_events = [
                (event.tick, event.message.get("channel"), event.message.get("program"))
                for event in restored_track.raw_events
                if event.message["type"] == "program_change"
            ]
            self.assertEqual(program_events, [(0, 0, 10), (120, 0, 20)])

    def test_preserves_tempo_and_multiple_time_signature_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_path = Path(temp_dir) / "meter.mid"
            round_trip_path = Path(temp_dir) / "meter_round_trip.mid"
            self._make_source_file(source_path)

            project = MidiProject()
            project.load(str(source_path))
            self.assertEqual(project.tempo_changes, [(0, 500000), (960, 400000)])
            self.assertEqual(
                project.time_signature_changes,
                [(0, 4, 4), (1920, 3, 4), (3360, 6, 8)],
            )
            self.assertEqual(project.bar_beat_position(1920), (2, 1.0))
            self.assertEqual(project.bar_beat_position(3360), (3, 1.0))
            self.assertEqual(project.bar_beat_position(3600), (3, 2.0))
            self.assertIn((3360, True, 3, 1), list(project.iter_meter_ticks(1920, 3600)))
            self.assertGreaterEqual(project.length_ticks(), 3360)

            project.save(str(round_trip_path))
            restored = MidiProject()
            restored.load(str(round_trip_path))
            self.assertEqual(restored.time_signature_changes, project.time_signature_changes)
            self.assertEqual(restored.tempo_changes, project.tempo_changes)

    def test_source_event_order_is_preserved_for_same_tick_state_events(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_path = Path(temp_dir) / "same_tick.mid"
            output_path = Path(temp_dir) / "same_tick_out.mid"
            midi = mido.MidiFile(type=1, ticks_per_beat=480)
            track = mido.MidiTrack()
            midi.tracks.append(track)
            track.extend([
                mido.Message("control_change", channel=0, control=0, value=2, time=0),
                mido.Message("control_change", channel=0, control=32, value=4, time=0),
                mido.Message("program_change", channel=0, program=31, time=0),
                mido.Message("control_change", channel=0, control=1, value=99, time=0),
                mido.Message("note_on", channel=0, note=64, velocity=85, time=0),
                mido.Message("note_off", channel=0, note=64, velocity=23, time=240),
            ])
            midi.save(source_path)

            project = MidiProject()
            project.load(str(source_path))
            project.save(str(output_path))
            output = mido.MidiFile(str(output_path))
            messages = [(tick, msg.type, getattr(msg, "control", None),
                         getattr(msg, "program", None), getattr(msg, "note", None))
                        for tick, msg in absolute_messages(output.tracks[0])
                        if msg.type == "program_change"
                        or (msg.type == "control_change" and msg.control in (0, 1, 32))
                        or msg.type in ("note_on", "note_off")]
            original_order = [
                (0, "control_change", 0, None, None),
                (0, "control_change", 32, None, None),
                (0, "program_change", None, 31, None),
                (0, "control_change", 1, None, None),
                (0, "note_on", None, None, 64),
                (240, "note_off", None, None, 64),
            ]
            self.assertEqual(messages, original_order)

    def test_rejects_midi_type_two_instead_of_merging_independent_sequences(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "type2.mid"
            midi = mido.MidiFile(type=2, ticks_per_beat=480)
            midi.tracks.append(mido.MidiTrack([
                mido.Message("note_on", note=60, velocity=80, time=0),
                mido.Message("note_off", note=60, velocity=0, time=480),
            ]))
            midi.tracks.append(mido.MidiTrack([
                mido.Message("note_on", note=64, velocity=80, time=0),
                mido.Message("note_off", note=64, velocity=0, time=240),
            ]))
            midi.save(path)
            with self.assertRaisesRegex(ValueError, "MIDI Type 2"):
                MidiProject().load(str(path))

    def test_rejects_smpte_timing_instead_of_treating_it_as_ppq(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "smpte.mid"
            midi = mido.MidiFile(type=1, ticks_per_beat=480)
            midi.tracks.append(mido.MidiTrack([
                mido.Message("note_on", note=60, velocity=80, time=0),
                mido.Message("note_off", note=60, velocity=0, time=480),
            ]))
            midi.save(path)
            data = bytearray(path.read_bytes())
            # MIDI header division: -25 frames per second, 40 ticks per frame.
            data[12:14] = bytes((0xE7, 40))
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "SMPTE"):
                MidiProject().load(str(path))

    def test_default_channel_is_used_for_new_tracks(self):
        project = MidiProject(default_channel=4)
        self.assertEqual(project.tracks[0].channel, 4)
        self.assertEqual(project.next_track_channel(), 5)
        project.add_track("Track 2")
        self.assertEqual(project.tracks[1].channel, 5)


if __name__ == "__main__":
    unittest.main()
