from bisect import bisect_right
import copy
import os
import queue
import threading
import tkinter as tk
from collections import OrderedDict
from PIL import Image, ImageTk

from .config import Card, MM_PER_INCH, PREVIEW_DPI, layout_for
from .rendering import render_page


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

    def _preview_page_key(self, settings, layout, items, page_index, preview_size):
        page_items = items[
            page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]
        ]
        return (
            tuple(
                sorted(
                    (key, tuple(value) if isinstance(value, list) else value)
                    for key, value in settings.items()
                )
            ),
            tuple(
                sorted(
                    (key, tuple(value) if isinstance(value, list) else value)
                    for key, value in layout.items()
                )
            ),
            page_index,
            len(items),
            preview_size,
            tuple(
                (
                    self._preview_file_key(card.path),
                    card.count,
                    card.rotation,
                    tuple(card.crop) if card.crop else None,
                    copy_number,
                )
                for card, copy_number in page_items
            ),
        )

    def _queue_preview_page(
        self, settings, layout, items, page_index, preview_size, preview_dpi, priority
    ):
        page_key = self._preview_page_key(
            settings, layout, items, page_index, preview_size
        )
        if page_key in self._preview_page_cache or page_key in self._preview_pending:
            return page_key
        page_items = items[
            page_index * layout["capacity"] : (page_index + 1) * layout["capacity"]
        ]
        snapshot_items = [
            (
                Card(
                    card.path,
                    card.count,
                    card.rotation,
                    tuple(card.crop) if card.crop else None,
                ),
                copy_number,
            )
            for card, copy_number in page_items
        ]
        job = (
            page_key,
            dict(settings),
            dict(layout),
            snapshot_items,
            preview_dpi,
            preview_size,
        )
        with self._preview_job_lock:
            if self._preview_stop_event.is_set():
                return page_key
            self._preview_job_sequence += 1
            self._preview_job_queue.put(
                (priority, self._preview_job_sequence, job)
            )
            self._preview_pending.add(page_key)
            self._preview_worker_threads = [
                worker
                for worker in self._preview_worker_threads
                if worker.is_alive()
            ]
            while len(self._preview_worker_threads) < 2:
                worker = threading.Thread(
                    target=self._run_preview_jobs,
                    daemon=True,
                )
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
            page_key, settings, layout, page_items, preview_dpi, preview_size = job
            try:
                preview = render_page(
                    settings,
                    layout,
                    page_items,
                    dpi=preview_dpi,
                    is_preview=True,
                    image_cache=OrderedDict(),
                )
                preview.thumbnail(preview_size, Image.Resampling.LANCZOS)
            except Exception as error:
                self._preview_result_queue.put((page_key, None, error))
            else:
                self._preview_result_queue.put((page_key, preview, None))
            finally:
                self._preview_job_queue.task_done()

    def _schedule_preview_poll(self):
        if self._preview_poll_after_id is None:
            self._preview_poll_after_id = self.root.after(
                25, self._poll_preview_results
            )

    def _poll_preview_results(self):
        self._preview_poll_after_id = None
        while True:
            try:
                page_key, preview, error = self._preview_result_queue.get_nowait()
            except queue.Empty:
                break
            self._preview_pending.discard(page_key)
            if error is not None:
                self.status.set("Preview rendering failed: {}".format(error))
                if page_key == self._preview_current_key:
                    self.canvas.delete("all")
                    self.canvas.create_text(
                        self.canvas.winfo_width() // 2,
                        self.canvas.winfo_height() // 2,
                        text="PREVIEW COULD NOT BE RENDERED",
                        fill=self.palette["muted"],
                    )
            else:
                self._preview_page_cache[page_key] = preview
                self._preview_page_cache.move_to_end(page_key)
                while len(self._preview_page_cache) > 8:
                    self._preview_page_cache.popitem(last=False)
                if page_key == self._preview_current_key:
                    self.redraw()
        if self._preview_pending and not self._preview_stop_event.is_set():
            self._schedule_preview_poll()

    def _prefetch_next_pages(
        self, settings, layout, items, page_index, preview_size, preview_dpi
    ):
        for next_page in range(
            page_index + 1,
            min(layout["pages"], page_index + 8),
        ):
            self._queue_preview_page(
                settings,
                layout,
                items,
                next_page,
                preview_size,
                preview_dpi,
                priority=1,
            )

    def _stop_preview_worker(self, event):
        if event.widget is not self.root:
            return
        self._preview_stop_event.set()
        if self._preview_poll_after_id is not None:
            try:
                self.root.after_cancel(self._preview_poll_after_id)
            except tk.TclError:
                pass
            self._preview_poll_after_id = None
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
        except (ValueError, tk.TclError) as error:
            self.status.set(str(error))

    def preview_mousewheel(self, event):
        if getattr(event, "num", None) == 4:
            amount = -1
        elif getattr(event, "num", None) == 5:
            amount = 1
        elif getattr(event, "delta", 0) > 0:
            amount = -1
        elif getattr(event, "delta", 0) < 0:
            amount = 1
        else:
            return "break"
        self.change_page(amount)
        return "break"

    def redraw(self):
        if not hasattr(self, "canvas"):
            return
        if self._redraw_after_id is not None:
            self.root.after_cancel(self._redraw_after_id)
            self._redraw_after_id = None
        self.canvas.delete("all")
        self._preview_geometry = None
        try:
            settings = self.read_settings()
            self.settings = settings
            items = self.expanded_cards()
            layout = layout_for(settings, len(items))
        except (ValueError, tk.TclError) as error:
            self.status.set(str(error))
            return
        self.page_index = min(self.page_index, layout["pages"] - 1)
        page_items = items[self.page_index * layout["capacity"] : (self.page_index + 1) * layout["capacity"]]
        self.page_info.set("SHEET {:02} / {:02}".format(self.page_index + 1, layout["pages"]))
        self.layout_summary.set(
            "{} print{}  ·  {} per sheet  ·  {} × {}".format(
                len(items),
                "" if len(items) == 1 else "s",
                layout["capacity"],
                layout["columns"],
                layout["rows"],
            )
        )
        canvas_w = max(200, self.canvas.winfo_width())
        canvas_h = max(200, self.canvas.winfo_height())
        preview_size = (max(1, canvas_w - 40), max(1, canvas_h - 30))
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
        )
        self._preview_current_key = page_cache_key
        preview = self._preview_page_cache.get(page_cache_key)
        if preview is None:
            if self.page_index == 0:
                self._prefetch_next_pages(
                    settings,
                    layout,
                    items,
                    self.page_index,
                    preview_size,
                    preview_dpi,
                )
                preview = render_page(
                    settings,
                    layout,
                    page_items,
                    dpi=preview_dpi,
                    is_preview=True,
                    image_cache=self._preview_cache,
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
                )
                self.canvas.create_text(
                    canvas_w // 2,
                    canvas_h // 2,
                    text="PREPARING PREVIEW…",
                    fill=self.palette["muted"],
                )
                return
        else:
            self._preview_page_cache.move_to_end(page_cache_key)
        self.preview_image = ImageTk.PhotoImage(preview)
        x = (canvas_w - preview.width) // 2
        y = (canvas_h - preview.height) // 2
        self.canvas.create_image(x, y, anchor="nw", image=self.preview_image, tags=("page",))
        self._preview_geometry = (x, y, preview.width, preview.height, layout, len(page_items))
        if not items:
            self.canvas.create_text(
                canvas_w // 2,
                canvas_h // 2 - 12,
                text="SHEET READY FOR CARDS",
                fill=self.palette["muted"],
                font=("Segoe UI", 12, "bold"),
            )
            self.canvas.create_text(
                canvas_w // 2,
                canvas_h // 2 + 14,
                text="Add card images to build your print layout.",
                fill=self.palette["muted"],
                font=("Segoe UI", 9),
            )
        if items:
            self._prefetch_next_pages(
                settings,
                layout,
                items,
                self.page_index,
                preview_size,
                preview_dpi,
            )

    def _item_index_at(self, x, y):
        if not getattr(self, "_preview_geometry", None):
            return None
        px, py, width, height, layout, item_count = self._preview_geometry
        if not (px <= x <= px + width and py <= y <= py + height):
            return None
        local_x, local_y = x - px, y - py
        page_w, page_h = layout["page_width"], layout["page_height"]
        mm_x = local_x * page_w / width
        mm_y = local_y * page_h / height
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

    def drag_start(self, event):
        index = self._item_index_at(event.x, event.y)
        if index is not None:
            self._drag_start_index = index

    def drag_end(self, event):
        if self._drag_start_index is None:
            return
        target = self._item_index_at(event.x, event.y)
        source = self._drag_start_index
        self._drag_start_index = None
        if target is None or target == source or self.settings["sort_by_name"]:
            return
        self.snapshot()
        expanded = self.expanded_cards()
        absolute_source = self.page_index * layout_for(self.settings, len(expanded))["capacity"] + source
        absolute_target = self.page_index * layout_for(self.settings, len(expanded))["capacity"] + target
        source_card = expanded[absolute_source][0]
        target_card = expanded[absolute_target][0]
        if source_card is target_card:
            return
        source_index, target_index = self.cards.index(source_card), self.cards.index(target_card)
        self.cards[source_index], self.cards[target_index] = self.cards[target_index], self.cards[source_index]
        self.refresh_cards()
