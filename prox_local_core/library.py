import copy
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

from PIL import Image
from tkinterdnd2 import DND_FILES

from .config import Card, IMAGE_TYPES, MAX_CARD_COPIES
from .dialogs import CropDialog


class CardLibraryMixin:
    def import_files(self):
        paths = filedialog.askopenfilenames(
            title="Import card images",
            filetypes=(("Image files", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"), ("All files", "*.*")),
        )
        self.add_paths(paths)

    def import_folder(self):
        folder = filedialog.askdirectory(title="Import images from folder")
        if folder:
            self.add_paths(self.image_paths_in_folder(folder))

    @staticmethod
    def image_paths_in_folder(folder):
        return [
            os.path.join(folder, name)
            for name in sorted(os.listdir(folder))
            if name.lower().endswith(IMAGE_TYPES)
        ]

    def register_drop_targets(self):
        if not hasattr(self.root, "drop_target_register"):
            return

        def register_tree(widget):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self.handle_drop)
            for child in widget.winfo_children():
                register_tree(child)

        register_tree(self.root)

    def handle_drop(self, event):
        try:
            dropped_paths = self.root.tk.splitlist(event.data)
        except tk.TclError as error:
            self.status.set("Could not read dropped files")
            messagebox.showerror("Could not read dropped files", str(error))
            return "copy"

        paths = []
        for path in dropped_paths:
            if os.path.isdir(path):
                paths.extend(self.image_paths_in_folder(path))
            else:
                paths.append(path)
        self.add_paths(paths)
        return "copy"

    def add_paths(self, paths):
        valid = []
        failures = []
        seen = {os.path.normcase(os.path.abspath(card.path)) for card in self.cards}
        for path in paths:
            path = os.path.abspath(path)
            cache_path = os.path.normcase(path)
            if cache_path in seen:
                continue
            seen.add(cache_path)
            try:
                with Image.open(path) as image:
                    size = image.size
                    image.verify()
                self._cache_image_size(path, size)
                valid.append(path)
            except Exception as error:
                failures.append("{}: {}".format(os.path.basename(path), error))
        if valid:
            self.snapshot()
            self.cards.extend(Card(path) for path in valid)
            self.refresh_cards()
            self.status.set("{} image(s) loaded".format(len(valid)))
        if failures:
            messagebox.showwarning("Some images could not be imported", "\n".join(failures[:8]))

    def _image_size_key(self, path):
        stat = os.stat(path)
        return (
            os.path.normcase(os.path.abspath(path)),
            stat.st_mtime_ns,
            stat.st_size,
        )

    def _cache_image_size(self, path, size):
        key = self._image_size_key(path)
        self._image_size_cache[key] = size
        self._image_size_cache.move_to_end(key)
        while len(self._image_size_cache) > 256:
            self._image_size_cache.popitem(last=False)

    def _image_size(self, path):
        key = self._image_size_key(path)
        if key in self._image_size_cache:
            self._image_size_cache.move_to_end(key)
            return self._image_size_cache[key]
        with Image.open(path) as image:
            size = image.size
        self._cache_image_size(path, size)
        return size

    def expanded_cards(self):
        cards = sorted(self.cards, key=lambda card: os.path.basename(card.path).casefold()) if self.settings["sort_by_name"] else self.cards
        return [(card, copy_number) for card in cards for copy_number in range(1, card.count + 1)]

    def refresh_cards(self):
        selection = self.selected_index()
        self.card_tree.delete(*self.card_tree.get_children())
        total_copies = sum(card.count for card in self.cards)
        self.library_summary.set(
            "{} design{} · {} cop{}".format(
                len(self.cards),
                "" if len(self.cards) == 1 else "s",
                total_copies,
                "y" if total_copies == 1 else "ies",
            )
        )
        for index, card in enumerate(self.cards):
            try:
                size = "{}×{}".format(*self._image_size(card.path))
            except OSError:
                size = "Missing"
            self.card_tree.insert("", "end", iid=str(index), text=os.path.basename(card.path), values=(card.count, size))
        if self.cards:
            target = str(min(selection if selection is not None else 0, len(self.cards) - 1))
            self.card_tree.selection_set(target)
            self.card_tree.see(target)
        else:
            self.count_var.set("1")
        self.update_card_actions()
        self.redraw()

    def selected_index(self):
        selected = self.card_tree.selection()
        if not selected:
            return None
        try:
            return int(selected[0])
        except ValueError:
            return None

    def show_card_context_menu(self, event):
        row = self.card_tree.identify_row(event.y)
        if not row:
            return
        self.card_tree.selection_set(row)
        self.card_tree.focus(row)
        self.popup_card_menu(event)

    def show_preview_context_menu(self, event):
        page_item_index = self._item_index_at(event.x, event.y)
        if page_item_index is None:
            return
        layout = self._preview_geometry[4]
        absolute_index = self.page_index * layout["capacity"] + page_item_index
        expanded = self.expanded_cards()
        if absolute_index >= len(expanded):
            return
        card = expanded[absolute_index][0]
        card_index = next(
            (index for index, item in enumerate(self.cards) if item is card),
            None,
        )
        if card_index is None:
            return
        row = str(card_index)
        self.card_tree.selection_set(row)
        self.card_tree.focus(row)
        self.card_tree.see(row)
        self.popup_card_menu(event)

    def popup_card_menu(self, event):
        try:
            self.card_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.card_menu.grab_release()

    def prompt_card_amount(self):
        index = self.selected_index()
        if index is None or index >= len(self.cards):
            return
        amount = simpledialog.askinteger(
            "Set amount",
            "Number of copies for {} (5–60):".format(os.path.basename(self.cards[index].path)),
            initialvalue=max(5, self.cards[index].count),
            minvalue=5,
            maxvalue=MAX_CARD_COPIES,
            parent=self.root,
        )
        if amount is not None:
            self.set_card_count(index, amount)

    def set_selected_count(self, amount):
        index = self.selected_index()
        if index is not None:
            self.set_card_count(index, amount)

    def update_card_actions(self):
        index = self.selected_index()
        if index is not None and 0 <= index < len(self.cards):
            self.count_var.set(str(self.cards[index].count))

    def set_count(self):
        index = self.selected_index()
        if index is None or index >= len(self.cards):
            return
        try:
            count = int(self.count_var.get())
            if not 1 <= count <= MAX_CARD_COPIES:
                raise ValueError()
        except ValueError:
            self.count_var.set(str(self.cards[index].count))
            return
        self.set_card_count(index, count)

    def set_card_count(self, index, count):
        if not 0 <= index < len(self.cards) or not 1 <= count <= MAX_CARD_COPIES:
            return
        if count != self.cards[index].count:
            self.snapshot()
            self.cards[index].count = count
            self.count_var.set(str(count))
            self.refresh_cards()

    def crop_selected(self):
        index = self.selected_index()
        if index is None:
            return
        try:
            dialog = CropDialog(self.root, self.cards[index])
        except OSError as error:
            messagebox.showerror("Could not open image", str(error))
            return
        self.root.wait_window(dialog)
        if dialog.result != self.cards[index].crop:
            self.snapshot()
            self.cards[index].crop = dialog.result
            self.redraw()

    def rotate_selected(self):
        index = self.selected_index()
        if index is not None:
            self.snapshot()
            self.cards[index].rotation = (self.cards[index].rotation + 90) % 360
            self.redraw()

    def duplicate_selected(self):
        index = self.selected_index()
        if index is not None:
            self.snapshot()
            self.cards.insert(index + 1, copy.deepcopy(self.cards[index]))
            self.refresh_cards()
            self.card_tree.selection_set(str(index + 1))

    def delete_selected(self):
        index = self.selected_index()
        if index is not None:
            self.snapshot()
            del self.cards[index]
            self.refresh_cards()

    def clear_all_cards(self):
        if not self.cards:
            return
        if not messagebox.askyesno(
            "Clear all cards",
            "Remove all cards from the project?",
            parent=self.root,
        ):
            return
        self.snapshot()
        self.cards.clear()
        self.page_index = 0
        self.refresh_cards()
        self.status.set("All cards cleared")
