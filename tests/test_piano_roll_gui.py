"""V0.8.1 Qt GUI smoke tests and piano-roll crosshair regressions."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

# Configure headless Qt and isolated user data before QApplication is created.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
_TEST_HOME = tempfile.TemporaryDirectory(prefix="xuan-midi-qt-tests-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TEST_HOME.name, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TEST_HOME.name, "data")

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QTransform, QUndoStack
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from midi_model import MidiProject
from piano_roll import NoteItem, PianoRollScene, PianoRollView
from player import MidiPlayer


_APP = QApplication.instance() or QApplication([])


class PianoRollCrosshairTests(unittest.TestCase):
    def setUp(self):
        self.project = MidiProject()
        self.note = self.project.create_note(480, 480, 64, 96)
        self.project.tracks[0].notes.append(self.note)
        self.scene = PianoRollScene(self.project, QUndoStack(), lambda: None)
        self.view = PianoRollView(self.scene)
        self.view.resize(640, 420)
        self.view.show()
        _APP.processEvents()

    def tearDown(self):
        self.view.close()
        _APP.processEvents()

    def test_mouse_tracking_moves_crosshair_when_no_note_is_selected(self):
        viewport_point = QPoint(140, 90)
        QTest.mouseMove(self.view.viewport(), viewport_point)
        _APP.processEvents()

        expected = self.view.mapToScene(viewport_point)
        self.assertTrue(self.scene._crosshair_visible)
        self.assertAlmostEqual(self.scene._crosshair_pos.x(), expected.x(), places=3)
        self.assertAlmostEqual(self.scene._crosshair_pos.y(), expected.y(), places=3)

    def test_crosshair_remains_under_stationary_pointer_after_scrolling(self):
        viewport_point = QPoint(160, 140)
        QTest.mouseMove(self.view.viewport(), viewport_point)
        _APP.processEvents()

        horizontal = self.view.horizontalScrollBar()
        vertical = self.view.verticalScrollBar()
        horizontal.setValue(min(horizontal.maximum(), horizontal.value() + 45))
        vertical.setValue(min(vertical.maximum(), vertical.value() + 35))
        _APP.processEvents()

        expected = self.view.mapToScene(viewport_point)
        self.assertAlmostEqual(self.scene._crosshair_pos.x(), expected.x(), places=3)
        self.assertAlmostEqual(self.scene._crosshair_pos.y(), expected.y(), places=3)

    def test_selected_note_anchors_crosshair_and_mouse_no_longer_moves_it(self):
        item = self.scene.note_item_by_id(self.note.note_id)
        self.assertIsNotNone(item)
        item.setSelected(True)
        _APP.processEvents()

        expected = item.sceneBoundingRect()
        anchor = QPointF(expected.left(), expected.center().y())
        self.assertEqual(self.scene._crosshair_pos, anchor)

        self.scene.set_mouse_position(QPointF(320, 260))
        self.assertEqual(self.scene._crosshair_pos, anchor)

        # A live drag preview changes the selected item's geometry; the guide follows it.
        item.setPos(item.x() + 48, item.y() - self.scene.row_height)
        self.scene._update_crosshair()
        moved = item.sceneBoundingRect()
        self.assertEqual(
            self.scene._crosshair_pos,
            QPointF(moved.left(), moved.center().y()),
        )

    def test_clicking_an_already_selected_note_changes_the_focus_anchor(self):
        second = self.project.create_note(960, 360, 70, 88)
        self.project.tracks[0].notes.append(second)
        self.scene.render_track()
        first_item = self.scene.note_item_by_id(self.note.note_id)
        second_item = self.scene.note_item_by_id(second.note_id)
        first_item.setSelected(True)
        second_item.setSelected(True)
        self.scene._crosshair_focus_note_id = second_item.note_id
        self.scene._update_crosshair()

        # Click the first note while both remain selected. The clicked note should become
        # the anchor even though Qt does not emit selectionChanged for an unchanged set.
        center = first_item.sceneBoundingRect().center()
        self.view.centerOn(center)
        _APP.processEvents()
        viewport_pos = self.view.mapFromScene(center)
        self.assertTrue(
            self.view.viewport().rect().contains(viewport_pos),
            f"note center {center} mapped outside viewport as {viewport_pos}; "
            f"viewport={self.view.viewport().rect()} scroll="
            f"{self.view.horizontalScrollBar().value()},{self.view.verticalScrollBar().value()}",
        )
        QTest.mouseClick(
            self.view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            viewport_pos,
        )
        _APP.processEvents()
        bounds = first_item.sceneBoundingRect()
        self.assertTrue(first_item.isSelected())
        self.assertTrue(second_item.isSelected())
        self.assertEqual(
            self.scene._crosshair_pos,
            QPointF(bounds.left(), bounds.center().y()),
        )

    def test_hide_on_leave_is_optional_and_reappears_on_enter(self):
        self.scene.set_crosshair_hide_on_leave(True)
        self.scene.set_mouse_position(QPointF(180, 110))
        self.assertTrue(self.scene._crosshair_visible)

        QTest.mouseMove(self.view.viewport(), QPoint(190, 120))
        _APP.processEvents()
        QApplication.sendEvent(self.view.viewport(), QEvent(QEvent.Type.Leave))
        _APP.processEvents()
        self.assertFalse(self.scene._crosshair_visible)

        QApplication.sendEvent(self.view.viewport(), QEvent(QEvent.Type.Enter))
        _APP.processEvents()
        self.assertTrue(self.scene._crosshair_visible)

    def test_crosshair_is_painted_without_creating_hit_test_items(self):
        item = self.scene.note_item_by_id(self.note.note_id)
        self.assertIsNotNone(item)
        before = len(self.scene.items())
        self.scene.set_mouse_position(QPointF(180, item.sceneBoundingRect().center().y()))
        self.scene._update_crosshair()
        self.assertEqual(len(self.scene.items()), before)

        # The horizontal guide crosses the note, but it is a foreground paint operation,
        # not a QGraphicsItem that can steal itemAt() or mouse interactions.
        target = QPointF(item.sceneBoundingRect().right() - 3,
                         item.sceneBoundingRect().center().y())
        self.assertIs(self.scene.itemAt(target, QTransform()), item)

    def test_redraw_preserves_the_focused_note_in_multi_selection(self):
        second = self.project.create_note(960, 360, 70, 88)
        self.project.tracks[0].notes.append(second)
        self.scene.render_track()
        first_item = self.scene.note_item_by_id(self.note.note_id)
        second_item = self.scene.note_item_by_id(second.note_id)
        first_item.setSelected(True)
        second_item.setSelected(True)
        self.scene._crosshair_focus_note_id = second.note_id
        self.scene._update_crosshair()

        self.scene.set_vertical_zoom(18)
        refreshed = self.scene.note_item_by_id(second.note_id)
        self.assertIsNotNone(refreshed)
        bounds = refreshed.sceneBoundingRect()
        self.assertEqual(self.scene._crosshair_focus_note_id, second.note_id)
        self.assertEqual(
            self.scene._crosshair_pos,
            QPointF(bounds.left(), bounds.center().y()),
        )

    def test_vertical_zoom_rerenders_note_labels_at_the_new_row_height(self):
        item_before = self.scene.note_item_by_id(self.note.note_id)
        self.assertIsNotNone(item_before)
        self.assertTrue(item_before.childItems())  # QGraphicsSimpleTextItem note label.

        self.scene.set_vertical_zoom(22)
        item_after = self.scene.note_item_by_id(self.note.note_id)
        self.assertIsNotNone(item_after)
        self.assertEqual(self.scene.row_height, 22)
        self.assertAlmostEqual(item_after.rect().height(), 21.0)

        # Re-applying the same integer zoom must not destroy/recreate graphics items.
        self.scene.set_vertical_zoom(22)
        self.assertIs(self.scene.note_item_by_id(self.note.note_id), item_after)


class MainWindowStartupSmokeTests(unittest.TestCase):
    def test_main_window_initializes_piano_roll_after_action_creation(self):
        # Keep CI independent of MIDI hardware and audio devices while exercising the
        # actual MainWindow initialization order that previously crashed at startup.
        from main_window import MainWindow

        with (
            patch.object(MidiPlayer, "_open_midi_output",
                         lambda self: self._set_output_status("CI: MIDI output mocked")),
            patch.object(MidiPlayer, "_init_metronome", lambda self: None),
            patch.object(MidiPlayer, "list_input_names", classmethod(lambda cls: [])),
            patch.object(MidiPlayer, "list_output_names", classmethod(lambda cls: [])),
        ):
            window = MainWindow()
            try:
                _APP.processEvents()
                self.assertIsNotNone(window.piano_roll)
                self.assertIsNotNone(window.piano_roll.scene)
                self.assertIsNotNone(window.toggle_snap_action)
                # Default 100% vertical zoom must remain 14 px per pitch row.
                self.assertEqual(window.piano_roll.scene.row_height, 14)

                # Exercise note-label construction and vertical zoom while transport is active.
                note = window.project.create_note(0, 480, 60, 96)
                window.project.tracks[0].notes.append(note)
                window.piano_roll.refresh()
                note_item = window.piano_roll.scene.note_item_by_id(note.note_id)
                self.assertIsNotNone(note_item)
                self.assertTrue(note_item.childItems())

                window.player.play()
                self.assertTrue(window.player.playing)
                window.piano_roll._vertical_zoom(1.12, QPoint(180, 160))
                self.assertTrue(window.player.playing)
                self.assertGreater(window.piano_roll.scene.row_height, 14)
                window.player.pause()
            finally:
                window.close()
                _APP.processEvents()


if __name__ == "__main__":
    unittest.main()
