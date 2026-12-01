import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QMessageBox, QPushButton

import prox_local
from prox_local import Card, ProxLocalApp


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
        with patch("prox_local_core.projects.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard):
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
        card.count = 4
        self.window.settings["column_offsets"] = [0.0, 1.0, 2.0]
        self.window.settings["row_offsets"] = [0.0, 1.0, 2.0]
        self.window.project_name.setText("Friday Draft")
        self.window.project_description.setPlainText("Test deck")
        self.window.project_decklist.setPlainText("1x Front\n2x Back")
        self.window.project_decklist_url.setText("https://example.com/deck")
        self.window.vars["debug_mode"].setChecked(True)
        self.window.cards = [card]
        self.window.refresh_cards()
        project_path = os.path.join(self.temp_dir.name, "deck.proxlocal.json")
        self.window._save_to(project_path)
        self.window.cards.clear()
        self.window._open_project_from(project_path)
        self.assertEqual(len(self.window.cards), 1)
        self.assertEqual(self.window.cards[0].path, card.path)
        self.assertEqual(self.window.cards[0].count, 4)
        self.assertEqual(self.window.project_name.text(), "Friday Draft")
        self.assertEqual(self.window.project_description.toPlainText(), "Test deck")
        self.assertEqual(self.window.project_decklist.toPlainText(), "1x Front\n2x Back")
        self.assertEqual(self.window.project_decklist_url.text(), "https://example.com/deck")
        self.assertEqual(self.window.settings["column_offsets"], [0.0, 1.0, 2.0])
        self.assertEqual(self.window.settings["row_offsets"], [0.0, 1.0, 2.0])
        self.assertTrue(self.window.settings["debug_mode"])

        self.window.duplicate_selected()
        self.assertEqual(len(self.window.cards), 2)
        self.window.undo()
        self.assertEqual(len(self.window.cards), 1)
        self.window.redo()
        self.assertEqual(len(self.window.cards), 2)

    def test_project_ignores_removed_card_options_and_migrates_cut_lines(self):
        card = self.make_card("legacy.png")
        path = os.path.join(self.temp_dir.name, "legacy.proxlocal.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump(
                {
                    "format": "prox-local-project",
                    "version": 1,
                    "settings": {
                        "trim_marks": False,
                        "trim_mark_width": 12,
                        "show_labels": True,
                        "dark_mode": False,
                        "fit_mode": "Fill (crop)",
                    },
                    "back_path": "removed-back.png",
                    "cards": [
                        {
                            "path": card.path,
                            "count": 3,
                            "rotation": 360,
                            "crop": "invalid",
                        }
                    ],
                },
                file,
            )
        self.window._open_project_from(path)
        self.assertEqual([item.path for item in self.window.cards], [card.path])
        self.assertEqual(self.window.cards[0].count, 3)
        self.assertFalse(self.window.settings["cut_lines"])
        self.assertEqual(self.window.settings["cut_line_width"], 12)
        self.assertFalse(self.window.settings["debug_mode"])
        self.assertNotIn("dark_mode", self.window.settings)
        self.assertEqual(self.window.colors["background"], "#11151b")

        saved = self.window.project_data()
        self.assertEqual(saved["cards"], [{"path": card.path, "count": 3}])
        self.assertNotIn("trim_marks", saved["settings"])
        self.assertNotIn("trim_mark_width", saved["settings"])
        self.assertNotIn("back_path", saved)

    def test_save_as_uses_normalized_project_name(self):
        self.window.project_name.setText("  Friday / Draft: Vol. 1  ")
        with patch(
            "prox_local_core.projects.QFileDialog.getSaveFileName",
            return_value=("", ""),
        ) as save_dialog:
            self.window.save_project_as()
        self.assertEqual(save_dialog.call_args.args[2], "friday-draft-vol-1.proxlocal.json")

        self.window.project_name.setText("")
        self.assertEqual(
            self.window.normalized_project_filename(self.window.project_name.text()),
            "untitled.proxlocal.json",
        )

    def test_new_project_resets_project_state(self):
        card = self.make_card("print.png")
        self.window.cards = [card]
        self.window.refresh_cards()
        self.window.project_name.setText("Modified project")
        self.window.project_description.setPlainText("Description")
        self.window.project_decklist.setPlainText("1x Print")
        self.window.project_decklist_url.setText("https://example.com/deck")
        self.window.settings["gap"] = 4.0
        self.window.vars["gap"].setText("4")
        self.window.project_path = os.path.join(self.temp_dir.name, "saved.proxlocal.json")

        with patch(
            "prox_local_core.projects.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Discard,
        ):
            self.window.new_project()

        self.assertEqual(self.window.cards, [])
        self.assertIsNone(self.window.project_path)
        self.assertEqual(self.window.project_name.text(), "")
        self.assertEqual(self.window.project_description.toPlainText(), "")
        self.assertEqual(self.window.project_decklist.toPlainText(), "")
        self.assertEqual(self.window.project_decklist_url.text(), "")
        self.assertEqual(self.window.settings["gap"], 0.0)
        self.assertFalse(self.window.project_is_dirty())

    def test_pdf_export_suggests_saved_project_filename(self):
        project_path = os.path.join(self.temp_dir.name, "Friday Draft.proxlocal.json")
        self.window.project_path = project_path
        self.window.cards = [self.make_card("print.png")]
        self.window.refresh_cards()

        with patch(
            "prox_local_core.exporting.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ), patch(
            "prox_local_core.exporting.QFileDialog.getSaveFileName",
            return_value=("", ""),
        ) as export_dialog:
            self.window.export_pdf()

        self.assertEqual(
            export_dialog.call_args.args[2],
            os.path.join(self.temp_dir.name, "Friday Draft.pdf"),
        )

    def test_pdf_export_suggests_unsaved_project_filename_for_unsaved_project(self):
        self.window.project_path = None
        self.window.project_name.setText("Named but unsaved")
        self.window.cards = [self.make_card("print.png")]
        self.window.refresh_cards()

        with patch(
            "prox_local_core.exporting.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ), patch(
            "prox_local_core.exporting.QFileDialog.getSaveFileName",
            return_value=("", ""),
        ) as export_dialog:
            self.window.export_pdf()

        self.assertEqual(export_dialog.call_args.args[2], "unsaved-project.pdf")

    def test_image_warnings_ignore_images_within_ten_percent_of_target_resolution(self):
        self.window.settings["card_width"] = 25.4
        self.window.settings["card_height"] = 25.4
        self.window.settings["dpi"] = 1000
        self.window.cards = [
            self.make_card("at-threshold.png", size=(900, 1000)),
            self.make_card("below-threshold.png", size=(899, 1000)),
        ]

        warnings = self.window.image_warnings()

        self.assertEqual(len(warnings), 1)
        self.assertIn("below-threshold.png", warnings[0])

    def test_open_project_prompts_before_replacing_dirty_project(self):
        self.window.project_name.setText("Unsaved changes")
        self.assertTrue(self.window.project_is_dirty())
        with patch(
            "prox_local_core.projects.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Cancel,
        ):
            with patch("prox_local_core.projects.QFileDialog.getOpenFileName") as open_dialog:
                self.window.open_project()
        open_dialog.assert_not_called()

        with patch(
            "prox_local_core.projects.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Discard,
        ):
            with patch(
                "prox_local_core.projects.QFileDialog.getOpenFileName",
                return_value=("", ""),
            ) as open_dialog:
                self.window.open_project()
        open_dialog.assert_called_once()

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
        labels.update(widget.text() for widget in self.window.findChildren(QCheckBox))
        self.assertIn("Open project", labels)
        self.assertIn("Save project", labels)
        self.assertIn("Save project as", labels)
        self.assertIn("Add cards", labels)
        self.assertIn("Add folder", labels)
        self.assertIn("Export PDF", labels)
        self.assertIn("Project name", labels)
        self.assertIn("Description", labels)
        self.assertIn("Decklist", labels)
        self.assertIn("Decklist URL", labels)
        self.assertIn("READY", labels)
        self.assertIn("Print preview", labels)
        self.assertIn("Debug mode", labels)
        self.assertIn("PROX LOCAL", labels)
        self.assertIn("v{}".format(prox_local.APP_VERSION), labels)
        self.assertEqual(self.window.windowTitle(), "Prox Local v{}".format(prox_local.APP_VERSION))
        self.assertNotIn("CARD PRINT STUDIO", labels)
        self.assertNotIn("Crop", labels)
        self.assertNotIn("Rotate", labels)
        self.assertNotIn("Copies in print run", labels)
        self.assertNotIn("Print name labels", labels)
        self.assertNotIn("Dark mode", labels)
        self.assertNotIn("Trim marks", labels)
        self.assertNotIn("Image fit", labels)
        self.assertNotIn("Set card back…", labels)
        self.assertIn("Cut lines", labels)
        cards_tab = self.window.notebook.widget(0)
        actions_tab = self.window.notebook.widget(3)
        preview_panel = self.window.canvas.parentWidget()
        cards_buttons = {
            button.text(): button for button in cards_tab.findChildren(QPushButton)
        }
        action_buttons = {button.text() for button in actions_tab.findChildren(QPushButton)}
        preview_buttons = {
            button.text(): button for button in preview_panel.findChildren(QPushButton)
        }
        self.assertIn("Add cards", cards_buttons)
        self.assertIn("Add folder", cards_buttons)
        self.assertNotIn("Add cards", action_buttons)
        self.assertNotIn("Add folder", action_buttons)
        self.assertNotIn("Export PDF", action_buttons)
        self.assertIn("Export PDF", preview_buttons)
        self.assertEqual(preview_buttons["Export PDF"].objectName(), "PrimaryButton")
        self.assertNotIn("←  Previous", preview_buttons)
        self.assertNotIn("Next  →", preview_buttons)
        self.assertNotIn("DRAG CARDS TO REORDER", labels)
        self.assertLess(
            cards_buttons["Add cards"].mapTo(cards_tab, QPoint(0, 0)).y(),
            self.window.card_tree.mapTo(cards_tab, QPoint(0, 0)).y(),
        )
        self.assertEqual(self.window.card_tree.columnCount(), 3)
        self.assertEqual(
            [self.window.card_tree.horizontalHeaderItem(index).text() for index in range(3)],
            ["Image", "Qty", "Pixels"],
        )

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
        self.window.duplicate_selected()
        self.assertEqual(len(self.window.cards), 3)
        self.window.delete_selected()
        self.assertEqual(len(self.window.cards), 2)
        self.window.undo()
        self.assertEqual(len(self.window.cards), 3)

    def test_right_click_preview_card_sets_copy_amount(self):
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
        actions = [action.text() for action in self.window.card_menu.actions() if not action.isSeparator()]
        self.assertEqual(actions, ["1", "2", "3", "4", "Other…"])

        self.window.card_menu.actions()[2].trigger()
        self.assertEqual(self.window.cards[1].count, 3)
        self.assertEqual(self.window.card_tree.item(1, 1).text(), "3")
        self.assertEqual(len(self.window.expanded_cards()), 4)
        with patch("prox_local_core.library.QInputDialog.getInt", return_value=(8, True)) as prompt:
            self.window.prompt_card_amount()
        self.assertEqual(prompt.call_args.args[3:], (5, 5, 60))
        self.assertEqual(self.window.cards[1].count, 8)
        self.assertEqual(self.window.card_tree.item(1, 1).text(), "8")
        self.assertEqual(len(self.window.expanded_cards()), 9)

    def test_clear_all_cards_confirms_and_is_undoable(self):
        self.window.cards = [self.make_card("first.png"), self.make_card("second.png", "blue")]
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
        self.assertEqual(self.window.status.text(), "All cards cleared")
        self.window.undo()
        self.assertEqual(len(self.window.cards), 2)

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

    def test_preview_click_selects_card_in_library(self):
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
        point = (
            page_x + round(x_mm * width / layout["page_width"]),
            page_y + round(y_mm * height / layout["page_height"]),
        )

        self.window.card_tree.selectRow(0)
        self.window.drag_start(*point)
        self.window.drag_end(*point)
        self.assertEqual(self.window.selected_index(), 1)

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
            and self.window.page_info.text().endswith("2")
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
        self.assertEqual(self.window.read_settings()["cut_line_width"], 10)
        self.window.vars["cut_line_width"].setText("17")
        self.assertEqual(self.window.read_settings()["cut_line_width"], 17)
        self.window.vars["dpi"].setText("1201")
        with self.assertRaisesRegex(ValueError, "72 and 1200"):
            self.window.read_settings()
        self.window.vars["dpi"].setText("1200")
        self.window.vars["cut_line_width"].setText("21")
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
