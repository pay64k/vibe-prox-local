import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PIL.PngImagePlugin import PngInfo
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDropEvent, QPalette, QPixmap, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
)

import prox_local
from prox_local import Card, ProxLocalApp
from prox_local_core.upscaler.card_library import load_default_upscale_engine
from prox_local_core.upscaler.decklist import DeckCard
from prox_local_core.upscaler.image_engine import (
    Engine,
    UPSCALE_ENGINE_METADATA_KEY,
)
from prox_local_core.preview import logical_pixmap_size
from prox_local_core.splitters import RoundedSplitter


class LauncherArgvTests(unittest.TestCase):
    def test_project_path_from_argv_finds_existing_project(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir) / "deck.proxlocal.json"
            project.write_text("{}", encoding="utf-8")
            self.assertEqual(
                prox_local.project_path_from_argv(["--flag", str(project)]),
                str(project),
            )

    def test_project_path_from_argv_ignores_missing_and_non_project_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            image = Path(temp_dir) / "card.png"
            image.write_text("not a project", encoding="utf-8")
            self.assertIsNone(prox_local.project_path_from_argv([]))
            self.assertIsNone(prox_local.project_path_from_argv([str(image)]))
            self.assertIsNone(
                prox_local.project_path_from_argv([str(Path(temp_dir) / "missing.proxlocal.json")])
            )


class DesktopAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app_data_patch = patch.dict(
            os.environ,
            {
                "LOCALAPPDATA": self.temp_dir.name,
                "APPDATA": self.temp_dir.name,
            },
        )
        self.app_data_patch.start()
        self.window = ProxLocalApp()
        self.window.show()
        self.qt_app.processEvents()

    def tearDown(self):
        with patch("prox_local_core.projects.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard):
            self.window.close()
        self.qt_app.processEvents()
        self.temp_dir.cleanup()
        self.app_data_patch.stop()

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

    def assert_same_path(self, actual, expected):
        self.assertTrue(
            os.path.samefile(actual, expected),
            "{} and {} do not refer to the same file".format(actual, expected),
        )

    def send_wheel(self, widget, delta, modifiers):
        position = QPointF(widget.rect().center())
        event = QWheelEvent(
            position,
            QPointF(widget.mapToGlobal(position.toPoint())),
            QPoint(),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            modifiers,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        self.qt_app.sendEvent(widget, event)
        self.qt_app.processEvents()

    def test_project_save_reopen_and_undo_redo(self):
        card = self.make_card("front.png")
        card.count = 4
        self.window.settings["column_offsets"] = [0.0, 1.0, 2.0]
        self.window.settings["row_offsets"] = [0.0, 1.0, 2.0]
        self.window.project_name.setText("Friday Draft")
        self.window.project_description.setPlainText("Test deck")
        self.window.library_decklist_editor.setPlainText("1x Front\n2x Back")
        self.window.project_decklist_url.setText("https://example.com/deck")
        self.window.vars["debug_mode"].setChecked(True)
        self.window.vars["partial_cut_marks"].setChecked(False)
        self.window.vars["all_card_cut_marks"].setChecked(True)
        self.window.settings["card_positions"] = {"0": 8}
        self.window.cards = [card]
        self.window.refresh_cards()
        project_path = os.path.join(self.temp_dir.name, "deck.proxlocal.json")
        self.window._save_to(project_path)
        self.window.cards.clear()
        self.window._open_project_from(project_path)
        self.assertEqual(len(self.window.cards), 1)
        self.assert_same_path(self.window.cards[0].path, card.path)
        self.assertEqual(self.window.cards[0].count, 4)
        self.assertEqual(self.window.project_name.text(), "Friday Draft")
        self.assertEqual(self.window.project_description.toPlainText(), "Test deck")
        expected_decklist = "@local 4 {}".format(json.dumps(os.path.abspath(card.path)))
        self.assertEqual(self.window.library_decklist_editor.toPlainText(), expected_decklist)
        self.assertEqual(self.window.project_decklist_url.text(), "https://example.com/deck")
        self.assertEqual(self.window.settings["column_offsets"], [0.0, 1.0, 2.0])
        self.assertEqual(self.window.settings["row_offsets"], [0.0, 1.0, 2.0])
        self.assertEqual(self.window.settings["card_positions"], {"0": 8})
        self.assertTrue(self.window.settings["debug_mode"])
        self.assertFalse(self.window.settings["partial_cut_marks"])
        self.assertTrue(self.window.settings["all_card_cut_marks"])

        self.window.duplicate_selected()
        self.assertEqual(len(self.window.cards), 2)
        self.window.undo()
        self.assertEqual(len(self.window.cards), 1)
        self.window.redo()
        self.assertEqual(len(self.window.cards), 2)

    def test_header_project_actions_track_dirty_state_and_history(self):
        header_utilities_layout = self.window.header_dirty_indicator.parentWidget().layout()
        self.assertLess(
            header_utilities_layout.indexOf(self.window.header_dirty_indicator),
            header_utilities_layout.indexOf(self.window.header_project_name),
        )
        self.assertEqual(
            self.window.header_project_name.toolTip(), "Untitled project"
        )
        self.assertTrue(self.window.header_project_name.text().startswith("Untitled"))
        self.assertFalse(self.window.header_dirty_indicator.isVisible())
        self.assertFalse(self.window.undo_button.isEnabled())
        self.assertFalse(self.window.redo_button.isEnabled())
        for button in self.window.header_action_buttons.values():
            self.assertFalse(button.icon().isNull())
        self.assertFalse(self.window.settings_button.icon().isNull())
        self.assertEqual(self.window.header_save_button.objectName(), "AccentButton")

        self.window.project_name.setText("Header deck")
        self.assertEqual(self.window.header_project_name.toolTip(), "Header deck")
        self.assertTrue(self.window.header_project_name.text().startswith("Header"))
        self.assertTrue(self.window.header_dirty_indicator.isVisible())

        project_path = os.path.join(self.temp_dir.name, "header-deck.proxlocal.json")
        self.window.project_path = project_path
        QTest.mouseClick(self.window.header_save_button, Qt.MouseButton.LeftButton)
        self.assertTrue(os.path.isfile(project_path))
        self.assertFalse(self.window.header_dirty_indicator.isVisible())

        self.window.snapshot()
        self.window.cards.append(self.make_card("header-card.png"))
        self.window.refresh_cards()
        self.assertTrue(self.window.undo_button.isEnabled())
        QTest.mouseClick(self.window.undo_button, Qt.MouseButton.LeftButton)
        self.assertEqual(self.window.cards, [])
        self.assertFalse(self.window.undo_button.isEnabled())
        self.assertTrue(self.window.redo_button.isEnabled())
        self.assertFalse(self.window.header_dirty_indicator.isVisible())

        QTest.mouseClick(self.window.redo_button, Qt.MouseButton.LeftButton)
        self.assertTrue(self.window.undo_button.isEnabled())
        self.assertFalse(self.window.redo_button.isEnabled())
        self.assertTrue(self.window.header_dirty_indicator.isVisible())

    def test_settings_dialog_persists_engine_and_library_folder(self):
        QTest.mouseClick(self.window.settings_button, Qt.MouseButton.LeftButton)
        self.assertTrue(self.window.settings_dialog.isVisible())

        engine_index = self.window.upscale_engine.findData(
            Engine.AI_ULTRASHARP.value
        )
        self.window.upscale_engine.setCurrentIndex(engine_index)
        self.assertEqual(self.window.default_upscale_engine, Engine.AI_ULTRASHARP)
        self.assertEqual(
            load_default_upscale_engine(),
            Engine.AI_ULTRASHARP,
        )

        new_root = Path(self.temp_dir.name) / "Chosen Library"
        with patch(
            "prox_local_core.library_workflow.QFileDialog.getExistingDirectory",
            return_value=str(new_root),
        ):
            QTest.mouseClick(
                self.window.settings_library_choose_button,
                Qt.MouseButton.LeftButton,
            )
        self.assertEqual(self.window.card_library.root, new_root.resolve())
        self.assertEqual(self.window.library_root_label.text(), str(new_root.resolve()))
        self.assertFalse(hasattr(self.window, "library_choose_folder_button"))

        restarted = ProxLocalApp()
        self.assertEqual(restarted.default_upscale_engine, Engine.AI_ULTRASHARP)
        self.assertEqual(restarted.card_library.root, new_root.resolve())
        restarted.close()

    def test_unsupported_saved_engine_resets_to_default_with_warning(self):
        config = Path(self.temp_dir.name) / "ProxLocal" / "library.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(
            json.dumps(
                {"default_upscale_engine": "Vulkan (SPAN · 4× Nomos Uni GPU)"}
            ),
            encoding="utf-8",
        )

        with patch("prox_local_core.upscaler_workflow.QMessageBox.warning") as warning:
            self.window._initialize_upscaler_workflow()

        self.assertEqual(self.window.default_upscale_engine, Engine.AI_SPAN)
        self.assertEqual(
            json.loads(config.read_text(encoding="utf-8"))["default_upscale_engine"],
            Engine.AI_SPAN.value,
        )
        warning.assert_called_once()
        self.assertIn("Vulkan (SPAN", warning.call_args.args[2])

    def test_vulkan_settings_button_starts_gpu_runtime_install(self):
        with patch.object(self.window, "_begin_ai_installation") as begin_install:
            QTest.mouseClick(
                self.window.install_vulkan_ai_button,
                Qt.MouseButton.LeftButton,
            )

        begin_install.assert_called_once_with(confirm=True, backend="vulkan")

    def test_energy_variant_dropdown_maps_decklist_cards(self):
        self.assertIsNone(self.window.energy_variant_combo.currentData())
        entries = self.window._parse_arranger_decklist(
            "2 Basic Grass Energy SVE 1\n"
            "1 Basic Darkness Energy SVE 7\n"
            "1 Special Darkness Energy PRE 15\n"
        )

        self.assertEqual(
            [
                (entry["value"], entry["quantity"])
                for entry in entries
            ],
            [
                (DeckCard(2, "Basic Grass Energy", "SVE", "1"), 2),
                (DeckCard(1, "Basic Darkness Energy", "SVE", "7"), 1),
                (DeckCard(1, "Special Darkness Energy", "PRE", "15"), 1),
            ],
        )
        self.window.energy_variant_combo.setCurrentIndex(0)
        unmodified = self.window._parse_arranger_decklist(
            "2 Basic Grass Energy SVE 1"
        )
        self.assertEqual(
            unmodified[0]["value"],
            DeckCard(2, "Basic Grass Energy", "SVE", "1"),
        )
        self.window.energy_variant_combo.setCurrentIndex(
            self.window.energy_variant_combo.findData("HS")
        )
        hs_entries = self.window._parse_arranger_decklist(
            "2 Basic Grass Energy SVE 1\n"
            "1 Basic Darkness Energy SVE 7\n"
            "1 Special Darkness Energy PRE 15\n"
        )
        self.assertEqual(
            [
                (entry["value"], entry["quantity"])
                for entry in hs_entries
            ],
            [
                (DeckCard(2, "Grass Energy", "HS", "115"), 2),
                (DeckCard(1, "Darkness Energy", "HS", "121"), 1),
                (DeckCard(1, "Special Darkness Energy", "PRE", "15"), 1),
            ],
        )
        self.window.energy_variant_combo.setCurrentIndex(
            self.window.energy_variant_combo.findData("Full Bling")
        )
        full_bling = self.window._parse_arranger_decklist(
            "1 Basic Grass Energy SVE 1\n1 Basic Water Energy SVE 2"
        )
        self.assertEqual(
            [entry["value"] for entry in full_bling],
            [
                DeckCard(1, "Grass Energy", "FST", "283"),
                DeckCard(1, "Water Energy", "CRE", "231"),
            ],
        )
        self.window.energy_variant_combo.setCurrentIndex(
            self.window.energy_variant_combo.findData("Mega Evolution")
        )
        mega_evolution = self.window._parse_arranger_decklist(
            "1 Basic Grass Energy SVE 1\n1 Basic Metal Energy SVE 8"
        )
        self.assertEqual(
            [entry["value"] for entry in mega_evolution],
            [
                DeckCard(1, "Grass Energy", "MEE", "1"),
                DeckCard(1, "Metal Energy", "MEE", "8"),
            ],
        )
        self.window.energy_variant_combo.setCurrentIndex(
            self.window.energy_variant_combo.findData("SVE")
        )
        scarlet_violet = self.window._parse_arranger_decklist(
            "1 Basic Fire Energy MEE 2\n1 Basic Metal Energy MEE 8"
        )
        self.assertEqual(
            [entry["value"] for entry in scarlet_violet],
            [
                DeckCard(1, "Fire Energy", "SVE", "10"),
                DeckCard(1, "Metal Energy", "SVE", "16"),
            ],
        )

    def test_added_basic_energy_files_use_the_selected_variant_and_merge_quantities(self):
        originals = self.window.card_library.root / "Limitless" / "originals"
        originals.mkdir(parents=True, exist_ok=True)

        hs_path = originals / "Lightning_Energy_HS_118.png"
        mee_path = originals / "Basic_L_Energy_MEE_004.png"
        Image.new("RGB", (500, 700), "red").save(hs_path)
        Image.new("RGB", (500, 700), "red").save(mee_path)

        self.assertEqual(
            self.window._deck_card_for_path(mee_path),
            DeckCard(1, "Basic L Energy", "MEE", "4"),
        )

        self.window.energy_variant_combo.setCurrentIndex(
            self.window.energy_variant_combo.findData("HS")
        )
        hs_card = self.window._deck_card_for_path(hs_path)
        mee_card = self.window._deck_card_for_path(mee_path)
        self.assertEqual(hs_card, DeckCard(1, "Lightning Energy", "HS", "118"))
        self.assertEqual(mee_card, DeckCard(1, "Lightning Energy", "HS", "118"))

        expected = {
            "Grass": ("115", "1"),
            "Fire": ("116", "2"),
            "Water": ("117", "3"),
            "Lightning": ("118", "4"),
            "Psychic": ("119", "5"),
            "Fighting": ("120", "6"),
            "Darkness": ("121", "7"),
            "Metal": ("122", "8"),
        }
        for name, (hs_number, mee_number) in expected.items():
            mee_filename = originals / "Basic_{}_Energy_MEE_{}.png".format(
                name, mee_number.zfill(3)
            )
            Image.new("RGB", (500, 700), "red").save(mee_filename)
            self.assertEqual(
                self.window._deck_card_for_path(mee_filename),
                DeckCard(1, "{} Energy".format(name), "HS", hs_number),
            )

        hs_card_entry = Card(str(hs_path), 2)
        mee_card_entry = Card(str(mee_path), 1)
        self.window.cards = [hs_card_entry, mee_card_entry]
        self.window.refresh_cards()

        self.assertEqual(
            self.window.library_decklist_editor.toPlainText(),
            "3 Lightning Energy HS 118",
        )

    def test_arranger_decklist_refresh_renders_preview_on_worker(self):
        card = self.make_card("async-decklist-preview.png")
        main_thread = threading.get_ident()
        render_threads = []
        from prox_local_core import preview

        render_page = preview.render_page

        def track_render_thread(*args, **kwargs):
            render_threads.append(threading.get_ident())
            return render_page(*args, **kwargs)

        with patch(
            "prox_local_core.preview.render_page",
            side_effect=track_render_thread,
        ):
            self.window._apply_decklist_entries(
                [(Path(card.path), 1, None)],
                record_undo=False,
            )
            self.wait_until(lambda: bool(render_threads))
            self.wait_until(
                lambda: not self.window._preview_pending
                and self.window._preview_job_queue.unfinished_tasks == 0
            )

        self.assertNotEqual(render_threads[0], main_thread)

    def test_close_waits_for_in_progress_preview_render(self):
        card = self.make_card("closing-decklist-preview.png")
        render_started = threading.Event()
        release_render = threading.Event()

        def blocking_render(*_args, **_kwargs):
            render_started.set()
            if not release_render.wait(5):
                raise TimeoutError("Test preview render was not released.")
            return Image.new("RGB", (1, 1))

        with patch(
            "prox_local_core.preview.render_page",
            side_effect=blocking_render,
        ):
            self.window._apply_decklist_entries(
                [(Path(card.path), 1, None)],
                record_undo=False,
            )
            self.assertTrue(render_started.wait(5))

            releaser = threading.Timer(0.1, release_render.set)
            releaser.start()
            try:
                with patch(
                    "prox_local_core.projects.QMessageBox.question",
                    return_value=QMessageBox.StandardButton.Discard,
                ):
                    self.window.close()
            finally:
                release_render.set()
                releaser.join()

        self.assertFalse(
            any(worker.is_alive() for worker in self.window._preview_worker_threads)
        )

    def test_hidden_library_grid_refresh_waits_until_library_tab(self):
        original = (
            self.window.card_library.root
            / "Limitless"
            / "originals"
            / "Duskull-PRE-35.png"
        )
        original.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (500, 700), "red").save(original)
        self.window.workflow_tabs.setCurrentIndex(2)
        self.window._decklist_sync_record_undo = False
        self.window._decklist_sync_pending = False
        self.window._decklist_sync_superseded = False
        self.window._library_import_active = True

        with patch.object(
            self.window,
            "_refresh_library_grid",
            wraps=self.window._refresh_library_grid,
        ) as refresh_grid:
            self.window.finish_limitless_import(
                (
                    (
                        (original, 1, DeckCard(1, "Duskull", "PRE", "35")),
                    ),
                    (),
                    False,
                )
            )

            refresh_grid.assert_not_called()
            self.assertTrue(self.window._library_grid_needs_refresh)
            self.window.workflow_tabs.setCurrentIndex(0)

            refresh_grid.assert_called_once()

        self.assertFalse(self.window._library_grid_needs_refresh)
        self.assertEqual(self.window.library_grid.count(), 1)

    def test_existing_library_images_do_not_trigger_grid_refresh(self):
        original = (
            self.window.card_library.root
            / "Limitless"
            / "originals"
            / "Duskull-PRE-35.png"
        )
        original.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (500, 700), "red").save(original)
        self.window._refresh_library_grid(original)
        self.window.workflow_tabs.setCurrentIndex(2)
        self.window._decklist_sync_record_undo = False
        self.window._decklist_sync_pending = False
        self.window._decklist_sync_superseded = False
        self.window._library_import_active = True

        with patch.object(
            self.window,
            "_refresh_library_grid",
            wraps=self.window._refresh_library_grid,
        ) as refresh_grid:
            self.window.finish_limitless_import(
                (
                    (
                        (original, 1, DeckCard(1, "Duskull", "PRE", "35")),
                    ),
                    (),
                    False,
                )
            )

            refresh_grid.assert_not_called()

        self.assertFalse(self.window._library_grid_needs_refresh)
        self.assertEqual(self.window.library_grid.count(), 1)

    def test_welcome_tutorial_and_workflow_navigation(self):
        QTimer.singleShot(
            0, lambda: self.window.welcome_decklist_button.click()
        )
        self.window.show_welcome_if_first_run()

        self.assertTrue(self.window.tutorial_dialog.isVisible())
        self.assertEqual(self.window.tutorial_title_label.text(), "Decklist")
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 2)
        self.assertIn("Paste your Limitless decklist", self.window.tutorial_body_label.text())
        self.assertEqual(
            self.window._layout_settings().value("tutorial/welcome-shown", False, bool),
            True,
        )

        self.window.tutorial_next_button.click()
        self.assertEqual(self.window.tutorial_title_label.text(), "Arrange")
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 2)
        self.window.tutorial_next_button.click()
        self.assertEqual(self.window.tutorial_title_label.text(), "Export")
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 3)
        self.window.tutorial_next_button.click()
        self.assertEqual(self.window.tutorial_title_label.text(), "Ready to print")
        self.window.tutorial_next_button.click()
        self.assertFalse(self.window.tutorial_dialog.isVisible())

        self.window.start_tutorial()
        self.assertEqual(self.window.tutorial_title_label.text(), "Library")
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 0)
        self.window.tutorial_skip_button.click()

        QTest.mouseClick(self.window.tutorial_button, Qt.MouseButton.LeftButton)
        self.qt_app.processEvents()
        self.window.tutorial_actions["Use a decklist"].trigger()
        self.assertEqual(self.window.tutorial_title_label.text(), "Decklist")
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 2)
        self.window.tutorial_skip_button.click()

        QTest.mouseClick(self.window.tutorial_button, Qt.MouseButton.LeftButton)
        self.qt_app.processEvents()
        self.window.tutorial_actions["Export a PDF"].trigger()
        self.assertTrue(self.window.tutorial_dialog.isVisible())
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 3)
        self.assertEqual(self.window.tutorial_title_label.text(), "Export")
        self.window.tutorial_skip_button.click()
        self.assertFalse(self.window.tutorial_dialog.isVisible())

    def test_default_engine_selects_its_output_for_new_arranger_cards(self):
        source = self.make_card("default-engine.png")
        original = self.window.card_library.add_manual_images([Path(source.path)])[0]
        engine = Engine.AI_SPAN
        output = self.window.card_library.output_path_for(
            original, 4, "nomosuni-span"
        )
        metadata = PngInfo()
        metadata.add_text(UPSCALE_ENGINE_METADATA_KEY, engine.value)
        Image.new("RGB", (48, 64), "blue").save(output, pnginfo=metadata)

        self.window.upscale_engine.setCurrentIndex(
            self.window.upscale_engine.findData(engine.value)
        )
        self.window._add_paths_to_decklist([original])

        self.assertEqual(self.window.cards[0].upscaled_path, str(output))
        selector = self.window.card_tree.cellWidget(0, 3)
        self.assertEqual(selector.currentData(), str(output))

    def test_project_decklist_overrides_saved_arrangement_on_open(self):
        stored_card = self.make_card("stored-arrangement.png")
        decklist_card = self.make_card("decklist-source.png")
        data = self.window.project_data()
        data["cards"] = [
            {"path": stored_card.path, "count": 1, "upscaled_path": None}
        ]
        data["decklist"] = "@local 2 {}".format(
            json.dumps(os.path.abspath(decklist_card.path))
        )
        project_path = os.path.join(self.temp_dir.name, "source-of-truth.proxlocal.json")
        with open(project_path, "w", encoding="utf-8") as file:
            json.dump(data, file)

        self.window._open_project_from(project_path)

        self.assertEqual(len(self.window.cards), 1)
        self.assert_same_path(self.window.cards[0].path, decklist_card.path)
        self.assertEqual(self.window.cards[0].count, 2)
        self.assertEqual(self.window.history, [])
        self.assertEqual(
            self.window.library_decklist_editor.toPlainText(), data["decklist"]
        )

    def test_project_open_supersedes_an_inflight_decklist_sync(self):
        fetched_path = self.window.card_library.root / "Limitless" / "in-flight.png"
        fetched_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (500, 700), "red").save(fetched_path)
        project_card = self.make_card("loaded-project-card.png")
        data = self.window.project_data()
        data["cards"] = []
        data["decklist"] = "@local 2 {}".format(
            json.dumps(os.path.abspath(project_card.path))
        )
        project_path = os.path.join(self.temp_dir.name, "new-project.proxlocal.json")
        with open(project_path, "w", encoding="utf-8") as file:
            json.dump(data, file)

        release_fetch = threading.Event()

        def wait_for_release(_card):
            release_fetch.wait(timeout=5)
            return fetched_path

        with patch.object(
            self.window.card_library,
            "add_limitless_card",
            side_effect=wait_for_release,
        ):
            self.window.library_decklist_editor.setPlainText("4 Duskull PRE 35")
            self.wait_until(lambda: self.window._library_import_active)
            self.window._open_project_from(project_path)
            release_fetch.set()
            self.wait_until(
                lambda: not self.window._library_import_active
                and len(self.window.cards) == 1
                and os.path.samefile(
                    self.window.cards[0].path, project_card.path
                )
            )

        self.assertEqual(self.window.cards[0].count, 2)
        self.assertEqual(self.window.history, [])
        self.assertEqual(
            self.window.library_decklist_editor.toPlainText(), data["decklist"]
        )

    def test_project_persists_upscaled_image_reference(self):
        original = self.make_card("original.png")
        upscaled = self.make_card("upscaled.png", color="blue")
        self.window.cards = [Card(original.path, 2, upscaled.path)]
        self.window.refresh_cards()
        project_path = os.path.join(self.temp_dir.name, "upscaled.proxlocal.json")

        self.window._save_to(project_path)
        self.window.cards.clear()
        self.window._open_project_from(project_path)

        self.assert_same_path(self.window.cards[0].path, original.path)
        self.assertEqual(self.window.cards[0].count, 2)
        self.assertEqual(self.window.cards[0].upscaled_path, upscaled.path)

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
        self.assertTrue(self.window.settings["partial_cut_marks"])
        self.assertFalse(self.window.settings["all_card_cut_marks"])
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
        self.window.library_decklist_editor.setPlainText("1x Print")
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
        self.assertEqual(self.window.library_decklist_editor.toPlainText(), "")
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
        self.qt_app.processEvents()
        project_controls_style = self.window.styleSheet()
        self.assertIn("QWidget#ProjectControls", project_controls_style)
        self.assertIn("background: {};".format(self.window.colors["surface"]), project_controls_style)
        project_name_background = self.window.project_name.palette().color(
            QPalette.ColorRole.Base
        )
        decklist_background = self.window.library_decklist_editor.palette().color(
            QPalette.ColorRole.Base
        )
        self.assertEqual(project_name_background, decklist_background)
        labels = {widget.text() for widget in self.window.findChildren(QLabel)}
        labels.update(widget.text() for widget in self.window.findChildren(QPushButton))
        labels.update(widget.text() for widget in self.window.findChildren(QCheckBox))
        self.assertIn("Open project", labels)
        self.assertIn("Save project", labels)
        self.assertIn("Save project as", labels)
        self.assertNotIn("Add cards", labels)
        self.assertNotIn("Add folder", labels)
        self.assertIn("Export PDF", labels)
        self.assertIn("Project name", labels)
        self.assertIn("Description", labels)
        self.assertIn("Decklist", labels)
        self.assertIn("Decklist URL", labels)
        self.assertNotIn("READY", labels)
        self.assertIn("Print preview", labels)
        self.assertIn("Card library", labels)
        self.assertIn("Project", labels)
        self.assertNotIn("CPU AI RUNTIME", labels)
        self.assertIn("DEFAULT UPSCALE VERSION FOR ARRANGER", labels)
        self.assertIn("LOCAL AI UPSCALING", labels)
        self.assertIn("Install CPU AI (~345 MB)", labels)
        self.assertIn("VULKAN GPU UPSCALING", labels)
        self.assertIn("Install Vulkan GPU AI (~70 MB)", labels)
        self.assertIn("Decklist", labels)
        self.assertNotIn("PROJECT ACTIONS", labels)
        self.assertNotIn("PROJECT DETAILS", labels)
        self.assertNotIn(
            "Downloaded originals are added to the library; upscaling is a separate step.",
            labels,
        )
        self.assertNotIn("1 image(s) loaded", labels)
        self.assertNotIn("0 designs", labels)
        self.assertNotIn("Ready to export.", labels)
        self.assertNotIn("Delete selected", labels)
        self.assertNotIn(
            "Scroll over the preview to change sheets; Ctrl+scroll to zoom.",
            labels,
        )
        self.assertNotIn(
            "The exporter uses upscaled images where available. Originals without an upscale "
            "are listed before export and can be sent to the Upscaler tab.",
            labels,
        )
        for workflow_index in (0, 3):
            preview_button_labels = {
                button.text()
                for button in self.window.workflow_tabs.widget(
                    workflow_index
                ).findChildren(QPushButton)
            }
            self.assertIn("Zoom in", preview_button_labels)
            self.assertIn("Zoom out", preview_button_labels)
            self.assertIn("Reset zoom", preview_button_labels)
        decklist_panel = self.window.library_decklist_editor.parentWidget()
        self.assertEqual(decklist_panel.objectName(), "Sidebar")
        self.assertIs(decklist_panel, self.window.decklist_splitter.widget(0))
        self.assertTrue(self.window.library_decklist_editor.isVisible())
        self.assertIs(self.window.limitless_fetch_button.parentWidget(), decklist_panel)
        self.assertIs(self.window.send_deck_upscale_button.parentWidget(), decklist_panel)
        self.assertNotIn("Send to arrange", labels)
        self.assertFalse(hasattr(self.window, "send_deck_arrange_button"))
        self.assertNotIn("Import Limitless decklist", labels)
        self.assertFalse(hasattr(self.window, "library_delete_button"))
        self.assertFalse(hasattr(self.window, "library_open_original"))
        self.assertFalse(hasattr(self.window, "library_open_upscaled"))
        self.assertFalse(hasattr(self.window, "library_send_upscaler"))
        self.assertFalse(hasattr(self.window, "library_add_to_decklist"))
        self.assertEqual(
            self.window.library_grid.contextMenuPolicy(),
            Qt.ContextMenuPolicy.CustomContextMenu,
        )
        self.assertIn("Upscale queue", labels)
        self.assertIn("Send to upscale", labels)
        self.assertNotIn("Add to decklist", labels)
        self.assertNotIn("PDF exporter", labels)
        self.assertFalse(
            any(label.startswith("Export the arranged cards") for label in labels)
        )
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
        cards_buttons = {
            button.text(): button for button in cards_tab.findChildren(QPushButton)
        }
        library_button_labels = {
            button.text()
            for button in self.window.workflow_tabs.widget(0).findChildren(QPushButton)
        }
        project_panel = self.window.decklist_splitter.widget(0)
        project_buttons = {
            button.text()
            for button in project_panel.findChildren(QPushButton)
        }
        preview_panel = self.window.canvas.parentWidget()
        preview_buttons = {
            button.text(): button for button in preview_panel.findChildren(QPushButton)
        }
        exporter_buttons = {
            button.text(): button
            for button in self.window.workflow_tabs.widget(3).findChildren(QPushButton)
        }
        self.assertNotIn("Add cards", cards_buttons)
        self.assertNotIn("Add folder", cards_buttons)
        self.assertNotIn("Drop images or folders here.", labels)
        self.assertNotIn("Add cards", library_button_labels)
        self.assertNotIn("Add folder", library_button_labels)
        self.assertIn("New project", project_buttons)
        self.assertIn("Open project", project_buttons)
        self.assertIn("Save project", project_buttons)
        self.assertIn("Save project as", project_buttons)
        self.assertNotIn("Add cards", project_buttons)
        self.assertNotIn("Add folder", project_buttons)
        self.assertNotIn("Export PDF", project_buttons)
        self.assertEqual(self.window.notebook.count(), 3)
        self.assertEqual(self.window.notebook.objectName(), "ArrangeNotebook")
        self.assertEqual(
            [
                self.window.notebook.widget(index).objectName()
                for index in range(self.window.notebook.count())
            ],
            ["ArrangeCardsTab", "ArrangePageTab", "ArrangeFinishTab"],
        )
        page_scroll = self.window.notebook.widget(1).findChild(
            QScrollArea, "ArrangePageScroll"
        )
        finish_scroll = self.window.notebook.widget(2).findChild(
            QScrollArea, "ArrangeFinishScroll"
        )
        self.assertEqual(page_scroll.widget().objectName(), "ArrangePageContent")
        self.assertEqual(finish_scroll.widget().objectName(), "ArrangeFinishContent")
        self.assertEqual(page_scroll.frameShape(), QFrame.Shape.NoFrame)
        self.assertEqual(finish_scroll.frameShape(), QFrame.Shape.NoFrame)
        self.assertIn("QTabWidget#ArrangeNotebook::pane", self.window.styleSheet())
        self.assertIn(
            "background: {};".format(self.window.colors["surface"]),
            self.window.styleSheet(),
        )
        self.assertFalse(hasattr(self.window, "project_decklist"))
        self.assertIn("Export PDF", exporter_buttons)
        self.assertEqual(exporter_buttons["Export PDF"].objectName(), "AccentButton")
        self.assertTrue(self.window.tint_enable_checkbox.isChecked())
        self.assertTrue(self.window.tint_enabled)
        self.assertFalse(self.window.tint_print_values_checkbox.isChecked())
        self.assertFalse(self.window.tint_print_values)
        self.assertEqual(
            [self.window.workflow_tabs.tabText(index) for index in range(4)],
            ["Library", "Upscale", "Arrange", "Export"],
        )
        for index in range(self.window.workflow_tabs.count()):
            self.window.workflow_tabs.setCurrentIndex(index)
            self.qt_app.processEvents()
            self.assertTrue(self.window.library_decklist_editor.isVisible())
            self.assertTrue(project_panel.isVisible())
            self.assertTrue(self.window.project_name.isVisible())
            self.assertTrue(self.window.project_description.isVisible())
            self.assertTrue(self.window.project_decklist_url.isVisible())
            self.assertFalse(self.window.status.isVisible())
            self.assertTrue(
                all(
                    button.isVisible()
                    for button in project_panel.findChildren(QPushButton)
                )
            )
        self.assertFalse(hasattr(self.window, "library_summary"))
        self.assertFalse(self.window.limitless_status.isVisible())
        self.assertFalse(self.window.library_status.isVisible())
        self.assertFalse(self.window.export_status.isVisible())
        self.window.workflow_tabs.setCurrentIndex(0)
        self.assertNotIn("←  Previous", preview_buttons)
        self.assertNotIn("Next  →", preview_buttons)
        self.assertEqual(self.window.library_preview_previous.text(), "<")
        self.assertEqual(self.window.library_preview_next.text(), ">")
        self.assertEqual(
            self.window.library_preview_previous.objectName(),
            "LibraryPreviewArrowButton",
        )
        self.assertEqual(
            self.window.library_preview_next.objectName(),
            "LibraryPreviewArrowButton",
        )
        self.assertIn(
            "QPushButton#LibraryPreviewArrowButton { font-weight: 800; }",
            self.window.styleSheet(),
        )
        self.assertNotIn("DRAG CARDS TO REORDER", labels)
        self.assertEqual(self.window.card_tree.columnCount(), 4)
        upscale_options = [
            self.window.upscale_engine.itemText(index)
            for index in range(self.window.upscale_engine.count())
        ]
        self.assertTrue(upscale_options)
        self.assertTrue(all(not option.startswith("AI (") for option in upscale_options))
        self.assertEqual(
            [
                self.window.upscale_engine.itemData(index)
                for index in range(self.window.upscale_engine.count())
            ],
            [engine.value for engine in Engine],
        )
        self.assertIs(self.window.settings_dialog.parentWidget(), self.window)
        self.assertEqual(
            [self.window.card_tree.horizontalHeaderItem(index).text() for index in range(4)],
            ["Image", "Qty", "Pixels", "Upscaled"],
        )
        self.assertGreater(self.window.library_grid.iconSize().height(), 100)
        self.assertIsNot(self.window.canvas, self.window.export_canvas)
        self.assertFalse(self.window.export_canvas.interactive)

    def test_external_file_drops_import_only_from_library(self):
        source = self.make_card("dropped.png")
        library_page = self.window.workflow_tabs.widget(0)
        library_position = library_page.mapTo(
            self.window,
            QPoint(library_page.width() // 2, library_page.height() // 2),
        )
        arranger_page = self.window.workflow_tabs.widget(2)
        arranger_position = arranger_page.mapTo(
            self.window,
            QPoint(arranger_page.width() // 2, arranger_page.height() // 2),
        )
        project_panel = self.window.decklist_splitter.widget(0)
        project_position = project_panel.mapTo(
            self.window, QPoint(project_panel.width() // 2, project_panel.height() // 2)
        )

        self.window.workflow_tabs.setCurrentIndex(0)
        self.assertTrue(self.window._is_library_drop_position(library_position))
        self.assertFalse(self.window._is_library_drop_position(project_position))
        mime_data = QMimeData()
        mime_data.setUrls([QUrl.fromLocalFile(source.path)])
        event = QDropEvent(
            QPointF(library_position),
            Qt.DropAction.CopyAction,
            mime_data,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.window.dropEvent(event)

        imported = self.window.card_library.root / "Other" / "originals" / "dropped.png"
        self.assertTrue(event.isAccepted())
        self.assertTrue(imported.is_file())
        self.assertEqual(self.window.cards, [])
        self.assertEqual(self.window.library_decklist_editor.toPlainText(), "")
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 0)

        rejected_event = QDropEvent(
            QPointF(arranger_position),
            Qt.DropAction.CopyAction,
            mime_data,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.window.workflow_tabs.setCurrentIndex(2)
        self.window.dropEvent(rejected_event)
        self.assertFalse(rejected_event.isAccepted())
        self.assertEqual(self.window.cards, [])

    def test_workflow_tab_labels_remain_visible_without_animation(self):
        tab_bar = self.window.workflow_tab_bar
        tab_bar.setCurrentIndex(0)
        initial_widths = [
            tab_bar.tabRect(index).width() for index in range(tab_bar.count())
        ]

        QTest.mouseMove(tab_bar, tab_bar.tabRect(1).center())
        QTest.qWait(550)
        self.assertEqual(
            [tab_bar.tabRect(index).width() for index in range(tab_bar.count())],
            initial_widths,
        )
        self.assertTrue(
            all(
                width > tab_bar.fontMetrics().horizontalAdvance(tab_bar.tabText(index))
                for index, width in enumerate(initial_widths)
            )
        )

        QTest.mouseClick(
            tab_bar, Qt.MouseButton.LeftButton, pos=tab_bar.tabRect(1).center()
        )
        self.assertEqual(tab_bar.currentIndex(), 1)
        self.assertEqual(
            [tab_bar.tabRect(index).width() for index in range(tab_bar.count())],
            initial_widths,
        )

    def test_branding_and_console_stay_visible_and_collect_tab_messages(self):
        root_layout = self.window.centralWidget().layout()
        brand_mark = self.window.brand_header.findChild(QLabel, "BrandMark")
        self.assertIsNotNone(brand_mark)
        self.assertFalse(brand_mark.pixmap().isNull())
        self.assertEqual(brand_mark.pixmap().size().width(), 48)
        self.assertEqual(brand_mark.pixmap().size().height(), 48)
        self.assertFalse(self.window.windowIcon().isNull())
        self.assertLess(
            root_layout.indexOf(self.window.brand_header),
            root_layout.indexOf(self.window.decklist_splitter),
        )
        self.assertIs(
            self.window.main_splitter.parentWidget(),
            self.window.decklist_splitter,
        )
        self.assertEqual(
            self.window.library_decklist_editor.parentWidget().height(),
            self.window.decklist_splitter.height(),
        )
        self.assertLess(
            self.window.workflow_tab_bar.width(),
            self.window.brand_header.width(),
        )
        self.assertIs(self.window.workflow_tab_bar.parentWidget(), self.window.brand_header)
        self.assertEqual(self.window.workflow_tab_bar.count(), self.window.workflow_tabs.count())
        self.assertEqual(self.window.workflow_tab_bar.iconSize(), QSize(24, 24))
        for index in range(self.window.workflow_tab_bar.count()):
            self.assertFalse(self.window.workflow_tab_bar.tabIcon(index).isNull())
        header_layout = self.window.brand_header.layout()
        header_margins = header_layout.contentsMargins()
        available_header_width = (
            self.window.brand_header.contentsRect().width()
            - header_margins.left()
            - header_margins.right()
        )
        self.assertLessEqual(
            self.window.workflow_tab_bar.width(),
            int(available_header_width * 0.7),
        )
        self.assertLess(
            self.window.workflow_tab_bar.geometry().right(),
            self.window.header_project_name.parentWidget().geometry().left(),
        )
        self.window.resize(1200, 860)
        self.qt_app.processEvents()
        available_header_width = (
            self.window.brand_header.contentsRect().width()
            - header_margins.left()
            - header_margins.right()
        )
        self.assertLessEqual(
            self.window.workflow_tab_bar.width(),
            int(available_header_width * 0.7),
        )
        self.assertLess(
            self.window.workflow_tab_bar.geometry().right(),
            self.window.header_project_name.parentWidget().geometry().left(),
        )
        self.window.resize(1040, 860)
        self.qt_app.processEvents()
        self.assertLess(
            self.window.workflow_tab_bar.geometry().right(),
            self.window.header_project_name.parentWidget().geometry().left(),
        )
        self.assertLessEqual(
            self.window.header_project_name.parentWidget().geometry().right(),
            self.window.brand_header.contentsRect().right(),
        )
        self.assertEqual(
            self.window.header_project_name.parentWidget().objectName(),
            "HeaderUtilities",
        )
        self.assertTrue(self.window.header_save_button.isVisible())
        self.assertFalse(self.window.workflow_tab_bar.expanding())
        self.assertFalse(self.window.workflow_tab_bar.usesScrollButtons())
        self.assertEqual(
            self.window.workflow_tab_bar.elideMode(),
            Qt.TextElideMode.ElideRight,
        )
        self.assertGreater(
            self.window.workflow_tab_bar.geometry().left(),
            brand_mark.geometry().right(),
        )
        self.assertLessEqual(
            abs(
                self.window.workflow_tab_bar.geometry().center().y()
                - brand_mark.geometry().center().y()
            ),
            1,
        )
        self.assertFalse(self.window.workflow_tabs.tabBar().isVisible())
        self.assertIs(self.window.main_splitter.widget(0), self.window.workflow_tabs)
        self.assertIs(self.window.main_splitter.widget(1), self.window.console_panel)
        self.assertEqual(self.window.main_splitter.orientation(), Qt.Orientation.Vertical)
        splitters = [
            self.window.main_splitter,
            self.window.library_splitter,
            self.window.library_preview_splitter,
            self.window.upscaler_splitter,
            self.window.arranger_splitter,
            self.window.exporter_splitter,
        ]
        self.assertTrue(
            all(
                splitter.childrenCollapsible()
                and all(
                    splitter.isCollapsible(index)
                    for index in range(splitter.count())
                )
                for splitter in splitters
            )
        )
        self.assertFalse(self.window.decklist_splitter.isCollapsible(0))
        horizontal_splitters = [
            splitter
            for splitter in self.window.findChildren(QSplitter)
            if splitter.orientation() == Qt.Orientation.Horizontal
        ]
        self.assertEqual(len(horizontal_splitters), 5)
        self.assertTrue(
            all(
                isinstance(splitter, RoundedSplitter)
                for splitter in self.window.findChildren(QSplitter)
            )
        )
        self.assertIsInstance(self.window.console_log, QPlainTextEdit)
        self.assertTrue(self.window.console_log.isReadOnly())
        self.assertTrue(self.window.upscale_status.isHidden())
        self.assertEqual(
            len(self.window.findChildren(QLabel, "BrandMark")),
            1,
        )

        updates = (
            (self.window.library_status, "Library message"),
            (self.window.upscale_status, "Upscale message"),
            (self.window.status, "Arrange message"),
            (self.window.export_status, "Exporter message"),
        )
        for label, message in updates:
            label.setText(message)

        log = self.window.console_log.toPlainText()
        for tab_name, message in (
            ("Library", "Library message"),
            ("Upscale", "Upscale message"),
            ("Arrange", "Arrange message"),
            ("Exporter", "Exporter message"),
        ):
            self.assertIn("[{}] {}".format(tab_name, message), log)

        for index in range(self.window.workflow_tabs.count()):
            self.window.workflow_tabs.setCurrentIndex(index)
            self.assertIs(self.window.workflow_tab_bar.parentWidget(), self.window.brand_header)
            self.assertIs(self.window.main_splitter.widget(1), self.window.console_panel)

    def test_workflow_control_panels_are_on_the_right(self):
        self.assertEqual(self.window.library_splitter.widget(1).objectName(), "Sidebar")
        library_page_margins = (
            self.window.workflow_tabs.widget(0).layout().contentsMargins()
        )
        self.assertEqual(
            (
                library_page_margins.left(),
                library_page_margins.top(),
                library_page_margins.right(),
                library_page_margins.bottom(),
            ),
            (0, 0, 0, 0),
        )
        library_page_layout = self.window.workflow_tabs.widget(0).layout()
        header_margins = library_page_layout.itemAt(0).layout().contentsMargins()
        self.assertEqual(
            (header_margins.left(), header_margins.top(), header_margins.right()),
            (0, 14, 0),
        )
        library_header = library_page_layout.itemAt(0).layout()
        self.assertEqual(
            library_header.indexOf(self.window.library_count),
            library_header.indexOf(
                library_header.itemAt(0).widget()
            ) + 1,
        )
        actions_margins = library_page_layout.itemAt(1).layout().contentsMargins()
        self.assertEqual(
            (actions_margins.left(), actions_margins.right()),
            (0, 0),
        )
        self.assertEqual(library_page_layout.count(), 3)
        upscaler_panel = self.window.upscaler_splitter.widget(1)
        self.assertEqual(upscaler_panel.objectName(), "Sidebar")
        for page in (
            self.window.workflow_tabs.widget(1),
            self.window.workflow_tabs.widget(2),
            self.window.workflow_tabs.widget(3),
        ):
            margins = page.layout().contentsMargins()
            self.assertEqual(
                (margins.left(), margins.top(), margins.right(), margins.bottom()),
                (0, 0, 0, 0),
            )
        for control in (
            self.window.upscale_overall_progress,
            self.window.upscale_clear_button,
            self.window.upscale_cancel_button,
            self.window.upscale_start_button,
        ):
            self.assertIs(control.parentWidget(), upscaler_panel)
        self.assertTrue(
            self.window.settings_dialog.isAncestorOf(self.window.upscale_engine)
        )
        self.assertTrue(
            self.window.settings_dialog.isAncestorOf(self.window.install_ai_button)
        )
        self.assertEqual(
            self.window.arranger_splitter.widget(0).objectName(), "PreviewPanel"
        )
        self.assertEqual(
            self.window.arranger_splitter.widget(1).objectName(), "Sidebar"
        )
        self.assertEqual(
            self.window.exporter_splitter.widget(1).widget().objectName(), "Sidebar"
        )
        self.assertEqual(
            self.window.exporter_splitter.widget(1).widget().layout().contentsMargins(),
            self.window.arranger_splitter.widget(1).layout().contentsMargins(),
        )
        self.window.workflow_tabs.setCurrentIndex(2)
        self.qt_app.processEvents()
        self.window.arranger_splitter.setSizes([680, 330])
        self.window.arranger_splitter.splitterMoved.emit(680, 0)
        self.window.workflow_tabs.setCurrentIndex(3)
        self.qt_app.processEvents()
        QTest.qWait(25)
        self.assertEqual(
            self.window.exporter_splitter.sizes(),
            self.window.arranger_splitter.sizes(),
        )
        self.assertEqual(self.window.export_canvas.size(), self.window.canvas.size())
        self.window.exporter_splitter.setSizes([620, 390])
        self.window.exporter_splitter.splitterMoved.emit(620, 0)
        self.window.workflow_tabs.setCurrentIndex(2)
        self.qt_app.processEvents()
        QTest.qWait(25)
        self.assertEqual(
            self.window.arranger_splitter.sizes(),
            self.window.exporter_splitter.sizes(),
        )
        self.assertEqual(self.window.canvas.size(), self.window.export_canvas.size())
        self.assertIn(
            "QWidget#ExportTintSliders",
            self.window.styleSheet(),
        )
        self.assertIn(
            "background: {};".format(self.window.colors["surface"]),
            self.window.styleSheet(),
        )
        self.assertIn(
            "QSlider#ExportTintSlider::groove:horizontal",
            self.window.styleSheet(),
        )
        self.assertIn(
            "QSlider#ExportTintSlider { background: transparent; }",
            self.window.styleSheet(),
        )
        self.assertIn("height: 6px; border-radius: 3px;", self.window.styleSheet())
        self.assertIsInstance(self.window.library_preview_splitter, RoundedSplitter)
        self.assertEqual(
            self.window.library_preview_splitter.orientation(),
            Qt.Orientation.Vertical,
        )
        self.assertIs(
            self.window.library_preview_splitter.widget(0),
            self.window.library_preview_container,
        )
        self.assertIs(
            self.window.library_preview.parentWidget(),
            self.window.library_preview_container,
        )
        self.assertLess(
            self.window.library_preview_previous.x(),
            self.window.library_preview_next.x(),
        )
        self.assertLess(
            self.window.library_preview_next.x(),
            self.window.library_preview_indicator.x(),
        )
        self.assertEqual(
            self.window.library_preview_splitter.widget(1).objectName(),
            "LibraryDetailsScroll",
        )

    def test_window_and_splitter_sizes_restore_from_ui_settings(self):
        self.window.resize(1040, 740)
        self.window.main_splitter.setSizes([520, 140])
        self.window.decklist_splitter.setSizes([280, 740])
        self.window.library_splitter.setSizes([650, 330])
        self.window.library_preview_splitter.setSizes([360, 240])
        self.window.upscaler_splitter.setSizes([680, 300])
        self.window.arranger_splitter.setSizes([680, 330])
        self.window.exporter_splitter.setSizes([680, 330])
        self.qt_app.processEvents()
        self.window._save_ui_state()

        restored = ProxLocalApp()
        try:
            restored.show()
            self.qt_app.processEvents()
            self.assertEqual(restored.size(), self.window.size())
            for name in (
                "main_splitter",
                "decklist_splitter",
                "library_splitter",
                "library_preview_splitter",
                "upscaler_splitter",
            ):
                self.assertEqual(
                    getattr(restored, name).sizes(),
                    getattr(self.window, name).sizes(),
                    name,
                )
        finally:
            with patch(
                "prox_local_core.projects.QMessageBox.question",
                return_value=QMessageBox.StandardButton.Discard,
            ):
                restored.close()

    def test_arrange_export_splitter_sizes_restore_when_tabs_are_opened(self):
        self.window.resize(1000, 700)
        self.qt_app.processEvents()
        QTest.qWait(25)
        self.window.workflow_tabs.setCurrentIndex(2)
        self.qt_app.processEvents()
        QTest.qWait(25)
        self.window.arranger_splitter.setSizes([680, 330])
        self.window.arranger_splitter.splitterMoved.emit(680, 0)
        expected_sizes = {
            "arranger_splitter": list(self.window.arranger_splitter.sizes())
        }
        self.window.workflow_tabs.setCurrentIndex(3)
        self.qt_app.processEvents()
        QTest.qWait(25)
        expected_sizes["exporter_splitter"] = list(
            self.window.exporter_splitter.sizes()
        )
        self.window._save_ui_state()

        restored = ProxLocalApp()
        try:
            restored.show()
            self.qt_app.processEvents()
            for index, name in ((2, "arranger_splitter"), (3, "exporter_splitter")):
                restored.workflow_tabs.setCurrentIndex(index)
                self.qt_app.processEvents()
                QTest.qWait(25)
                self.assertEqual(
                    getattr(restored, name).sizes(),
                    expected_sizes[name],
                    name,
                )
        finally:
            with patch(
                "prox_local_core.projects.QMessageBox.question",
                return_value=QMessageBox.StandardButton.Discard,
            ):
                restored.close()

    def test_text_selection_is_visible_and_row_selection_stays_transparent(self):
        palette = self.window.palette()
        self.assertEqual(palette.color(QPalette.ColorRole.Highlight).alpha(), 0)
        stylesheet = self.window.styleSheet()
        self.assertIn("selection-background-color: transparent", stylesheet)
        self.assertIn(
            "selection-background-color: {}; selection-color: {};".format(
                self.window.colors["accent"],
                self.window.colors["accent_text"],
            ),
            stylesheet,
        )
        self.assertIn("QLabel { background: transparent; }", stylesheet)
        self.assertIn("QCheckBox, QRadioButton { background: transparent; }", stylesheet)
        self.assertIn("QTabWidget, QTabBar", stylesheet)
        self.assertIn("QTabBar#WorkflowTabBar::tab:selected", stylesheet)
        self.assertIn("QPushButton:hover", stylesheet)
        self.assertNotIn("QPushButton:pressed", stylesheet)
        self.assertNotIn("QPushButton#PrimaryButton:pressed", stylesheet)
        self.assertNotIn("QPushButton#AccentButton:pressed", stylesheet)
        self.assertIn("QPushButton#PrimaryButton:hover", stylesheet)
        self.assertIn("QPushButton#AccentButton:hover", stylesheet)
        self.assertIn(
            "stop: 0 #ff9bdd, stop: 0.48 {}, stop: 1 #d84ca8".format(
                self.window.colors["primary"]
            ),
            stylesheet,
        )
        self.assertIn(
            "stop: 0 #b5afff, stop: 0.48 {}, stop: 1 #5e57b8".format(
                self.window.colors["accent"]
            ),
            stylesheet,
        )
        self.assertIn("background: {};".format(self.window.colors["soft"]), stylesheet)
        self.assertIn("background: {};".format(self.window.colors["line"]), stylesheet)
        self.assertIn(
            "stop: 0.48 {}".format(self.window.colors["primary_hover"]),
            stylesheet,
        )
        self.assertIn(
            "stop: 0.48 {}".format(self.window.colors["accent_hover"]),
            stylesheet,
        )
        self.assertIn(
            "QMenu::item:selected {{\n                color: {}; background: {};\n            }}".format(
                self.window.colors["accent_text"],
                self.window.colors["accent"],
            ),
            stylesheet,
        )
        self.assertIn("stop: 0 #ff9bdd", stylesheet)
        self.assertIn("border-top: 1px solid #11161d;", stylesheet)
        self.assertIn("border-bottom: 1px solid #5e57b8;", stylesheet)
        selected_tab_start = stylesheet.index(
            "QTabBar#WorkflowTabBar::tab:selected {"
        )
        selected_tab_end = stylesheet.index(
            "QTabBar#WorkflowTabBar::tab:selected:hover {"
        )
        selected_tab_style = stylesheet[selected_tab_start:selected_tab_end]
        self.assertIn(
            "color: {};".format(self.window.colors["accent_text"]),
            selected_tab_style,
        )
        self.assertIn(
            "stop: 0 #b5afff, stop: 0.48 {}, stop: 1 #5e57b8".format(
                self.window.colors["accent"]
            ),
            selected_tab_style,
        )

    def test_buttons_do_not_use_animated_graphic_effects(self):
        for button in self.window.findChildren(QPushButton):
            with self.subTest(button=button.accessibleName() or button.text()):
                self.assertIsNone(button.graphicsEffect())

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

    def test_arranger_selects_and_displays_upscale_per_card(self):
        self.window.default_upscale_engine = Engine.AI_GENERAL
        source = self.make_card("select-upscale.png")
        original = self.window.card_library.add_manual_images([Path(source.path)])[0]
        ultra_output = self.window.card_library.output_path_for(
            original, 4, "ultrasharp"
        )
        span_output = self.window.card_library.output_path_for(
            original, 4, "nomosuni-span"
        )
        ultra_output.parent.mkdir(parents=True, exist_ok=True)
        for output, engine, color, size in (
            (ultra_output, Engine.AI_ULTRASHARP, "blue", (48, 64)),
            (span_output, Engine.AI_SPAN, "green", (96, 128)),
        ):
            metadata = PngInfo()
            metadata.add_text(UPSCALE_ENGINE_METADATA_KEY, engine.value)
            Image.new("RGB", size, color).save(output, pnginfo=metadata)

        self.window._refresh_library_grid(original)
        self.window.cards = [Card(str(original))]
        self.window.refresh_cards()
        selector = self.window.card_tree.cellWidget(0, 3)
        self.assertEqual(selector.count(), 3)
        self.assertEqual(selector.itemText(0), "Original")
        self.assertEqual(self.window.card_tree.item(0, 2).text(), "500×700")

        def arranged_card_pixel():
            image = self.window.canvas._pixmap.toImage()
            layout = self.window._preview_geometry[4]
            x = round(
                (layout["column_positions"][0] + float(self.window.settings["card_width"]) / 2)
                * image.width()
                / layout["page_width"]
            )
            y = round(
                (layout["row_positions"][0] + float(self.window.settings["card_height"]) / 2)
                * image.height()
                / layout["page_height"]
            )
            return image.pixelColor(x, y)

        self.assertEqual(arranged_card_pixel(), QColor("red"))
        selector.setCurrentIndex(selector.findData(str(ultra_output)))
        self.assertEqual(self.window.cards[0].upscaled_path, str(ultra_output))
        selector = self.window.card_tree.cellWidget(0, 3)
        self.assertEqual(selector.currentText(), Engine.AI_ULTRASHARP.value)
        self.assertEqual(self.window.card_tree.item(0, 2).text(), "48×64")
        self.assertEqual(arranged_card_pixel(), QColor("blue"))
        self.window.add_library_to_decklist()
        self.assertEqual(self.window.cards[0].upscaled_path, str(ultra_output))

        selector.setCurrentIndex(selector.findData(str(span_output)))
        self.assertEqual(self.window.cards[0].upscaled_path, str(span_output))
        self.assertEqual(self.window.card_tree.item(0, 2).text(), "96×128")
        self.assertEqual(arranged_card_pixel(), QColor("green"))
        self.assertEqual(
            self.window.card_tree.cellWidget(0, 3).currentText(),
            Engine.AI_SPAN.value,
        )

        self.window.undo()
        self.assertEqual(self.window.cards[0].upscaled_path, str(ultra_output))
        self.assertEqual(self.window.card_tree.item(0, 2).text(), "48×64")
        self.assertEqual(arranged_card_pixel(), QColor("blue"))
        self.window.redo()
        self.assertEqual(self.window.cards[0].upscaled_path, str(span_output))
        self.assertEqual(self.window.card_tree.item(0, 2).text(), "96×128")
        self.assertEqual(arranged_card_pixel(), QColor("green"))

        selector = self.window.card_tree.cellWidget(0, 3)
        selector.setCurrentIndex(0)
        self.assertIsNone(self.window.cards[0].upscaled_path)
        self.assertEqual(self.window.card_tree.item(0, 2).text(), "500×700")
        self.assertEqual(arranged_card_pixel(), QColor("red"))
        new_output = self.window.card_library.output_path_for(
            original, 4, "ultrasharp"
        )
        metadata = PngInfo()
        metadata.add_text(
            UPSCALE_ENGINE_METADATA_KEY,
            Engine.AI_ULTRASHARP.value,
        )
        Image.new("RGB", (48, 64), "purple").save(new_output, pnginfo=metadata)
        self.window._refresh_arranged_upscale_options(original)
        selector = self.window.card_tree.cellWidget(0, 3)
        self.assertIsNone(selector.currentData())
        self.assertNotEqual(selector.findData(str(new_output)), -1)
        self.window.add_library_to_decklist()
        self.assertIsNone(self.window.cards[0].upscaled_path)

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

    def test_preview_drag_swaps_occupied_slots(self):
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
        self.assertEqual(self.window.settings["card_positions"], {"0": 1, "1": 0})

    def test_preview_drag_moves_to_empty_slot_and_reset(self):
        card = self.make_card("empty-slot-position.png")
        self.window.cards = [card]
        self.window.refresh_cards()
        self.qt_app.processEvents()
        page_x, page_y, width, height, layout, _ = self.window._preview_geometry
        start = (
            page_x
            + round(
                (
                    layout["column_positions"][0]
                    + layout["bleed"]
                    + self.window.settings["card_width"] / 2
                )
                * width
                / layout["page_width"]
            ),
            page_y
            + round(
                (
                    layout["row_positions"][0]
                    + layout["bleed"]
                    + self.window.settings["card_height"] / 2
                )
                * height
                / layout["page_height"]
            ),
        )
        self.assertEqual(layout["capacity"], 9)
        target_row, target_column = divmod(8, layout["columns"])
        target = (
            page_x
            + round(
                (
                    layout["column_positions"][target_column]
                    + layout["bleed"]
                    + self.window.settings["card_width"] / 2
                )
                * width
                / layout["page_width"]
            ),
            page_y
            + round(
                (
                    layout["row_positions"][target_row]
                    + layout["bleed"]
                    + self.window.settings["card_height"] / 2
                )
                * height
                / layout["page_height"]
            ),
        )
        self.window.drag_start(*start)
        self.window.drag_end(*target)
        position = self.window.settings["card_positions"].get("0")
        self.assertEqual(position, 8)
        self.assertEqual(self.window._item_index_at(*target), 0)
        preview = self.window.canvas._pixmap.toImage()
        moved_center = (
            round(
                (
                    layout["column_positions"][target_column]
                    + layout["bleed"]
                    + self.window.settings["card_width"] / 2
                )
                * preview.width()
                / layout["page_width"]
            ),
            round(
                (
                    layout["row_positions"][target_row]
                    + layout["bleed"]
                    + self.window.settings["card_height"] / 2
                )
                * preview.height()
                / layout["page_height"]
            ),
        )
        self.assertEqual(preview.pixelColor(*moved_center).name(), "#ff0000")
        self.assertEqual(
            any(
                preview.pixelColor(x, preview.height() - 1).name() == "#000000"
                for x in range(preview.width())
            ),
            True,
        )

        reset_button = next(
            (button for button in self.window.findChildren(QPushButton)
             if button.text() == "Reset all card positions"),
            None,
        )
        self.assertIsNotNone(reset_button)
        QTest.mouseClick(reset_button, Qt.MouseButton.LeftButton)
        self.assertEqual(self.window.settings["card_positions"], {})
        self.window.undo()
        self.assertEqual(self.window.settings["card_positions"].get("0"), 8)

    def test_adding_card_after_rearranging_avoids_occupied_default_slot(self):
        first = self.make_card("arranged-first.png")
        second = self.make_card("arranged-second.png", "blue")
        self.window.cards = [first, second]
        self.window.refresh_cards()
        self.qt_app.processEvents()
        page_x, page_y, width, height, layout, _ = self.window._preview_geometry

        def slot_center(slot):
            row, column = divmod(slot, layout["columns"])
            return (
                page_x
                + round(
                    (
                        layout["column_positions"][column]
                        + layout["bleed"]
                        + self.window.settings["card_width"] / 2
                    )
                    * width
                    / layout["page_width"]
                ),
                page_y
                + round(
                    (
                        layout["row_positions"][row]
                        + layout["bleed"]
                        + self.window.settings["card_height"] / 2
                    )
                    * height
                    / layout["page_height"]
                ),
            )

        self.window.drag_start(*slot_center(0))
        self.window.drag_end(*slot_center(2))
        self.assertEqual(self.window.settings["card_positions"], {"0": 2})

        added = self.make_card("new-decklist-card.png", "green")
        with patch.object(self.window, "default_upscaled_path_for", return_value=None):
            with patch.object(
                self.window.card_library, "existing_upscaled_path_for", return_value=None
            ):
                self.window._add_paths_to_decklist([added.path])

        self.assertEqual(len(self.window.cards), 3)
        self.assertEqual(self.window.settings["card_positions"], {"0": 2, "2": 0})
        self.assertEqual(self.window._item_index_at(*slot_center(2)), 0)

    def test_preview_drag_shows_source_and_drop_target_feedback(self):
        first = self.make_card("drag-source.png")
        second = self.make_card("drag-target.png", "blue")
        self.window.cards = [first, second]
        self.window.refresh_cards()
        self.qt_app.processEvents()
        page_x, page_y, width, height, layout, _ = self.window._preview_geometry
        scale_x = width / layout["page_width"]
        scale_y = height / layout["page_height"]
        source = QPoint(
            page_x
            + round(
                (
                    layout["column_positions"][0]
                    + layout["bleed"]
                    + self.window.settings["card_width"] / 2
                )
                * scale_x
            ),
            page_y
            + round(
                (
                    layout["row_positions"][0]
                    + layout["bleed"]
                    + self.window.settings["card_height"] / 2
                )
                * scale_y
            ),
        )
        target = QPoint(
            page_x
            + round(
                (
                    layout["column_positions"][1]
                    + layout["bleed"]
                    + self.window.settings["card_width"] / 2
                )
                * scale_x
            ),
            source.y(),
        )

        QTest.mousePress(
            self.window.canvas,
            Qt.MouseButton.LeftButton,
            pos=source,
        )
        QTest.mouseMove(self.window.canvas, target)
        self.qt_app.processEvents()
        self.assertEqual(self.window.canvas._drag_start_index, 0)
        self.assertEqual(self.window.canvas._drag_target_index, 1)

        QTest.mouseRelease(
            self.window.canvas,
            Qt.MouseButton.LeftButton,
            pos=target,
        )
        self.assertEqual(self.window.settings["card_positions"], {"0": 1, "1": 0})
        self.assertIsNone(self.window.canvas._drag_start_index)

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

    def test_exporter_preview_tracks_arranger_pages_without_taking_over_card_hits(self):
        self.window.cards = [
            self.make_card("preview-{}.png".format(index), size=(120, 160))
            for index in range(10)
        ]
        self.window.refresh_cards()
        self.qt_app.processEvents()
        self.assertFalse(self.window.export_canvas._pixmap.isNull())
        self.assertEqual(self.window.export_page_info.text(), "PAGE 1 / 2")

        self.window.change_page(1)
        self.wait_until(
            lambda: self.window.export_page_info.text() == "PAGE 2 / 2"
            and not self.window.export_canvas._pixmap.isNull()
            and self.window.export_canvas._message == ""
        )

        self.assertEqual(self.window._preview_geometry[-1], 1)
        self.assertEqual(self.window.page_info.text(), "PAGE 2 / 2")

    def test_exporter_preview_can_zoom_pan_and_reset(self):
        self.window.cards = [self.make_card("zoom-export.png")]
        self.window.refresh_cards()
        self.wait_until(lambda: not self.window.export_canvas._pixmap.isNull())

        canvas = self.window.export_canvas
        fit_size = canvas._pixmap.size()
        self.window.export_zoom_in_button.click()
        self.assertEqual(canvas._zoom_factor, 1.25)
        self.window.export_zoom_out_button.click()
        self.assertEqual(canvas._zoom_factor, 1.0)
        self.window.export_zoom_out_button.click()
        self.assertEqual(canvas._zoom_factor, 1.0)
        self.window.export_zoom_in_button.click()
        for _ in range(20):
            self.window.export_zoom_in_button.click()
        self.assertEqual(canvas._zoom_factor, 4.0)
        self.wait_until(
            lambda: canvas._rendered_zoom_factor == 4.0
            and canvas._pixmap.width() > fit_size.width() * 3
        )
        self.assertGreaterEqual(canvas._pixmap.width(), fit_size.width() * 3)
        self.window.export_zoom_out_button.click()
        self.assertEqual(canvas._zoom_factor, 3.814697265625)
        self.window.export_zoom_in_button.click()
        start = QPoint(canvas.width() // 2, canvas.height() // 2)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(canvas, start + QPoint(12, 8), delay=10)
        QTest.mouseRelease(
            canvas, Qt.MouseButton.LeftButton, pos=start + QPoint(12, 8)
        )
        self.assertNotEqual(canvas._pan_offset, QPointF())

        self.window.export_zoom_reset_button.click()
        self.assertEqual(canvas._zoom_factor, 1.0)
        self.assertEqual(canvas._pan_offset, QPointF())

    def test_library_preview_can_zoom_pan_and_reset(self):
        card = self.make_card("zoom-library.png")
        preview = self.window.library_preview
        preview.set_source_pixmap(QPixmap(card.path))
        self.qt_app.processEvents()

        self.window.library_zoom_in_button.click()
        self.assertEqual(preview._zoom_factor, 1.25)
        self.window.library_zoom_out_button.click()
        self.assertEqual(preview._zoom_factor, 1.0)
        self.window.library_zoom_in_button.click()
        self.assertEqual(preview._zoom_factor, 1.25)
        start = QPoint(preview.width() // 2, preview.height() // 2)
        QTest.mousePress(preview, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(preview, start + QPoint(12, 8), delay=10)
        QTest.mouseRelease(
            preview, Qt.MouseButton.LeftButton, pos=start + QPoint(12, 8)
        )
        self.assertNotEqual(preview._pan_offset, QPointF())

        self.window.library_zoom_reset_button.click()
        self.assertEqual(preview._zoom_factor, 1.0)
        self.assertEqual(preview._pan_offset, QPointF())

    def test_library_preview_scales_to_device_pixel_ratio(self):
        preview = self.window.library_preview
        card = self.make_card("dpr-library-preview.png", size=(120, 160))
        with patch(
            "prox_local_core.library_workflow.widget_device_pixel_ratio",
            return_value=2.0,
        ):
            preview.set_source_pixmap(QPixmap(card.path))
            display = preview.pixmap()
            self.assertEqual(display.devicePixelRatio(), 2.0)
            expected = preview._zoom_rect(
                logical_pixmap_size(preview._source_pixmap),
                preview.contentsRect(),
                True,
            )
            self.assertAlmostEqual(display.width(), expected.width() * 2, delta=1)

    def test_sheet_previews_render_at_device_pixel_ratio(self):
        self.window.cards = [self.make_card("dpr-sheet-preview.png")]
        with patch(
            "prox_local_core.preview.widget_device_pixel_ratio",
            return_value=2.0,
        ):
            self.window.redraw()
            self.assertEqual(self.window.canvas._pixmap.devicePixelRatio(), 2.0)
            self.assertEqual(
                self.window.export_canvas._pixmap.devicePixelRatio(), 2.0
            )
            geometry = self.window._preview_geometry
            self.assertIsNotNone(geometry)
            self.assertAlmostEqual(
                self.window.canvas._pixmap.width(), geometry[2] * 2, delta=2
            )
            self.assertAlmostEqual(
                self.window.canvas._logical_pixmap_size().width(),
                geometry[2],
                delta=1,
            )

    def test_ctrl_wheel_zooms_library_and_exporter_previews(self):
        self.window.cards = [
            self.make_card("ctrl-wheel-{}.png".format(index), size=(120, 160))
            for index in range(10)
        ]
        self.window.refresh_cards()
        self.wait_until(lambda: not self.window.export_canvas._pixmap.isNull())
        self.window.change_page(1)
        self.wait_until(
            lambda: self.window.export_page_info.text() == "PAGE 2 / 2"
            and not self.window.export_canvas._pixmap.isNull()
        )

        page_index = self.window.page_index
        self.send_wheel(
            self.window.export_canvas,
            120,
            Qt.KeyboardModifier.ControlModifier,
        )
        self.assertEqual(self.window.export_canvas._zoom_factor, 1.25)
        self.assertEqual(self.window.page_index, page_index)
        self.send_wheel(
            self.window.export_canvas,
            -120,
            Qt.KeyboardModifier.ControlModifier,
        )
        self.assertEqual(self.window.export_canvas._zoom_factor, 1.0)
        self.assertEqual(self.window.page_index, page_index)

        self.send_wheel(
            self.window.export_canvas,
            120,
            Qt.KeyboardModifier.NoModifier,
        )
        self.assertEqual(self.window.page_index, page_index - 1)

        preview = self.window.library_preview
        preview.set_source_pixmap(QPixmap(self.make_card("ctrl-wheel-library.png").path))
        self.send_wheel(
            preview,
            120,
            Qt.KeyboardModifier.ControlModifier,
        )
        self.assertEqual(preview._zoom_factor, 1.25)
        self.send_wheel(
            preview,
            -120,
            Qt.KeyboardModifier.ControlModifier,
        )
        self.assertEqual(preview._zoom_factor, 1.0)

    def test_exporter_tint_updates_its_preview_without_tinting_arranger(self):
        self.window.workflow_tabs.setCurrentIndex(3)
        self.window.cards = [self.make_card("tint-preview.png", size=(120, 160))]
        self.window.refresh_cards()
        self.wait_until(
            lambda: not self.window.export_canvas._pixmap.isNull()
            and not self.window.canvas._pixmap.isNull()
        )
        exporter_before = self.window.export_canvas._pixmap.toImage().pixelColor(0, 0)
        arranger_before = self.window.canvas._pixmap.toImage().pixelColor(0, 0)

        self.window.tint_enable_checkbox.setChecked(True)
        self.window.tint_sliders["Cyan"].setValue(100)
        self.window.tint_sliders["Magenta"].setValue(0)
        self.window.tint_sliders["Yellow"].setValue(0)
        self.window.tint_sliders["Black"].setValue(0)
        self.window.tint_sliders["Opacity"].setValue(100)
        self.window.tint_print_values_checkbox.setChecked(False)
        self.wait_until(
            lambda: self.window.export_canvas._pixmap.toImage().pixelColor(0, 0)
            != exporter_before
        )

        self.assertEqual(
            self.window.export_canvas._pixmap.toImage().pixelColor(0, 0),
            QColor(0, 255, 255),
        )
        self.assertEqual(
            self.window.canvas._pixmap.toImage().pixelColor(0, 0),
            arranger_before,
        )

    def test_library_refresh_reuses_cached_image_dimensions(self):
        card = self.make_card("cached.png")
        with patch("prox_local_core.library.Image.open", wraps=Image.open) as open_image:
            self.window._image_size(card.path)
            self.assertEqual(open_image.call_count, 1)
            self.window._image_size(card.path)
            self.assertEqual(open_image.call_count, 1)

    def test_library_search_filters_card_filenames_and_clearing_restores_all(self):
        actions_layout = self.window.workflow_tabs.widget(0).layout().itemAt(1).layout()
        self.assertIs(actions_layout.itemAt(0).widget(), self.window.library_search)
        cards = [
            self.make_card("Blue-Eyes.png", color="blue"),
            self.make_card("dark-magician.png", color="green"),
            self.make_card("Red-Eyes.png", color="red"),
        ]
        self.window.card_library.add_manual_images([Path(card.path) for card in cards])
        self.window._refresh_library_grid()

        self.window.library_search.setText("rEd")
        visible_names = [
            self.window.library_grid.item(row).text()
            for row in range(self.window.library_grid.count())
            if not self.window.library_grid.isRowHidden(row)
        ]
        self.assertEqual(visible_names, ["Red-Eyes.png"])
        self.assertEqual(
            self.window._current_library_path().name,
            "Red-Eyes.png",
        )

        self.window.library_search.clear()
        self.assertEqual(
            sum(
                not self.window.library_grid.isRowHidden(row)
                for row in range(self.window.library_grid.count())
            ),
            3,
        )

    def test_library_count_uses_card_label(self):
        self.assertEqual(self.window.library_count.text(), "0 cards")
        first = self.make_card("first-count.png")
        self.window.card_library.add_manual_images([Path(first.path)])
        self.window._refresh_library_grid()
        self.assertEqual(self.window.library_count.text(), "1 card")

        second = self.make_card("second-count.png", color="blue")
        self.window.card_library.add_manual_images([Path(second.path)])
        self.window._refresh_library_grid()
        self.assertEqual(self.window.library_count.text(), "2 cards")

    def test_refresh_library_button_detects_external_additions_and_deletions(self):
        originals = self.window.card_library.root / "Other" / "originals"
        external_image = originals / "external-card.png"
        Image.new("RGB", (120, 160), "blue").save(external_image)

        self.window.library_refresh_button.click()
        self.wait_until(
            lambda: self.window.library_count.text() == "1 card"
            and self.window.library_refresh_button.isEnabled()
        )
        self.assertEqual(
            self.window.library_grid.item(0).data(Qt.ItemDataRole.UserRole),
            str(external_image),
        )

        external_image.unlink()
        self.window.library_refresh_button.click()
        self.wait_until(
            lambda: self.window.library_count.text() == "0 cards"
            and self.window.library_refresh_button.isEnabled()
        )
        self.assertEqual(self.window.library_grid.count(), 0)

    def test_library_thumbnail_marks_only_available_upscaled_images(self):
        source = self.make_card("badge-card.png")
        original = self.window.card_library.add_manual_images([Path(source.path)])[0]
        self.window._refresh_library_grid(original)
        item = self.window.library_grid.item(0)
        thumbnail = item.icon().pixmap(self.window.library_grid.iconSize()).toImage()
        primary_color = QColor(self.window.colors["primary"])
        self.assertFalse(
            any(
                thumbnail.pixelColor(x, y) == primary_color
                for y in range(thumbnail.height())
                for x in range(thumbnail.width())
            )
        )
        self.assertNotIn("Upscaled version available", item.toolTip())

        output = self.window.card_library.output_path_for(original)
        output.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (2000, 2800), "blue").save(output)
        self.window._refresh_library_grid(original)
        item = self.window.library_grid.item(0)
        thumbnail = item.icon().pixmap(self.window.library_grid.iconSize()).toImage()
        self.assertEqual(
            thumbnail.pixelColor(thumbnail.width() - 21, 12),
            QColor(244, 71, 136),
        )
        self.assertIn("Upscaled version available", item.toolTip())

    def test_library_preview_cycles_through_original_and_upscaled_models(self):
        source = self.make_card("preview-models.png", color="red", size=(12, 16))
        original = self.window.card_library.add_manual_images([Path(source.path)])[0]
        ultra_output = self.window.card_library.output_path_for(
            original, 4, "ultrasharp"
        )
        span_output = self.window.card_library.output_path_for(
            original, 2, "hfa2k-ludvae-span"
        )
        ultra_output.parent.mkdir(parents=True, exist_ok=True)
        for output, engine, color in (
            (ultra_output, Engine.AI_ULTRASHARP, "blue"),
            (span_output, Engine.AI_SPAN_HFA2K_2X, "green"),
        ):
            metadata = PngInfo()
            metadata.add_text(UPSCALE_ENGINE_METADATA_KEY, engine.value)
            Image.new("RGB", (48, 64), color).save(output, pnginfo=metadata)

        self.window._refresh_library_grid(original)
        self.window.library_grid.setCurrentRow(0)
        self.assertEqual(
            self.window._library_preview_paths,
            [original, ultra_output, span_output],
        )
        self.assertIn("Original", self.window.library_preview_indicator.text())
        self.assertTrue(self.window.library_preview_next.isEnabled())
        self.window.library_zoom_in_button.click()
        self.window.library_zoom_in_button.click()
        zoom_factor = self.window.library_preview._zoom_factor
        self.window.library_preview_next.click()
        self.assertEqual(self.window.library_preview._zoom_factor, zoom_factor)
        self.assertIn(Engine.AI_ULTRASHARP.value, self.window.library_preview_indicator.text())
        self.window.library_preview_next.click()
        self.assertEqual(self.window.library_preview._zoom_factor, zoom_factor)
        self.assertIn(
            Engine.AI_SPAN_HFA2K_2X.value,
            self.window.library_preview_indicator.text(),
        )
        self.window.library_preview_next.click()
        self.assertEqual(self.window.library_preview._zoom_factor, zoom_factor)
        self.assertIn("Original", self.window.library_preview_indicator.text())
        self.window.library_preview_previous.click()
        self.assertIn(
            Engine.AI_SPAN_HFA2K_2X.value,
            self.window.library_preview_indicator.text(),
        )

    def test_library_delete_selected_confirms_and_removes_both_versions(self):
        source = self.make_card("delete-card.png")
        original = self.window.card_library.add_manual_images([Path(source.path)])[0]
        output = self.window.card_library.output_path_for(original)
        output.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (2000, 2800), "blue").save(output)
        self.window._refresh_library_grid(original)
        self.window.library_grid.setCurrentRow(0)

        with patch(
            "prox_local_core.library_workflow.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ) as confirm:
            self.window.delete_selected_library_images()

        confirm.assert_called_once()
        self.assertIn("cannot be undone", confirm.call_args.args[2])
        self.assertIn("projects that use these files", confirm.call_args.args[2])
        self.assertTrue(original.is_file())
        self.assertTrue(output.is_file())

        with patch(
            "prox_local_core.library_workflow.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.delete_selected_library_images()

        self.assertFalse(original.exists())
        self.assertFalse(output.exists())
        self.assertEqual(self.window.library_grid.count(), 0)

    def test_library_context_menu_actions_order_selection_and_availability(self):
        first = self.make_card("first-library-context.png")
        second = self.make_card("second-library-context.png", color="blue")
        originals = self.window.card_library.add_manual_images(
            [Path(first.path), Path(second.path)]
        )
        output = self.window.card_library.output_path_for(originals[1])
        output.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (20, 28), "blue").save(output)
        self.window._refresh_library_grid()

        first_item = self.window.library_grid.item(0)
        second_item = self.window.library_grid.item(1)
        first_item.setSelected(True)
        second_item.setSelected(True)
        menu = self.window._library_context_menu(second_item)
        actions = menu.actions()

        self.assertEqual(
            [action.text() for action in actions],
            ["Add to decklist", "Upscale", "Delete", "Open original", "Open upscaled"],
        )
        self.assertEqual(
            {Path(item.data(Qt.ItemDataRole.UserRole)) for item in self.window.library_grid.selectedItems()},
            set(originals),
        )
        self.assertTrue(actions[3].isEnabled())
        self.assertTrue(actions[4].isEnabled())

        with patch.object(
            self.window, "add_library_to_decklist"
        ) as add_to_decklist, patch.object(
            self.window, "send_library_to_upscaler"
        ) as upscale, patch.object(
            self.window, "delete_selected_library_images"
        ) as delete, patch.object(
            self.window, "open_library_original"
        ) as open_original, patch.object(
            self.window, "open_library_upscaled"
        ) as open_upscaled:
            menu = self.window._library_context_menu(second_item)
            for action in menu.actions():
                action.trigger()

        add_to_decklist.assert_called_once()
        upscale.assert_called_once()
        delete.assert_called_once()
        open_original.assert_called_once()
        open_upscaled.assert_called_once()

    def test_library_image_queues_for_upscale_and_arranger_uses_saved_upscale(self):
        source = self.make_card("library-card.png")
        original = self.window.card_library.add_manual_images([Path(source.path)])[0]
        output = self.window.card_library.output_path_for(original)
        output.parent.mkdir(parents=True, exist_ok=True)
        metadata = PngInfo()
        metadata.add_text(UPSCALE_ENGINE_METADATA_KEY, Engine.AI_GENERAL.value)
        Image.new("RGB", (2000, 2800), "blue").save(output, pnginfo=metadata)

        self.window._refresh_library_grid(original)
        self.window.library_grid.setCurrentRow(0)
        self.qt_app.processEvents()
        self.assertEqual(self.window.library_detail_model.text(), Engine.AI_GENERAL.value)
        self.assertEqual(self.window.library_detail_category.text(), "Other")
        self.assertEqual(self.window.library_detail_upscaled_size.text(), "2000 × 2800 px")
        self.assertEqual(self.window.library_detail_original_path.text(), str(original))
        self.assertEqual(self.window.library_detail_upscaled_path.text(), str(output))
        self.assertGreater(self.window.library_grid.iconSize().height(), 100)
        self.assertFalse(self.window.library_preview.pixmap().isNull())
        initial_preview_size = self.window.library_preview.pixmap().size()
        self.window.library_preview_splitter.setSizes([380, 140])
        self.qt_app.processEvents()
        self.assertNotEqual(
            self.window.library_preview.pixmap().size(),
            initial_preview_size,
        )

        self.window.send_library_to_upscaler()
        self.assertEqual(len(self.window._upscale_queue_paths), 1)
        self.assertEqual(self.window._upscale_queue_paths[0], original)

        self.window.workflow_tabs.setCurrentIndex(0)
        self.window.add_library_to_decklist()
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 0)
        self.assertEqual(len(self.window.cards), 1)
        self.assertEqual(self.window.cards[0].path, str(original))
        self.assertEqual(self.window.cards[0].upscaled_path, str(output))
        self.assertEqual(
            self.window.library_decklist_editor.toPlainText(),
            "@local 1 {}".format(json.dumps(os.path.abspath(original))),
        )

    def test_upscale_button_shows_ai_engine_missing_until_installed(self):
        with patch(
            "prox_local_core.upscaler_workflow.is_runtime_installed",
            return_value=False,
        ):
            self.window._refresh_upscale_queue()
            self.assertEqual(
                self.window.upscale_start_button.text(),
                "AI engine missing — click to install",
            )
            self.assertTrue(self.window.upscale_start_button.isEnabled())

        with patch(
            "prox_local_core.upscaler_workflow.is_runtime_installed",
            return_value=True,
        ):
            self.window._refresh_upscale_queue()
            self.assertEqual(
                self.window.upscale_start_button.text(),
                "Upscale queued images",
            )
            self.assertFalse(self.window.upscale_start_button.isEnabled())

            image = self.make_card("needs-ai.png")
            self.window.queue_upscale_paths([image.path])
            self.assertTrue(self.window.upscale_start_button.isEnabled())

    def test_missing_ai_engine_button_opens_settings_and_installs(self):
        image = self.make_card("needs-ai.png")
        self.window.queue_upscale_paths([image.path])
        self.window.default_upscale_engine = Engine.AI_GENERAL

        with patch(
            "prox_local_core.upscaler_workflow.is_runtime_installed",
            return_value=False,
        ), patch.object(self.window, "show_settings") as show_settings, patch(
            "prox_local_core.upscaler_workflow.install_runtime",
            return_value="/fake/ai/runtime",
        ) as install_runtime, patch.object(
            QMessageBox, "question"
        ) as question:
            self.window.upscale_start_button.click()
            self.wait_until(lambda: not self.window._upscale_installing)
            show_settings.assert_called_once_with()
            question.assert_not_called()
            install_runtime.assert_called_once()

        self.assertEqual(
            self.window.upscale_status.text(),
            "CPU AI engine installed and ready.",
        )

    def test_completed_upscale_can_be_queued_for_another_engine(self):
        image = self.make_card("switch-engine.png")
        original = self.window.card_library.add_manual_images([Path(image.path)])[0]
        self.window.queue_upscale_paths([original])
        key = os.path.normcase(os.path.abspath(original))
        self.window._upscale_states[key].update(status="Done", progress=100)
        previous_output = self.window.card_library.output_path_for(
            original, 4, "nomosuni-span"
        )
        previous_output.parent.mkdir(parents=True, exist_ok=True)
        previous_output.touch()

        gpu_engine = Engine.AI_VULKAN_HFA2K
        self.window.upscale_engine_selector.setCurrentIndex(
            self.window.upscale_engine_selector.findData(gpu_engine.value)
        )
        self.assertEqual(self.window._upscale_states[key]["status"], "Queued")

        with patch(
            "prox_local_core.upscaler_workflow.threading.Thread"
        ) as worker, patch.object(self.window, "_ai_engine_missing", return_value=False):
            worker.return_value.is_alive.return_value = True
            self.window.start_upscale_queue()
            self.assertEqual(worker.call_args.kwargs["args"][0], (original,))
            self.assertEqual(worker.call_args.kwargs["args"][1], gpu_engine)

        self.window._upscale_timer.stop()

    def test_upscale_elapsed_time_uses_minutes_and_seconds(self):
        self.assertEqual(self.window._elapsed_for_state({"elapsed": 0}), "0m00s")
        self.assertEqual(self.window._elapsed_for_state({"elapsed": 59.9}), "0m59s")
        self.assertEqual(self.window._elapsed_for_state({"elapsed": 60}), "1m00s")
        self.assertEqual(self.window._elapsed_for_state({"elapsed": 125}), "2m05s")

    def test_tint_presets_ignore_legacy_file(self):
        presets_path = self.window._tint_presets_path
        presets_path.unlink()
        legacy_path = Path(self.temp_dir.name) / "PDF CMYK Tint" / "presets.json"
        legacy_path.parent.mkdir(parents=True)
        legacy_path.write_text(
            json.dumps({"Legacy preset": next(iter(self.window.tint_presets.values()))}),
            encoding="utf-8",
        )

        self.window._initialize_tint_workflow()

        self.assertNotIn("Legacy preset", self.window.tint_presets)
        self.assertTrue(presets_path.is_file())

    def test_tint_presets_use_local_app_data(self):
        local_app_data = Path(self.temp_dir.name) / "Local"
        roaming_app_data = Path(self.temp_dir.name) / "Roaming"
        roaming_presets = (
            roaming_app_data / "ProxLocal" / "tint-presets.json"
        )
        roaming_presets.parent.mkdir(parents=True)
        roaming_presets.write_text(
            json.dumps({"Roaming preset": next(iter(self.window.tint_presets.values()))}),
            encoding="utf-8",
        )

        with patch.dict(
            os.environ,
            {
                "LOCALAPPDATA": str(local_app_data),
                "APPDATA": str(roaming_app_data),
            },
        ):
            self.window._initialize_tint_workflow()

        self.assertEqual(
            self.window._tint_presets_path,
            local_app_data / "ProxLocal" / "tint-presets.json",
        )
        self.assertNotIn("Roaming preset", self.window.tint_presets)

    def test_decklist_syncs_arrange_and_can_send_images_to_upscale(self):
        source = self.make_card("limitless-card.png")
        original = self.window.card_library.add_manual_images([Path(source.path)])[0]
        self.window.library_decklist_editor.setPlainText(
            "@local 4 {}".format(json.dumps(os.path.abspath(original)))
        )
        self.window.sync_decklist_to_arranger()
        self.assertEqual(self.window.cards[0].count, 4)
        self.assertEqual(self.window._latest_deck_paths, [Path(original)])
        self.assertEqual(self.window.cards[0].path, str(original))

        self.window.send_deck_upscale_button.click()
        self.assertEqual(self.window.workflow_tabs.currentIndex(), 1)
        self.assertEqual(self.window._upscale_queue_paths, [original])

    def test_decklist_and_arranger_stay_synchronized_for_local_images(self):
        card = self.make_card("local-card.png")
        row = "@local 3 {}".format(json.dumps(os.path.abspath(card.path)))
        self.window.library_decklist_editor.setPlainText(row)
        self.assertFalse(self.window.send_deck_upscale_button.isEnabled())
        self.wait_until(lambda: len(self.window.cards) == 1)

        self.assert_same_path(self.window.cards[0].path, card.path)
        self.assertEqual(self.window.cards[0].count, 3)
        self.assertEqual(self.window.project_data()["decklist"], row)

        self.window.cards[0].count = 5
        self.window.refresh_cards()
        expected = "@local 5 {}".format(json.dumps(os.path.abspath(card.path)))
        self.assertEqual(self.window.library_decklist_editor.toPlainText(), expected)
        self.assertEqual(self.window.project_data()["decklist"], expected)

    def test_invalid_decklist_keeps_current_arrangement(self):
        card = self.make_card("existing-card.png")
        self.window.cards = [card]
        self.window.refresh_cards()
        self.window.library_decklist_editor.setPlainText("not a valid card row")
        self.wait_until(
            lambda: self.window.limitless_status.text().startswith("Decklist not synced:")
        )

        self.assertEqual(len(self.window.cards), 1)
        self.assertEqual(self.window.cards[0].path, card.path)
        self.assertEqual(
            self.window.project_data()["decklist"], "not a valid card row"
        )

    def test_limitless_panel_fetches_and_enables_deck_actions(self):
        original = (
            self.window.card_library.root
            / "Limitless"
            / "originals"
            / "Duskull-PRE-35.png"
        )
        original.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (500, 700), "red").save(original)
        self.window.library_decklist_editor.setPlainText("4 Duskull PRE 35")

        with patch.object(
            self.window.card_library,
            "add_limitless_card",
            return_value=original,
        ):
            self.wait_until(lambda: self.window._library_import_active)
            self.assertTrue(self.window.limitless_cancel_button.isEnabled())
            self.wait_until(
                lambda: not self.window._library_import_active
                and len(self.window.cards) == 1
            )

        self.assertEqual(self.window._latest_deck_paths, [original])
        self.assertEqual(self.window._library_quantity_by_path[
            os.path.normcase(os.path.abspath(original))
        ], 4)
        self.assertTrue(self.window.send_deck_upscale_button.isEnabled())
        self.assertEqual(self.window.cards[0].count, 4)
        self.assertIn(
            "[Library] 1 image(s) synchronized from the decklist.",
            self.window.console_log.toPlainText(),
        )
        self.assertFalse(self.window.limitless_status.isVisible())
        self.assertFalse(self.window.library_status.isVisible())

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
        dialog_patch = patch.object(
            self.window, "_show_export_complete_dialog"
        )
        show_dialog = dialog_patch.start()
        self.addCleanup(dialog_patch.stop)
        with patch(
            "prox_local_core.exporting.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ), patch(
            "prox_local_core.exporting.QFileDialog.getSaveFileName",
            return_value=(output, "PDF document (*.pdf)"),
        ):
            self.window.export_pdf()
        self.wait_until(lambda: self.window.status.text().startswith("PDF exported:"))
        show_dialog.assert_called_once_with(output)
        with open(output, "rb") as file:
            self.assertTrue(file.read(5).startswith(b"%PDF"))


class InstallAITests(unittest.TestCase):
    @patch("prox_local_core.upscaler.cpu_runtime.install_runtime")
    def test_install_ai_engines_returns_zero_on_success(self, mock_install):
        mock_install.return_value = "/fake/ai/runtime"
        self.assertEqual(prox_local.install_ai_engines(), 0)
        mock_install.assert_called_once()

    @patch("prox_local_core.upscaler.cpu_runtime.install_runtime")
    def test_install_ai_engines_returns_nonzero_on_failure(self, mock_install):
        from prox_local_core.upscaler.cpu_runtime import AIInstallError

        mock_install.side_effect = AIInstallError("boom")
        self.assertEqual(prox_local.install_ai_engines(), 1)
