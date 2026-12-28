import unittest

from recording_utils import quantize_note_range, scaled_elapsed_seconds


class RecordingQuantizationTests(unittest.TestCase):
    def test_quantizes_start_and_end_to_nearest_grid(self):
        self.assertEqual(quantize_note_range(65, 220, 120, True), (120, 120))

    def test_half_grid_rounds_up_consistently(self):
        self.assertEqual(quantize_note_range(60, 180, 120, True), (120, 120))

    def test_minimum_one_grid_duration_when_quantized_range_collapses(self):
        self.assertEqual(quantize_note_range(10, 20, 120, True), (0, 120))

    def test_unquantized_recording_preserves_timing(self):
        self.assertEqual(quantize_note_range(65, 220, 120, False), (65, 155))

    def test_invalid_zero_duration_is_clamped(self):
        self.assertEqual(quantize_note_range(100, 100, 120, False), (100, 1))


class PlaybackSpeedTests(unittest.TestCase):
    def test_speed_multiplier_scales_elapsed_time(self):
        self.assertEqual(scaled_elapsed_seconds(2.0, 0.5), 1.0)
        self.assertEqual(scaled_elapsed_seconds(2.0, 1.5), 3.0)

    def test_speed_is_clamped(self):
        self.assertEqual(scaled_elapsed_seconds(2.0, 0.1), 0.5)
        self.assertEqual(scaled_elapsed_seconds(2.0, 5.0), 4.0)

    def test_negative_elapsed_is_zero(self):
        self.assertEqual(scaled_elapsed_seconds(-1.0, 1.0), 0.0)

class InputLatencyCompensationTests(unittest.TestCase):
    def test_positive_latency_moves_event_earlier_using_tempo_map(self):
        from recording_utils import compensate_input_latency_tick
        class TempoProject:
            def tick_to_seconds(self, tick):
                # 120 BPM until tick 480, then 60 BPM.
                return min(tick, 480) / 960 + max(0, tick - 480) / 480
            def seconds_to_tick(self, seconds):
                # Inverse of the piecewise map above.
                if seconds <= 0.5:
                    return round(seconds * 960)
                return 480 + round((seconds - 0.5) * 480)
        project=TempoProject()
        self.assertEqual(compensate_input_latency_tick(project, 720, 100, 1.0), 672)

    def test_latency_uses_playback_speed_as_real_time_compensation(self):
        from recording_utils import compensate_input_latency_tick
        project = type("Project", (), {
            "tick_to_seconds": lambda self, tick: tick / 480.0,
            "seconds_to_tick": lambda self, seconds: round(seconds * 480.0),
        })()
        self.assertEqual(compensate_input_latency_tick(project, 480, 100, 0.5), 456)
        self.assertEqual(compensate_input_latency_tick(project, 480, 100, 2.0), 384)

    def test_negative_latency_moves_event_later_and_zero_is_unchanged(self):
        from recording_utils import compensate_input_latency_tick
        project = type("Project", (), {
            "tick_to_seconds": lambda self, tick: tick / 480.0,
            "seconds_to_tick": lambda self, seconds: round(seconds * 480.0),
        })()
        self.assertEqual(compensate_input_latency_tick(project, 480, -100, 1.0), 528)
        self.assertEqual(compensate_input_latency_tick(project, 480, 0, 1.0), 480)


if __name__ == "__main__":
    unittest.main()
