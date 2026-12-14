from bisect import bisect_right
import math
import os
import queue
import threading
from collections import OrderedDict

from PIL import Image
from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .config import Card, MM_PER_INCH, card_slot, layout_for
from .rendering import card_image_path, render_page
from .tinting import tint_preview_image


MAX_PREVIEW_PIXELS = 16_000_000


def widget_device_pixel_ratio(widget):
    ratio = widget.devicePixelRatioF()
    return ratio if ratio and ratio > 0 else 1.0


def logical_pixmap_size(pixmap):
    if pixmap.isNull() or pixmap.width() == 0 or pixmap.height() == 0:
        return QSize()
    ratio = pixmap.devicePixelRatio() or 1.0
    return QSize(
        max(1, round(pixmap.width() / ratio)),
        max(1, round(pixmap.height() / ratio)),
    )


class ZoomPanMixin:
    MAX_ZOOM = 4.0
    ZOOM_LEVELS = (
        1.0,
        1.25,
        1.5625,
        1.953125,
        2.44140625,
        3.0517578125,
        3.814697265625,
        MAX_ZOOM,
    )

    def _initialize_zoom_pan(self):
        self._zoom_factor = 1.0
        self._pan_offset = QPointF()
        self._pan_start = None
        self._pan_origin = QPointF()
        self._zoom_has_content = False

    def zoom_in(self):
        if not self._zoom_has_content:
            return
        next_level = next(
            (level for level in self.ZOOM_LEVELS if level > self._zoom_factor),
            self.MAX_ZOOM,
        )
        self._zoom_factor = next_level
        self._zoom_changed()

    def zoom_out(self):
        if not self._zoom_has_content:
            return
        previous_levels = [
            level for level in self.ZOOM_LEVELS if level < self._zoom_factor
        ]
        if previous_levels:
            self._zoom_factor = previous_levels[-1]
        if self._zoom_factor == 1.0:
            self._pan_offset = QPointF()
        self._zoom_changed()

    def _handle_zoom_wheel(self, event):
        if not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return False
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta > 0:
            self.zoom_in()
        elif delta < 0:
            self.zoom_out()
        event.accept()
        return True

    def reset_zoom(self):
        self._zoom_factor = 1.0
        self._pan_offset = QPointF()
        self._pan_start = None
        self._zoom_changed()

    def _zoom_changed(self):
        self._update_zoom_cursor()
        self.update()

    def _update_zoom_cursor(self):
        if self._pan_start is not None:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._zoom_has_content and self._zoom_factor > 1:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def _zoom_rect(self, source_size, viewport, fit_to_viewport):
        if source_size.isEmpty() or viewport.isEmpty():
            return QRect()
        scale = 1.0
        if fit_to_viewport:
            scale = min(
                viewport.width() / source_size.width(),
                viewport.height() / source_size.height(),
            )
        width = max(1, round(source_size.width() * scale * self._zoom_factor))
        height = max(1, round(source_size.height() * scale * self._zoom_factor))
        max_x = max(0.0, (width - viewport.width()) / 2)
        max_y = max(0.0, (height - viewport.height()) / 2)
        self._pan_offset.setX(max(-max_x, min(max_x, self._pan_offset.x())))
        self._pan_offset.setY(max(-max_y, min(max_y, self._pan_offset.y())))
        x = round(viewport.x() + (viewport.width() - width) / 2 + self._pan_offset.x())
        y = round(viewport.y() + (viewport.height() - height) / 2 + self._pan_offset.y())
        return QRect(x, y, width, height)

    def _begin_pan(self, point, image_rect):
        if self._zoom_factor <= 1 or not image_rect.contains(point):
            return False
        self._pan_start = QPointF(point)
        self._pan_origin = QPointF(self._pan_offset)
        self._update_zoom_cursor()
        return True

    def _move_pan(self, point, source_size, viewport, fit_to_viewport):
        if self._pan_start is None:
            return False
        self._pan_offset = self._pan_origin + (QPointF(point) - self._pan_start)
        self._zoom_rect(source_size, viewport, fit_to_viewport)
        self._update_zoom_cursor()
        self.update()
        return True

    def _end_pan(self):
        if self._pan_start is None:
            return False
        self._pan_start = None
        self._update_zoom_cursor()
        return True


class PreviewCanvas(ZoomPanMixin, QWidget):
    def __init__(self, app, parent=None, interactive=True):
        super().__init__(parent)
        self._initialize_zoom_pan()
        self.app = app
        self.interactive = interactive
        self.setMouseTracking(True)
        self._pixmap = QPixmap()
        self._rendered_zoom_factor = 1.0
        self._message = "PAGE READY FOR CARDS"
        self._show_empty_hint = True
        self._drag_start_index = None
        self._drag_target_index = None
        self._drag_position = None

    def set_background(self, color):
        self._background = QColor(color)
        self.update()

    def set_page(self, image, layout, item_count, render_scale=1.0):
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
        self._pixmap.setDevicePixelRatio(widget_device_pixel_ratio(self))
        self._rendered_zoom_factor = render_scale
        self._message = ""
        self._show_empty_hint = item_count == 0
        self._zoom_has_content = True
        self._update_zoom_cursor()
        logical_size = logical_pixmap_size(self._pixmap)
        x = (self.width() - logical_size.width()) // 2
        y = (self.height() - logical_size.height()) // 2
        if self.interactive:
            self.app._preview_geometry = (
                x,
                y,
                logical_size.width(),
                logical_size.height(),
                layout,
                item_count,
            )
        self.update()

    def set_message(self, message):
        self._pixmap = QPixmap()
        self._message = message
        self._show_empty_hint = False
        self._zoom_has_content = False
        self._pan_start = None
        self._update_zoom_cursor()
        if self.interactive:
            self.app._preview_geometry = None
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), getattr(self, "_background", QColor("#12171e")))
        if self._pixmap.isNull():
            painter.setPen(QColor(self.app.colors.get("muted", "#9aa7b8")))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._message)
            return
        if abs(self._pixmap.devicePixelRatio() - widget_device_pixel_ratio(self)) > 0.01:
            self.app.schedule_redraw()
        image_rect = self._zoom_rect(self._logical_pixmap_size(), self.rect(), False)
        painter.drawPixmap(image_rect, self._pixmap, self._pixmap.rect())
        self._paint_drag_feedback(painter, image_rect)
        if self._show_empty_hint:
            painter.setPen(QColor(self.app.colors.get("muted", "#9aa7b8")))
            painter.drawText(
                self.rect().adjusted(10, -8, -10, -8),
                Qt.AlignmentFlag.AlignCenter,
                "Add card images to build your print layout.",
            )

    def _paint_drag_feedback(self, painter, image_rect):
        if (
            not self.interactive
            or self._drag_start_index is None
            or self._drag_position is None
            or self.app.settings["sort_by_name"]
        ):
            return
        geometry = self.app._preview_geometry
        if geometry is None:
            return
        layout = geometry[4]
        source_rect = self._slot_rect(self._drag_start_index, image_rect, layout)
        if source_rect.isEmpty():
            return
        painter.save()
        painter.fillRect(source_rect, QColor(0, 0, 0, 135))

        accent = QColor(self.app.colors.get("accent", "#8b83ff"))
        target_rect = None
        if self._drag_target_index is not None:
            target_rect = self._grid_slot_rect(
                self._drag_target_index, image_rect, layout
            )
            highlight = QColor(accent)
            highlight.setAlpha(72)
            painter.fillRect(target_rect, highlight)
            painter.setPen(QPen(accent, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(target_rect.adjusted(1, 1, -1, -1), 5, 5)

        slot_image_rect = self._slot_pixmap_rect(self._drag_start_index, layout)
        if not slot_image_rect.isEmpty():
            ghost_rect = QRectF(
                self._drag_position.x() - source_rect.width() / 2,
                self._drag_position.y() - source_rect.height() / 2,
                source_rect.width(),
                source_rect.height(),
            )
            painter.setOpacity(0.82)
            painter.drawPixmap(ghost_rect, self._pixmap, slot_image_rect)
            painter.setOpacity(1)
            painter.setPen(QPen(accent, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(ghost_rect.adjusted(1, 1, -1, -1), 5, 5)
        painter.restore()

    def _slot_rect(self, index, image_rect, layout):
        absolute_index = self.app.page_index * layout["capacity"] + index
        slot = card_slot(
            self.app.settings, absolute_index, index, layout["capacity"]
        )
        return self._grid_slot_rect(slot, image_rect, layout)

    def _grid_slot_rect(self, slot, image_rect, layout):
        row, column = divmod(slot, layout["columns"])
        scale_x = image_rect.width() / layout["page_width"]
        scale_y = image_rect.height() / layout["page_height"]
        bleed = layout["bleed"]
        width = self.app.settings["card_width"] + 2 * bleed
        height = self.app.settings["card_height"] + 2 * bleed
        return QRectF(
            image_rect.x() + layout["column_positions"][column] * scale_x,
            image_rect.y() + layout["row_positions"][row] * scale_y,
            width * scale_x,
            height * scale_y,
        )

    def _slot_pixmap_rect(self, index, layout):
        absolute_index = self.app.page_index * layout["capacity"] + index
        slot = card_slot(
            self.app.settings, absolute_index, index, layout["capacity"]
        )
        row, column = divmod(slot, layout["columns"])
        scale_x = self._pixmap.width() / layout["page_width"]
        scale_y = self._pixmap.height() / layout["page_height"]
        bleed = layout["bleed"]
        width = self.app.settings["card_width"] + 2 * bleed
        height = self.app.settings["card_height"] + 2 * bleed
        return QRectF(
            layout["column_positions"][column] * scale_x,
            layout["row_positions"][row] * scale_y,
            width * scale_x,
            height * scale_y,
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.app.schedule_redraw()

    def mousePressEvent(self, event):
        if not self.interactive:
            if (
                event.button() == Qt.MouseButton.LeftButton
                and not self._pixmap.isNull()
                and self._begin_pan(
                    event.position().toPoint(),
                    self._zoom_rect(
                        self._logical_pixmap_size(), self.rect(), False
                    ),
                )
            ):
                event.accept()
                return
            super().mousePressEvent(event)
            return
        point = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            self.app.drag_start(point.x(), point.y())
            self._drag_start_index = self.app._drag_start_index
            self._drag_target_index = self._drag_start_index
            self._drag_position = QPointF(point)
            self.update()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self.app.show_preview_context_menu(point.x(), point.y(), event.globalPosition().toPoint())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if not self.interactive:
            if (
                event.button() == Qt.MouseButton.LeftButton
                and self._end_pan()
            ):
                event.accept()
                return
            super().mouseReleaseEvent(event)
            return
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position().toPoint()
            self.app.drag_end(point.x(), point.y())
            self._drag_start_index = None
            self._drag_target_index = None
            self._drag_position = None
            self.update()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if self.interactive and self._drag_start_index is not None:
            self._drag_position = QPointF(event.position())
            self._drag_target_index = self.app._slot_index_at(
                round(self._drag_position.x()),
                round(self._drag_position.y()),
            )
            self.update()
            event.accept()
            return
        if (
            not self.interactive
            and self._move_pan(
                event.position(),
                self._logical_pixmap_size(),
                self.rect(),
                False,
            )
        ):
            event.accept()
            return
        super().mouseMoveEvent(event)

    def _logical_pixmap_size(self):
        if self._pixmap.isNull():
            return QSize()
        logical_size = logical_pixmap_size(self._pixmap)
        return QSize(
            max(1, round(logical_size.width() / self._rendered_zoom_factor)),
            max(1, round(logical_size.height() / self._rendered_zoom_factor)),
        )

    def _zoom_changed(self):
        self._update_zoom_cursor()
        if self.interactive:
            self.update()
        else:
            self.app.schedule_redraw()

    def wheelEvent(self, event):
        if not self.interactive and self._handle_zoom_wheel(event):
            return
        direction = -1 if event.angleDelta().y() > 0 else 1
        self.app.change_page(direction)
        event.accept()


class PreviewMixin:
    @staticmethod
    def _hashable_preview_value(value):
        if isinstance(value, dict):
            return tuple(
                (key, PreviewMixin._hashable_preview_value(nested))
                for key, nested in sorted(value.items())
            )
        if isinstance(value, (list, tuple)):
            return tuple(PreviewMixin._hashable_preview_value(item) for item in value)
        return value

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
        self,
        settings,
        layout,
        items,
        page_index,
        preview_size,
        tint_settings=None,
        render_scale=1.0,
    ):
        page_items = items[page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]]
        return (
            tuple(
                (key, self._hashable_preview_value(value))
                for key, value in sorted(settings.items())
            ),
            tuple(
                (key, self._hashable_preview_value(value))
                for key, value in sorted(layout.items())
            ),
            page_index,
            len(items),
            preview_size,
            render_scale,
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
        render_scale=1.0,
    ):
        page_key = self._preview_page_key(
            settings,
            layout,
            items,
            page_index,
            preview_size,
            tint_settings,
            render_scale,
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
            dict(layout, _page_index=page_index),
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
            workers = tuple(self._preview_worker_threads)
            while True:
                try:
                    _priority, _sequence, job = self._preview_job_queue.get_nowait()
                except queue.Empty:
                    break
                self._preview_pending.discard(job[0])
                self._preview_job_queue.task_done()
        for worker in workers:
            worker.join()
        with self._preview_job_lock:
            self._preview_worker_threads.clear()

    def change_page(self, amount):
        try:
            settings = self.read_settings()
            layout = layout_for(settings, len(self.expanded_cards()))
            self.page_index = max(0, min(layout["pages"] - 1, self.page_index + amount))
            self.redraw()
        except (ValueError, TypeError) as error:
            self.status.setText(str(error))

    def redraw(self, defer_render=False):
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
            render_scale = (
                canvas._zoom_factor if name == "exporter" else 1.0
            )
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
            device_pixel_ratio = widget_device_pixel_ratio(canvas)
            preview_size = (
                max(1, round((canvas_width - 48) * render_scale * device_pixel_ratio)),
                max(1, round((canvas_height - 40) * render_scale * device_pixel_ratio)),
            )
            scale = min(
                preview_size[0] / layout["page_width"],
                preview_size[1] / layout["page_height"],
            )
            preview_dpi = scale * MM_PER_INCH
            page_pixels = (
                layout["page_width"] * preview_dpi / MM_PER_INCH
            ) * (layout["page_height"] * preview_dpi / MM_PER_INCH)
            if page_pixels > MAX_PREVIEW_PIXELS:
                preview_dpi *= math.sqrt(MAX_PREVIEW_PIXELS / page_pixels)
            page_cache_key = self._preview_page_key(
                settings,
                layout,
                items,
                self.page_index,
                preview_size,
                tint_settings,
                render_scale,
            )
            self._preview_current_keys[name] = page_cache_key
            if name == "arranger":
                self._preview_current_key = page_cache_key
            preview = self._preview_page_cache.get(page_cache_key)
            if preview is None:
                render_inline = (
                    self.page_index == 0
                    and render_scale == 1.0
                    and not defer_render
                )
                if render_inline:
                    preview = render_page(
                        settings,
                        dict(layout, _page_index=self.page_index),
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
                        render_scale=render_scale,
                    )
                    canvas.set_message("PREPARING PREVIEW…")
                    continue
            else:
                self._preview_page_cache.move_to_end(page_cache_key)
            canvas.set_page(
                preview,
                layout,
                len(page_items),
                render_scale=render_scale,
            )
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
        slot = self._slot_index_at(x, y)
        if slot is None:
            return None
        geometry = getattr(self, "_preview_geometry", None)
        if geometry is None:
            return None
        layout = geometry[4]
        page_start = self.page_index * layout["capacity"]
        for item_index in range(geometry[5]):
            absolute_index = page_start + item_index
            if card_slot(
                self.settings, absolute_index, item_index, layout["capacity"]
            ) == slot:
                return item_index
        return None

    def _slot_index_at(self, x, y):
        geometry = getattr(self, "_preview_geometry", None)
        if not geometry:
            return None
        px, py, width, height, layout, _item_count = geometry
        if not (px <= x <= px + width and py <= y <= py + height):
            return None
        mm_x = (x - px) * layout["page_width"] / width
        mm_y = (y - py) * layout["page_height"] / height
        bleed = layout["bleed"]
        column = bisect_right(layout["column_positions"], mm_x) - 1
        row = bisect_right(layout["row_positions"], mm_y) - 1
        if column < 0 or column >= layout["columns"] or row < 0 or row >= layout["rows"]:
            return None
        slot_x = mm_x - layout["column_positions"][column]
        slot_y = mm_y - layout["row_positions"][row]
        if not (
            0 <= slot_x < float(self.settings["card_width"]) + 2 * bleed
            and 0 <= slot_y < float(self.settings["card_height"]) + 2 * bleed
        ):
            return None
        return row * layout["columns"] + column

    def drag_start(self, x, y):
        self._drag_start_index = self._item_index_at(x, y)

    def drag_end(self, x, y):
        if self._drag_start_index is None:
            return
        target_slot = self._slot_index_at(x, y)
        source = self._drag_start_index
        self._drag_start_index = None
        if target_slot is None:
            return
        expanded_cards = self.expanded_cards()
        capacity = layout_for(self.settings, len(expanded_cards))["capacity"]
        absolute_source = self.page_index * capacity + source
        source_slot = card_slot(
            self.settings, absolute_source, source, capacity
        )
        target = self._item_index_at(x, y)
        if target == source:
            card = expanded_cards[absolute_source][0]
            self.card_tree.selectRow(self.cards.index(card))
            return
        if self.settings["sort_by_name"]:
            return
        self.snapshot()
        positions = dict(self.settings.get("card_positions", {}))
        positions[str(absolute_source)] = target_slot
        if target is not None:
            absolute_target = self.page_index * capacity + target
            positions[str(absolute_target)] = source_slot
        self.settings["card_positions"] = positions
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
