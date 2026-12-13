import os
import queue
import tempfile
import threading

from PIL import Image
from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

from .config import MM_PER_INCH, layout_for
from .rendering import render_page
from .rendering import card_image_path
from .tinting import apply_tint_to_pdf


class _ExportCancelled(Exception):
    pass


class ExportMixin:
    def _show_export_complete_dialog(self, path):
        dialog = QMessageBox(self)
        dialog.setWindowTitle("PDF exported")
        dialog.setText("PDF exported successfully:\n{}".format(path))
        open_file_button = dialog.addButton("Open file", QMessageBox.ButtonRole.AcceptRole)
        open_folder_button = dialog.addButton("Open folder", QMessageBox.ButtonRole.AcceptRole)
        dialog.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        dialog.exec()

        clicked_button = dialog.clickedButton()
        if clicked_button == open_file_button:
            target = os.path.abspath(path)
            description = "the exported PDF"
        elif clicked_button == open_folder_button:
            target = os.path.dirname(os.path.abspath(path))
            description = "the export folder"
        else:
            return

        if not QDesktopServices.openUrl(QUrl.fromLocalFile(target)):
            QMessageBox.critical(
                self,
                "Could not open location",
                "Could not open {}:\n{}".format(description, target),
            )

    def suggested_pdf_filename(self):
        if not getattr(self, "project_path", None):
            return "unsaved-project.pdf"
        project_path = self.project_path
        basename = os.path.basename(project_path)
        lower_basename = basename.lower()
        project_suffix = ".proxlocal.json"
        if lower_basename.endswith(project_suffix):
            stem = basename[:-len(project_suffix)]
        else:
            stem = os.path.splitext(basename)[0]
        if not stem:
            return ""
        return os.path.join(os.path.dirname(project_path), stem + ".pdf")

    def _export_progress_dialog(self, total_pages):
        dialog = QProgressDialog("Rendering PDF pages", "Cancel", 0, total_pages, self)
        dialog.setWindowTitle("Exporting PDF")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setMinimumDuration(0)
        dialog.setMinimumWidth(390)
        dialog.show()
        return dialog

    def image_warnings(self):
        warnings = []
        required_w = float(self.settings["card_width"]) / MM_PER_INCH * self.settings["dpi"]
        required_h = float(self.settings["card_height"]) / MM_PER_INCH * self.settings["dpi"]
        minimum_resolution_ratio = 0.9
        for card in self.cards:
            try:
                with Image.open(card_image_path(card)) as image:
                    width, height = image.size
                if (
                    width < required_w * minimum_resolution_ratio
                    or height < required_h * minimum_resolution_ratio
                ):
                    warnings.append(
                        "{} ({}×{}, needs about {}×{})".format(
                            os.path.basename(card.path),
                            round(width),
                            round(height),
                            round(required_w),
                            round(required_h),
                        )
                    )
            except OSError:
                warnings.append("{} (file unavailable)".format(os.path.basename(card.path)))
        return warnings

    def unupscaled_image_warnings(self):
        return [
            os.path.basename(card.path)
            for card in self.cards
            if not card.upscaled_path or not os.path.isfile(card.upscaled_path)
        ]

    def export_pdf(self):
        if not self.cards:
            QMessageBox.information(self, "No cards", "Import at least one card image before exporting.")
            return
        try:
            settings = self.read_settings()
            tint_settings = self.read_tint_settings()
        except (ValueError, TypeError) as error:
            QMessageBox.critical(self, "Invalid layout", str(error))
            return
        warnings = self.image_warnings()
        unupscaled = self.unupscaled_image_warnings()
        warning_parts = []
        if unupscaled:
            warning_parts.append(
                "These images have no upscaled copy and will use their originals:\n"
                + "\n".join(unupscaled[:8])
                + ("\n…and {} more.".format(len(unupscaled) - 8) if len(unupscaled) > 8 else "")
            )
        if warnings:
            warning_parts.append(
                "Some images may print soft at {} DPI:\n{}".format(
                    settings["dpi"], "\n".join(warnings[:8])
                )
            )
        if warning_parts and QMessageBox.question(
            self,
            "Image warnings",
            "\n\n".join(warning_parts) + "\n\nExport anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export print-ready PDF",
            self.suggested_pdf_filename(),
            "PDF document (*.pdf)",
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            items = self.expanded_cards()
            layout = layout_for(settings, len(items))
            total_pages = layout["pages"]
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "PDF export failed", str(error))
            return

        progress_dialog = self._export_progress_dialog(total_pages)
        cancel_event = threading.Event()

        def cancel_export():
            cancel_event.set()
            self.status.setText("Cancelling PDF export")
            self.export_status.setText("Cancelling PDF export")

        progress_dialog.canceled.connect(cancel_export)
        self.status.setText("Exporting PDF")
        export_events = queue.Queue()

        def export():
            completed_pages = 0

            def render_and_report(page_items, page_index):
                nonlocal completed_pages
                if cancel_event.is_set():
                    raise _ExportCancelled()
                page = render_page(
                    settings,
                    dict(layout, _page_index=page_index),
                    page_items,
                    dpi=settings["dpi"],
                )
                if cancel_event.is_set():
                    raise _ExportCancelled()
                completed_pages += 1
                export_events.put(("progress", completed_pages))
                return page

            def pages():
                for page_index in range(layout["pages"]):
                    page_items = items[
                        page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]
                    ]
                    yield render_and_report(page_items, page_index)

            try:
                with tempfile.TemporaryDirectory(
                    prefix="proxlocal-export-",
                    dir=os.path.dirname(os.path.abspath(path)),
                ) as temporary_directory:
                    output_path = os.path.join(temporary_directory, "rendered.pdf")
                    final_output_path = output_path
                    if tint_settings["enabled"]:
                        final_output_path = os.path.join(
                            temporary_directory,
                            "tinted.pdf",
                        )
                    page_iterator = pages()
                    first_page = next(page_iterator)
                    first_page.save(
                        output_path,
                        "PDF",
                        resolution=settings["dpi"],
                        save_all=True,
                        append_images=page_iterator,
                    )
                    if cancel_event.is_set():
                        raise _ExportCancelled()
                    if tint_settings["enabled"]:
                        apply_tint_to_pdf(
                            output_path,
                            final_output_path,
                            cyan=tint_settings["cyan"],
                            magenta=tint_settings["magenta"],
                            yellow=tint_settings["yellow"],
                            black=tint_settings["black"],
                            opacity=tint_settings["opacity"],
                            print_values=tint_settings["print_values"],
                        )
                    if cancel_event.is_set():
                        raise _ExportCancelled()
                    os.replace(final_output_path, path)
            except _ExportCancelled:
                export_events.put(("cancelled", None))
            except Exception as error:
                export_events.put(("error", str(error)))
            else:
                export_events.put(("done", path))

        def poll_export():
            try:
                event, value = export_events.get_nowait()
            except queue.Empty:
                return
            if event == "progress":
                progress_dialog.setLabelText("Rendering PDF page {} of {}".format(value, total_pages))
                progress_dialog.setValue(value)
                return
            progress_timer.stop()
            progress_dialog.close()
            if event == "done":
                basename = os.path.basename(value)
                self.status.setText("PDF exported: {}".format(basename))
                self.export_status.setText("PDF exported: {}".format(basename))
                self._show_export_complete_dialog(value)
            elif event == "cancelled":
                self.status.setText("PDF export cancelled")
                self.export_status.setText("PDF export cancelled")
            else:
                self.status.setText("PDF export failed")
                self.export_status.setText("PDF export failed: {}".format(value))
                QMessageBox.critical(self, "PDF export failed", value)

        progress_timer = QTimer(self)
        progress_timer.timeout.connect(poll_export)
        progress_timer.start(50)
        self._export_progress_timer = progress_timer
        worker = threading.Thread(target=export, daemon=True)
        self._export_worker = worker
        worker.start()
