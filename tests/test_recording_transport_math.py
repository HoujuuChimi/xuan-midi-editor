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


if __name__ == "__main__":
    unittest.main()
