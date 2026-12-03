from bisect import bisect_right
import os
import queue
import threading
from collections import OrderedDict

from PIL import Image
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from .config import Card, MM_PER_INCH, PREVIEW_DPI, layout_for
from .rendering import card_image_path, render_page
from .tinting import tint_preview_image


class PreviewCanvas(QWidget):
    def __init__(self, app, parent=None, interactive=True):
        super().__init__(parent)
        self.app = app
        self.interactive = interactive
        self.setMinimumSize(320, 280)
        self.setMouseTracking(True)
        self._pixmap = QPixmap()
        self._message = "PAGE READY FOR CARDS"
        self._show_empty_hint = True

    def set_background(self, color):
        self._background = QColor(color)
        self.update()

    def set_page(self, image, layout, item_count):
        rgba = image.convert("RGBA")
        raw = rgba.tobytes("raw", "RGBA")
        qimage = QImage(
            raw,
            rgba.width,
            rgba.height,
            rgba.width * 4,
            QImage.Format.Format_RGBA8888,
        ).copy()
        self._pixmap = QPixmap.fromImage(qimage)
        self._message = ""
        self._show_empty_hint = item_count == 0
        x = (self.width() - self._pixmap.width()) // 2
        y = (self.height() - self._pixmap.height()) // 2
        if self.interactive:
            self.app._preview_geometry = (
                x,
                y,
                self._pixmap.width(),
                self._pixmap.height(),
                layout,
                item_count,
            )
        self.update()

    def set_message(self, message):
        self._pixmap = QPixmap()
        self._message = message
        self._show_empty_hint = False
        if self.interactive:
            self.app._preview_geometry = None
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), getattr(self, "_background", QColor("#12171e")))
        if self._pixmap.isNull():
            painter.setPen(QColor(self.app.colors.get("muted", "#9aa7b8")))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._message)
            return
        x = (self.width() - self._pixmap.width()) // 2
        y = (self.height() - self._pixmap.height()) // 2
        painter.drawPixmap(x, y, self._pixmap)
        if self._show_empty_hint:
            painter.setPen(QColor(self.app.colors.get("muted", "#9aa7b8")))
            painter.drawText(
                self.rect().adjusted(10, -8, -10, -8),
                Qt.AlignmentFlag.AlignCenter,
                "Add card images to build your print layout.",
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.app.schedule_redraw()

    def mousePressEvent(self, event):
        if not self.interactive:
            super().mousePressEvent(event)
            return
        point = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            self.app.drag_start(point.x(), point.y())
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self.app.show_preview_context_menu(point.x(), point.y(), event.globalPosition().toPoint())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if not self.interactive:
            super().mouseReleaseEvent(event)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position().toPoint()
            self.app.drag_end(point.x(), point.y())
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        direction = -1 if event.angleDelta().y() > 0 else 1
        self.app.change_page(direction)
        event.accept()


class PreviewMixin:
    @staticmethod
    def _preview_file_key(path):
        if not path:
            return None
        absolute_path = os.path.normcase(os.path.abspath(path))
        try:
            stat = os.stat(path)
            return absolute_path, stat.st_mtime_ns, stat.st_size
        except OSError:
            return absolute_path, None, None

    def _preview_page_key(
        self, settings, layout, items, page_index, preview_size, tint_settings=None
    ):
        page_items = items[page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]]
        return (
            tuple(sorted((key, tuple(value) if isinstance(value, list) else value) for key, value in settings.items())),
            tuple(sorted((key, tuple(value) if isinstance(value, list) else value) for key, value in layout.items())),
            page_index,
            len(items),
            preview_size,
            tuple(sorted(tint_settings.items())) if tint_settings else None,
            tuple(
                (
                    self._preview_file_key(card.path),
                    self._preview_file_key(card_image_path(card)),
                    copy_number,
                )
                for card, copy_number in page_items
            ),
        )

    def _queue_preview_page(
        self,
        settings,
        layout,
        items,
        page_index,
        preview_size,
        preview_dpi,
        priority,
        tint_settings=None,
    ):
        page_key = self._preview_page_key(
            settings, layout, items, page_index, preview_size, tint_settings
        )
        if page_key in self._preview_page_cache or page_key in self._preview_pending:
            return page_key
        page_items = items[page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]]
        snapshot_items = [
            (Card(card.path, card.count, card.upscaled_path), copy_number)
            for card, copy_number in page_items
        ]
        job = (
            page_key,
            dict(settings),
            dict(layout),
            snapshot_items,
            preview_dpi,
            preview_size,
            dict(tint_settings) if tint_settings else None,
        )
        with self._preview_job_lock:
            if self._preview_stop_event.is_set():
                return page_key
            self._preview_job_sequence += 1
            self._preview_job_queue.put((priority, self._preview_job_sequence, job))
            self._preview_pending.add(page_key)
            self._preview_worker_threads = [worker for worker in self._preview_worker_threads if worker.is_alive()]
            while len(self._preview_worker_threads) < 2:
                worker = threading.Thread(target=self._run_preview_jobs, daemon=True)
                self._preview_worker_threads.append(worker)
                worker.start()
        self._schedule_preview_poll()
        return page_key

    def _run_preview_jobs(self):
        while not self._preview_stop_event.is_set():
            with self._preview_job_lock:
                try:
                    _priority, _sequence, job = self._preview_job_queue.get_nowait()
                except queue.Empty:
                    worker = threading.current_thread()
                    if worker in self._preview_worker_threads:
                        self._preview_worker_threads.remove(worker)
                    return
            (
                page_key,
                settings,
                layout,
                page_items,
                preview_dpi,
                preview_size,
                tint_settings,
            ) = job
            try:
                preview = render_page(
                    settings,
                    layout,
                    page_items,
                    dpi=preview_dpi,
                    is_preview=True,
                    image_cache=OrderedDict(),
                )
                if tint_settings:
                    preview = tint_preview_image(
                        preview,
                        tint_settings["cyan"],
                        tint_settings["magenta"],
                        tint_settings["yellow"],
                        tint_settings["black"],
                        tint_settings["opacity"],
                        preview_dpi,
                        tint_settings["print_values"],
                    )
                preview.thumbnail(preview_size, Image.Resampling.LANCZOS)
            except Exception as error:
                self._preview_result_queue.put((page_key, None, error))
            else:
                self._preview_result_queue.put((page_key, preview, None))
            finally:
                self._preview_job_queue.task_done()

    def _schedule_preview_poll(self):
        if self._preview_poll_timer is None:
            self._preview_poll_timer = QTimer(self)
            self._preview_poll_timer.timeout.connect(self._poll_preview_results)
        if not self._preview_poll_timer.isActive():
            self._preview_poll_timer.start(25)

    def _poll_preview_results(self):
        redraw_current = False
        while True:
            try:
                page_key, preview, error = self._preview_result_queue.get_nowait()
            except queue.Empty:
                break
            self._preview_pending.discard(page_key)
            current_canvases = [
                (name, canvas)
                for name, canvas in self._preview_canvases()
                if self._preview_current_keys.get(name) == page_key
            ]
            if error is not None:
                if any(name == "arranger" for name, _canvas in current_canvases):
                    self.status.setText("Preview rendering failed: {}".format(error))
                for _name, canvas in current_canvases:
                    canvas.set_message("PREVIEW COULD NOT BE RENDERED")
            else:
                self._preview_page_cache[page_key] = preview
                self._preview_page_cache.move_to_end(page_key)
                while len(self._preview_page_cache) > 8:
                    self._preview_page_cache.popitem(last=False)
                redraw_current = redraw_current or bool(current_canvases)
        if redraw_current:
            self.redraw()
        if not self._preview_pending and self._preview_poll_timer:
            self._preview_poll_timer.stop()

    def _prefetch_next_pages(self, settings, layout, items, page_index, preview_size, preview_dpi):
        for next_page in range(page_index + 1, min(layout["pages"], page_index + 8)):
            self._queue_preview_page(settings, layout, items, next_page, preview_size, preview_dpi, priority=1)

    def _stop_preview_worker(self):
        self._preview_stop_event.set()
        if self._preview_poll_timer:
            self._preview_poll_timer.stop()
        with self._preview_job_lock:
            while True:
                try:
                    _priority, _sequence, job = self._preview_job_queue.get_nowait()
                except queue.Empty:
                    break
                self._preview_pending.discard(job[0])
                self._preview_job_queue.task_done()

    def change_page(self, amount):
        try:
            settings = self.read_settings()
            layout = layout_for(settings, len(self.expanded_cards()))
            self.page_index = max(0, min(layout["pages"] - 1, self.page_index + amount))
            self.redraw()
        except (ValueError, TypeError) as error:
            self.status.setText(str(error))

    def redraw(self):
        if not hasattr(self, "canvas"):
            return
        try:
            settings = self.read_settings()
            self.settings = settings
            items = self.expanded_cards()
            layout = layout_for(settings, len(items))
        except (ValueError, TypeError) as error:
            self.status.setText(str(error))
            for _name, canvas in self._preview_canvases():
                canvas.set_message("CHECK THE LAYOUT VALUES")
            return
        self.page_index = min(self.page_index, layout["pages"] - 1)
        page_items = items[
            self.page_index * layout["capacity"] : (self.page_index + 1) * layout["capacity"]
        ]
        page_label = "PAGE {} / {}".format(self.page_index + 1, layout["pages"])
        count_label = "{} card{}".format(len(items), "" if len(items) == 1 else "s")
        for name, canvas in self._preview_canvases():
            tint_settings = (
                self.read_tint_settings()
                if name == "exporter" and self.tint_enable_checkbox.isChecked()
                else None
            )
            page_info = self.page_info if name == "arranger" else self.export_page_info
            summary = self.layout_summary if name == "arranger" else self.export_layout_summary
            page_info.setText(page_label)
            summary.setText(count_label)
            canvas_width = max(200, canvas.width())
            canvas_height = max(200, canvas.height())
            preview_size = (max(1, canvas_width - 48), max(1, canvas_height - 40))
            scale = min(
                preview_size[0] / layout["page_width"],
                preview_size[1] / layout["page_height"],
            )
            preview_dpi = min(PREVIEW_DPI, scale * MM_PER_INCH)
            page_cache_key = self._preview_page_key(
                settings,
                layout,
                items,
                self.page_index,
                preview_size,
                tint_settings,
            )
            self._preview_current_keys[name] = page_cache_key
            if name == "arranger":
                self._preview_current_key = page_cache_key
            preview = self._preview_page_cache.get(page_cache_key)
            if preview is None:
                if self.page_index == 0:
                    preview = render_page(
                        settings,
                        layout,
                        page_items,
                        dpi=preview_dpi,
                        is_preview=True,
                        image_cache=self._preview_cache,
                    )
                    if tint_settings:
                        preview = tint_preview_image(
                            preview,
                            tint_settings["cyan"],
                            tint_settings["magenta"],
                            tint_settings["yellow"],
                            tint_settings["black"],
                            tint_settings["opacity"],
                            preview_dpi,
                            tint_settings["print_values"],
                        )
                    preview.thumbnail(preview_size, Image.Resampling.LANCZOS)
                    self._preview_page_cache[page_cache_key] = preview
                    while len(self._preview_page_cache) > 8:
                        self._preview_page_cache.popitem(last=False)
                else:
                    self._queue_preview_page(
                        settings,
                        layout,
                        items,
                        self.page_index,
                        preview_size,
                        preview_dpi,
                        priority=0,
                        tint_settings=tint_settings,
                    )
                    canvas.set_message("PREPARING PREVIEW…")
                    continue
            else:
                self._preview_page_cache.move_to_end(page_cache_key)
            canvas.set_page(preview, layout, len(page_items))
            if name == "arranger" and items:
                self._prefetch_next_pages(
                    settings,
                    layout,
                    items,
                    self.page_index,
                    preview_size,
                    preview_dpi,
                )

    def _preview_canvases(self):
        canvases = [("arranger", self.canvas)]
        export_canvas = getattr(self, "export_canvas", None)
        if export_canvas is not None:
            canvases.append(("exporter", export_canvas))
        return canvases

    def _item_index_at(self, x, y):
        geometry = getattr(self, "_preview_geometry", None)
        if not geometry:
            return None
        px, py, width, height, layout, item_count = geometry
        if not (px <= x <= px + width and py <= y <= py + height):
            return None
        local_x, local_y = x - px, y - py
        mm_x = local_x * layout["page_width"] / width
        mm_y = local_y * layout["page_height"] / height
        bleed = layout["bleed"]
        col = bisect_right(layout["column_positions"], mm_x) - 1
        row = bisect_right(layout["row_positions"], mm_y) - 1
        if col < 0 or col >= layout["columns"] or row < 0 or row >= layout["rows"]:
            return None
        slot_x = mm_x - layout["column_positions"][col]
        slot_y = mm_y - layout["row_positions"][row]
        if not (
            0 <= slot_x < float(self.settings["card_width"]) + 2 * bleed
            and 0 <= slot_y < float(self.settings["card_height"]) + 2 * bleed
        ):
            return None
        index = row * layout["columns"] + col
        return index if index < item_count else None

    def drag_start(self, x, y):
        self._drag_start_index = self._item_index_at(x, y)

    def drag_end(self, x, y):
        if self._drag_start_index is None:
            return
        target = self._item_index_at(x, y)
        source = self._drag_start_index
        self._drag_start_index = None
        if target is None:
            return
        expanded_cards = self.expanded_cards()
        capacity = layout_for(self.settings, len(expanded_cards))["capacity"]
        absolute_source = self.page_index * capacity + source
        if target == source:
            card = expanded_cards[absolute_source][0]
            self.card_tree.selectRow(self.cards.index(card))
            return
        if self.settings["sort_by_name"]:
            return
        absolute_target = self.page_index * capacity + target
        source_card = expanded_cards[absolute_source][0]
        target_card = expanded_cards[absolute_target][0]
        if source_card is target_card:
            return
        self.snapshot()
        source_index = self.cards.index(source_card)
        target_index = self.cards.index(target_card)
        self.cards[source_index], self.cards[target_index] = self.cards[target_index], self.cards[source_index]
        self.refresh_cards()

    def show_preview_context_menu(self, x, y, global_position):
        page_item_index = self._item_index_at(x, y)
        if page_item_index is None:
            return
        layout = self._preview_geometry[4]
        absolute_index = self.page_index * layout["capacity"] + page_item_index
        expanded = self.expanded_cards()
        if absolute_index >= len(expanded):
            return
        card = expanded[absolute_index][0]
        card_index = next((index for index, item in enumerate(self.cards) if item is card), None)
        if card_index is None:
            return
        self.card_tree.selectRow(card_index)
        self.card_menu.exec(global_position)
