import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image

from .config import MM_PER_INCH, layout_for
from .rendering import render_page


class ExportMixin:
    def _export_progress_dialog(self, total_pages):
        window = tk.Toplevel(self.root)
        window.title("Exporting PDF")
        window.transient(self.root)
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", lambda: None)
        frame = ttk.Frame(window, padding=(18, 14))
        frame.pack(fill="both", expand=True)
        message = tk.StringVar(value="Rendering PDF pages")
        ttk.Label(frame, textvariable=message).pack(anchor="w", pady=(0, 10))
        progress = ttk.Progressbar(
            frame,
            mode="determinate",
            maximum=total_pages,
            length=360,
        )
        progress.pack(fill="x")
        window.update_idletasks()
        window.grab_set()
        return window, message, progress

    def image_warnings(self):
        warnings = []
        required_w = float(self.settings["card_width"]) / MM_PER_INCH * self.settings["dpi"]
        required_h = float(self.settings["card_height"]) / MM_PER_INCH * self.settings["dpi"]
        for card in self.cards:
            try:
                with Image.open(card.path) as image:
                    width, height = image.size
                if card.crop:
                    width *= card.crop[2] - card.crop[0]
                    height *= card.crop[3] - card.crop[1]
                if card.rotation in (90, 270):
                    width, height = height, width
                if width < required_w or height < required_h:
                    warnings.append("{} ({}×{}, needs about {}×{})".format(
                        os.path.basename(card.path), round(width), round(height), round(required_w), round(required_h)
                    ))
            except OSError:
                warnings.append("{} (file unavailable)".format(os.path.basename(card.path)))
        return warnings

    def export_pdf(self):
        if not self.cards:
            messagebox.showinfo("No cards", "Import at least one card image before exporting.")
            return
        try:
            settings = self.read_settings()
        except (ValueError, tk.TclError) as error:
            messagebox.showerror("Invalid layout", str(error))
            return
        warnings = self.image_warnings()
        if warnings and not messagebox.askyesno(
            "Low-resolution images",
            "Some images may print soft at {} DPI:\n\n{}\n\nExport anyway?".format(settings["dpi"], "\n".join(warnings[:8])),
        ):
            return
        path = filedialog.asksaveasfilename(
            title="Export print-ready PDF",
            defaultextension=".pdf",
            filetypes=(("PDF document", "*.pdf"),),
        )
        if not path:
            return
        try:
            items = self.expanded_cards()
            layout = layout_for(settings, len(items))
            total_pages = layout["pages"] * (2 if self.back_path else 1)
            progress_window, progress_message, progress_bar = self._export_progress_dialog(
                total_pages
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("PDF export failed", str(error))
            return

        self.status.set("Exporting PDF")
        export_events = queue.Queue()
        back_path = self.back_path

        def export():
            completed_pages = 0

            def render_and_report(page_items, page_back_path=None):
                nonlocal completed_pages
                page = render_page(
                    settings,
                    layout,
                    page_items,
                    dpi=settings["dpi"],
                    back_path=page_back_path,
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
                    if back_path:
                        yield render_and_report(page_items, back_path)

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

        def close_progress_dialog():
            progress_window.grab_release()
            progress_window.destroy()

        def poll_export():
            try:
                event, value = export_events.get_nowait()
            except queue.Empty:
                self.root.after(50, poll_export)
                return

            if event == "progress":
                progress_message.set(
                    "Rendering PDF page {} of {}".format(value, total_pages)
                )
                progress_bar.configure(value=value)
                self.root.after(50, poll_export)
            elif event == "done":
                self.status.set("PDF exported: {}".format(value))
                close_progress_dialog()
            else:
                self.status.set("PDF export failed")
                close_progress_dialog()
                messagebox.showerror("PDF export failed", value)

        worker = threading.Thread(target=export, daemon=True)
        worker.start()
        self.root.after(50, poll_export)
