import json
import os
import re
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QPoint, QRectF
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

import prox_local
from prox_local import Card, MAX_CARD_COPIES, ProxLocalApp


class DesktopAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.window = ProxLocalApp()
        self.window.show()
        self.qt_app.processEvents()

    def tearDown(self):
        self.window.close()
        self.qt_app.processEvents()
        self.temp_dir.cleanup()

    def make_card(self, name, color="red", size=(500, 700)):
        path = os.path.join(self.temp_dir.name, name)
        Image.new("RGB", size, color).save(path)
        return Card(path)

    def wait_until(self, predicate, timeout=15):
        deadline = time.monotonic() + timeout
        while not predicate():
            self.qt_app.processEvents()
            if time.monotonic() >= deadline:
                self.fail("Timed out waiting for the Qt event")
            time.sleep(0.005)
        self.qt_app.processEvents()

    def test_project_save_reopen_and_undo_redo(self):
        card = self.make_card("front.png")
        card.count = 2
        card.crop = (0.1, 0.1, 0.9, 0.9)
        self.window.settings["column_offsets"] = [0.0, 1.0, 2.0]
        self.window.settings["row_offsets"] = [0.0, 1.0, 2.0]
        self.window.cards = [card]
        self.window.refresh_cards()
        project_path = os.path.join(self.temp_dir.name, "deck.proxlocal.json")
        self.window._save_to(project_path)
        self.window.cards.clear()
        self.window._open_project_from(project_path)
        self.assertEqual(len(self.window.cards), 1)
        self.assertEqual(self.window.cards[0].count, 2)
        self.assertEqual(tuple(self.window.cards[0].crop), card.crop)
        self.assertEqual(self.window.settings["column_offsets"], [0.0, 1.0, 2.0])
        self.assertEqual(self.window.settings["row_offsets"], [0.0, 1.0, 2.0])

        self.window.duplicate_selected()
        self.assertEqual(len(self.window.cards), 2)
        self.window.undo()
        self.assertEqual(len(self.window.cards), 1)
        self.window.redo()
        self.assertEqual(len(self.window.cards), 2)

    def test_project_rejects_copy_counts_over_sixty(self):
        path = os.path.join(self.temp_dir.name, "invalid.proxlocal.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump(
                {
                    "format": "prox-local-project",
                    "version": 1,
                    "settings": {},
                    "cards": [{"path": "missing.png", "count": 61}],
                },
                file,
            )
        with patch("prox_local_core.projects.QMessageBox.critical") as show_error:
            self.window._open_project_from(path)
        show_error.assert_called_once()
        self.assertIn("between 1 and 60", show_error.call_args.args[2])

    def test_main_window_and_library_controls_are_present(self):
        labels = {widget.text() for widget in self.window.findChildren(QLabel)}
        labels.update(widget.text() for widget in self.window.findChildren(QPushButton))
        self.assertIn("Open project", labels)
        self.assertIn("Save project", labels)
        self.assertIn("Card library", labels)
        self.assertIn("Print preview", labels)
        self.assertIn("PROX LOCAL v{}".format(prox_local.APP_VERSION), labels)
        self.assertEqual(self.window.windowTitle(), "Prox Local v{}".format(prox_local.APP_VERSION))

    def test_selection_highlights_are_transparent(self):
        palette = self.window.palette()
        self.assertEqual(palette.color(QPalette.ColorRole.Highlight).alpha(), 0)
        stylesheet = self.window.styleSheet()
        self.assertIn("selection-background-color: transparent", stylesheet)
        self.assertIn("QLabel { background: transparent; }", stylesheet)
        self.assertIn("QCheckBox, QRadioButton { background: transparent; }", stylesheet)
        self.assertIn("QTabWidget, QTabBar", stylesheet)

    def test_card_actions_and_undo(self):
        self.window.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
        self.window.refresh_cards()
        self.window.card_tree.selectRow(0)
        self.window.set_selected_count(4)
        self.assertEqual(self.window.cards[0].count, 4)
        self.window.duplicate_selected()
        self.assertEqual(len(self.window.cards), 3)
        self.window.rotate_selected()
        self.assertEqual(self.window.cards[1].rotation, 90)
        self.window.delete_selected()
        self.assertEqual(len(self.window.cards), 2)
        self.window.undo()
        self.assertEqual(len(self.window.cards), 3)

    def test_card_context_menu_keeps_quick_quantity_choices(self):
        self.window.cards = [self.make_card("first.png")]
        self.window.refresh_cards()
        self.window.card_tree.selectRow(0)
        actions = [action.text() for action in self.window.card_menu.actions() if not action.isSeparator()]
        self.assertEqual(actions, ["1", "2", "3", "4", "Other…"])
        self.window.card_menu.actions()[2].trigger()
        self.assertEqual(self.window.cards[0].count, 3)

    def test_preview_context_menu_selects_the_clicked_card(self):
        self.window.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
        self.window.refresh_cards()
        self.qt_app.processEvents()
        page_x, page_y, width, height, layout, _ = self.window._preview_geometry
        x_mm = (
            layout["start_x"]
            + self.window.settings["card_width"]
            + 2 * layout["bleed"]
            + self.window.settings["gap"]
            + layout["bleed"]
            + self.window.settings["card_width"] / 2
        )
        y_mm = layout["start_y"] + layout["bleed"] + self.window.settings["card_height"] / 2
        x = page_x + round(x_mm * width / layout["page_width"])
        y = page_y + round(y_mm * height / layout["page_height"])
        with patch.object(self.window.card_menu, "exec") as popup:
            self.window.show_preview_context_menu(x, y, QPoint(30, 40))
        popup.assert_called_once()
        self.assertEqual(self.window.selected_index(), 1)

    def test_clear_all_cards_confirms_and_is_undoable(self):
        self.window.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
        self.window.cards[0].count = 3
        self.window.refresh_cards()

        with patch(
            "prox_local_core.library.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ):
            self.window.clear_all_cards()
        self.assertEqual(len(self.window.cards), 2)

        with patch(
            "prox_local_core.library.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.clear_all_cards()
        self.assertEqual(self.window.cards, [])
        self.assertEqual(self.window.page_index, 0)
        self.assertEqual(self.window.count_var.value(), 1)
        self.assertEqual(self.window.status.text(), "All cards cleared")
        self.window.undo()
        self.assertEqual([card.count for card in self.window.cards], [3, 1])

    def test_preview_drag_reorders_cards(self):
        first = self.make_card("first.png")
        second = self.make_card("second.png", "blue")
        self.window.cards = [first, second]
        self.window.refresh_cards()
        self.qt_app.processEvents()
        page_x, page_y, width, height, layout, _ = self.window._preview_geometry
        scale_x = width / layout["page_width"]
        scale_y = height / layout["page_height"]
        start = (
            page_x
            + round((layout["start_x"] + layout["bleed"] + self.window.settings["card_width"] / 2) * scale_x),
            page_y
            + round((layout["start_y"] + layout["bleed"] + self.window.settings["card_height"] / 2) * scale_y),
        )
        target = (
            page_x
            + round(
                (
                    layout["start_x"]
                    + self.window.settings["card_width"]
                    + 2 * layout["bleed"]
                    + self.window.settings["gap"]
                    + self.window.settings["card_width"] / 2
                )
                * scale_x
            ),
            start[1],
        )
        self.window.drag_start(*start)
        self.window.drag_end(*target)
        self.assertIs(self.window.cards[0], second)
        self.assertIs(self.window.cards[1], first)

    def test_preview_hit_testing_ignores_gap(self):
        self.window.vars["gap"].setText("8")
        self.window.settings_changed()
        self.window.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
        self.window.refresh_cards()
        self.qt_app.processEvents()
        page_x, page_y, width, height, layout, _ = self.window._preview_geometry
        gap_x = layout["start_x"] + layout["bleed"] + self.window.settings["card_width"] + layout["bleed"] + 4
        card_y = layout["start_y"] + layout["bleed"] + self.window.settings["card_height"] / 2
        point = (
            page_x + round(gap_x * width / layout["page_width"]),
            page_y + round(card_y * height / layout["page_height"]),
        )
        self.assertIsNone(self.window._item_index_at(*point))

    def test_preview_moves_to_next_page_and_completes_background_render(self):
        self.window.cards = [
            self.make_card("card-{}.png".format(index), size=(120, 160))
            for index in range(10)
        ]
        self.window.refresh_cards()
        self.window.change_page(1)
        self.wait_until(
            lambda: self.window._preview_geometry is not None
            and self.window.page_info.text().endswith("02")
        )
        self.assertEqual(self.window.page_index, 1)
        self.assertEqual(self.window._preview_geometry[-1], 1)

    def test_image_import_skips_duplicate_paths_and_accepts_folders(self):
        folder = os.path.join(self.temp_dir.name, "cards")
        os.mkdir(folder)
        path = os.path.join(folder, "card.png")
        Image.new("RGB", (20, 30), "green").save(path)
        self.window.handle_drop([folder, path])
        self.assertEqual(len(self.window.cards), 1)
        self.assertEqual(self.window.cards[0].path, path)

    def test_library_refresh_reuses_cached_image_dimensions(self):
        card = self.make_card("cached.png")
        with patch("prox_local_core.library.Image.open", wraps=Image.open) as open_image:
            self.window._image_size(card.path)
            self.assertEqual(open_image.call_count, 1)
            self.window._image_size(card.path)
            self.assertEqual(open_image.call_count, 1)

    def test_invalid_layout_is_reported_in_status(self):
        self.window.vars["card_width"].setText("999999")
        self.window.settings_changed()
        self.window.redraw()
        self.assertIn("do not fit", self.window.status.text())

    def test_export_settings_enforce_supported_ranges(self):
        self.assertEqual(self.window.read_settings()["dpi"], 1200)
        self.assertEqual(self.window.read_settings()["trim_mark_width"], 10)
        self.window.vars["trim_mark_width"].setText("17")
        self.assertEqual(self.window.read_settings()["trim_mark_width"], 17)
        self.window.vars["dpi"].setText("1201")
        with self.assertRaisesRegex(ValueError, "72 and 1200"):
            self.window.read_settings()
        self.window.vars["dpi"].setText("1200")
        self.window.vars["trim_mark_width"].setText("21")
        with self.assertRaisesRegex(ValueError, "1 and 20"):
            self.window.read_settings()

    def test_row_column_offset_dialog_saves_millimeter_values(self):
        settings = self.window.read_settings()
        layout = self.window._settings_with_offsets(
            settings,
            [1.5, 1.5, 1.5],
            [-2.0, -2.0, -2.0],
        )
        self.assertEqual(layout["column_offsets"][0], 1.5)
        self.assertEqual(layout["row_offsets"][0], -2.0)

    def test_crop_dialog_returns_normalized_selection(self):
        from prox_local_core.dialogs import CropDialog

        dialog = CropDialog(self.window, self.make_card("crop.png", size=(500, 700)))
        dialog.canvas.selection = QRectF(
            0,
            0,
            dialog.preview.width / 2,
            dialog.preview.height / 2,
        )
        dialog.apply()
        for actual, expected in zip(dialog.result, (0.0, 0.0, 0.5, 0.5)):
            self.assertAlmostEqual(actual, expected)

    def test_pdf_export_runs_in_background_and_reports_completion(self):
        self.window.vars["dpi"].setText("72")
        self.window.settings_changed()
        self.window.cards = [self.make_card("print.png", size=(300, 400))]
        self.window.refresh_cards()
        output = os.path.join(self.temp_dir.name, "output.pdf")
        with patch(
            "prox_local_core.exporting.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ), patch(
            "prox_local_core.exporting.QFileDialog.getSaveFileName",
            return_value=(output, "PDF document (*.pdf)"),
        ):
            self.window.export_pdf()
        self.wait_until(lambda: self.window.status.text().startswith("PDF exported:"))
        with open(output, "rb") as file:
            self.assertTrue(file.read(5).startswith(b"%PDF"))

    def test_duplex_pdf_export_writes_front_and_back_pages(self):
        self.window.vars["dpi"].setText("72")
        self.window.settings_changed()
        self.window.cards = [self.make_card("front.png", size=(400, 600))]
        self.window.back_path = self.make_card("back.png", "navy", size=(400, 600)).path
        self.window.refresh_cards()
        output = os.path.join(self.temp_dir.name, "duplex.pdf")
        with patch(
            "prox_local_core.exporting.QFileDialog.getSaveFileName",
            return_value=(output, "PDF document (*.pdf)"),
        ):
            self.window.export_pdf()
        self.wait_until(lambda: self.window.status.text().startswith("PDF exported:"))
        with open(output, "rb") as file:
            data = file.read()
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", data)), 2)
