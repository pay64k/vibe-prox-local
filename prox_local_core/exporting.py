import os
import queue
import threading

from PIL import Image
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

from .config import MM_PER_INCH, layout_for
from .rendering import render_page


class ExportMixin:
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
        dialog = QProgressDialog("Rendering PDF pages", "", 0, total_pages, self)
        dialog.setWindowTitle("Exporting PDF")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setCancelButton(None)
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
                with Image.open(card.path) as image:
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

    def export_pdf(self):
        if not self.cards:
            QMessageBox.information(self, "No cards", "Import at least one card image before exporting.")
            return
        try:
            settings = self.read_settings()
        except (ValueError, TypeError) as error:
            QMessageBox.critical(self, "Invalid layout", str(error))
            return
        warnings = self.image_warnings()
        if warnings and QMessageBox.question(
            self,
            "Low-resolution images",
            "Some images may print soft at {} DPI:\n\n{}\n\nExport anyway?".format(
                settings["dpi"], "\n".join(warnings[:8])
            ),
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
            progress_dialog = self._export_progress_dialog(total_pages)
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "PDF export failed", str(error))
            return

        self.status.setText("Exporting PDF")
        export_events = queue.Queue()

        def export():
            completed_pages = 0

            def render_and_report(page_items):
                nonlocal completed_pages
                page = render_page(
                    settings,
                    layout,
                    page_items,
                    dpi=settings["dpi"],
                )
                completed_pages += 1
                export_events.put(("progress", completed_pages))
                return page

            def pages():
                for page_index in range(layout["pages"]):
                    page_items = items[
                        page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]
                    ]
                    yield render_and_report(page_items)

            try:
                page_iterator = pages()
                first_page = next(page_iterator)
                first_page.save(
                    path,
                    "PDF",
                    resolution=settings["dpi"],
                    save_all=True,
                    append_images=page_iterator,
                )
            except Exception as error:
                export_events.put(("error", str(error)))
            else:
                export_events.put(("done", os.path.basename(path)))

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
                self.status.setText("PDF exported: {}".format(value))
            else:
                self.status.setText("PDF export failed")
                QMessageBox.critical(self, "PDF export failed", value)

        progress_timer = QTimer(self)
        progress_timer.timeout.connect(poll_export)
        progress_timer.start(50)
        self._export_progress_timer = progress_timer
        worker = threading.Thread(target=export, daemon=True)
        self._export_worker = worker
        worker.start()
