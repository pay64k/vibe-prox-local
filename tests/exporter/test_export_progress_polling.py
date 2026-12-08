import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog, QPushButton

from prox_local_core.app import ProxLocalApp
from prox_local_core.config import Card


class ExportProgressPollingTests(unittest.TestCase):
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

    def tearDown(self):
        with patch(
            "prox_local_core.projects.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Discard,
        ):
            self.window.close()
        self.qt_app.processEvents()
        self.temp_dir.cleanup()
        self.app_data_patch.stop()

    def test_export_polling_continues_through_tint_and_all_pdf_pages(self):
        cards = []
        for index in range(10):
            path = os.path.join(self.temp_dir.name, "card-{}.png".format(index))
            Image.new("RGB", (500, 700), (index * 10, 40, 100)).save(path)
            cards.append(Card(path))
        self.window.cards = cards
        self.window.refresh_cards()
        self.window.vars["dpi"].setText("72")
        self.window.settings_changed()
        self.window.tint_enable_checkbox.setChecked(True)
        self.window.tint_sliders["Opacity"].setValue(20)
        self.window.tint_print_values_checkbox.setChecked(True)

        output = os.path.join(self.temp_dir.name, "tinted.pdf")
        with patch(
            "prox_local_core.exporting.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ), patch(
            "prox_local_core.exporting.QFileDialog.getSaveFileName",
            return_value=(output, "PDF document (*.pdf)"),
        ):
            dialog_patch = patch.object(
                self.window, "_show_export_complete_dialog"
            )
            dialog_patch.start()
            self.addCleanup(dialog_patch.stop)
            self.window.export_pdf()

        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            self.qt_app.processEvents()
            timer = self.window._export_progress_timer
            worker = self.window._export_worker
            if timer and not timer.isActive() and worker and not worker.is_alive():
                break
            time.sleep(0.01)
        else:
            self.fail("Timed out waiting for PDF export progress to finish")

        document = pymupdf.open(output)
        try:
            self.assertEqual(document.page_count, 2)
            self.assertIn("Cyan:", document[0].get_text())
            self.assertIn("Opacity: 20%", document[1].get_text())
        finally:
            document.close()
        self.assertIn("PDF exported", self.window.export_status.text())

    def test_export_complete_dialog_opens_selected_file_or_folder(self):
        output = os.path.join(self.temp_dir.name, "finished.pdf")

        for button_text, expected_target in (
            ("Open file", os.path.abspath(output)),
            ("Open folder", os.path.dirname(os.path.abspath(output))),
            ("OK", None),
        ):
            with self.subTest(button=button_text):
                def click_requested_button():
                    dialog = QApplication.activeModalWidget()
                    button = next(
                        button
                        for button in dialog.buttons()
                        if button.text() == button_text
                    )
                    button.click()

                QTimer.singleShot(0, click_requested_button)
                with patch(
                    "prox_local_core.exporting.QDesktopServices.openUrl",
                    return_value=True,
                ) as open_url:
                    self.window._show_export_complete_dialog(output)

                if expected_target is None:
                    open_url.assert_not_called()
                else:
                    self.assertEqual(open_url.call_count, 1)
                    self.assertEqual(
                        os.path.normcase(open_url.call_args.args[0].toLocalFile()),
                        os.path.normcase(expected_target),
                    )

    def test_export_can_be_cancelled_without_replacing_existing_pdf(self):
        source = os.path.join(self.temp_dir.name, "card.png")
        Image.new("RGB", (500, 700), "white").save(source)
        self.window.cards = [Card(source)]
        self.window.refresh_cards()
        self.window.vars["dpi"].setText("72")
        self.window.settings_changed()

        output = os.path.join(self.temp_dir.name, "existing.pdf")
        Path(output).write_bytes(b"existing PDF")
        render_started = threading.Event()
        finish_render = threading.Event()

        def blocking_render(*_args, **_kwargs):
            render_started.set()
            if not finish_render.wait(10):
                raise TimeoutError("Timed out waiting for the test to release PDF rendering")
            return Image.new("RGB", (100, 140), "white")

        with patch(
            "prox_local_core.exporting.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ), patch(
            "prox_local_core.exporting.QFileDialog.getSaveFileName",
            return_value=(output, "PDF document (*.pdf)"),
        ), patch(
            "prox_local_core.exporting.render_page",
            side_effect=blocking_render,
        ):
            self.window.export_pdf()
            self.assertTrue(render_started.wait(5))
            dialog = self.window.findChild(QProgressDialog)
            self.assertIsNotNone(dialog)
            cancel_button = next(
                button
                for button in dialog.findChildren(QPushButton)
                if button.text() == "Cancel"
            )
            cancel_button.click()
            self.assertEqual(self.window.status.text(), "Cancelling PDF export")
            finish_render.set()

            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                self.qt_app.processEvents()
                timer = self.window._export_progress_timer
                worker = self.window._export_worker
                if timer and not timer.isActive() and worker and not worker.is_alive():
                    break
                time.sleep(0.01)
            else:
                self.fail("Timed out waiting for PDF export cancellation")

        self.assertEqual(Path(output).read_bytes(), b"existing PDF")
        self.assertEqual(self.window.export_status.text(), "PDF export cancelled")
        self.assertFalse(
            any(name.startswith("proxlocal-export-") for name in os.listdir(self.temp_dir.name))
        )


if __name__ == "__main__":
    unittest.main()
