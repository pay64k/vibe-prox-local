import copy
import os

from PIL import Image
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox, QTableWidgetItem

from .config import Card, IMAGE_TYPES, MAX_CARD_COPIES
from .dialogs import CropDialog


class CardLibraryMixin:
    def import_files(self):
        paths, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            "Import card images",
            "",
            "Image files (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All files (*)",
        )
        self.add_paths(paths)

    def import_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Import images from folder")
        if folder:
            self.add_paths(self.image_paths_in_folder(folder))

    @staticmethod
    def image_paths_in_folder(folder):
        return [
            os.path.join(folder, name)
            for name in sorted(os.listdir(folder))
            if name.lower().endswith(IMAGE_TYPES)
        ]

    def handle_drop(self, paths):
        expanded_paths = []
        for path in paths:
            if os.path.isdir(path):
                expanded_paths.extend(self.image_paths_in_folder(path))
            else:
                expanded_paths.append(path)
        self.add_paths(expanded_paths)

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
            self.status.setText("{} image(s) loaded".format(len(valid)))
        if failures:
            QMessageBox.warning(
                self,
                "Some images could not be imported",
                "\n".join(failures[:8]),
            )

    def _image_size_key(self, path):
        stat = os.stat(path)
        return os.path.normcase(os.path.abspath(path)), stat.st_mtime_ns, stat.st_size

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
        cards = (
            sorted(self.cards, key=lambda card: os.path.basename(card.path).casefold())
            if self.settings["sort_by_name"]
            else self.cards
        )
        return [(card, copy_number) for card in cards for copy_number in range(1, card.count + 1)]

    def refresh_cards(self):
        selection = self.selected_index()
        self.card_tree.setRowCount(0)
        total_copies = sum(card.count for card in self.cards)
        self.library_summary.setText(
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
            self.card_tree.insertRow(index)
            name_item = QTableWidgetItem(os.path.basename(card.path))
            name_item.setToolTip(card.path)
            self.card_tree.setItem(index, 0, name_item)
            self.card_tree.setItem(index, 1, QTableWidgetItem(str(card.count)))
            self.card_tree.setItem(index, 2, QTableWidgetItem(size))
        if self.cards:
            target = min(selection if selection is not None else 0, len(self.cards) - 1)
            self.card_tree.selectRow(target)
            self.card_tree.scrollToItem(self.card_tree.item(target, 0))
        else:
            self.count_var.blockSignals(True)
            self.count_var.setValue(1)
            self.count_var.blockSignals(False)
        self.update_card_actions()
        self.redraw()

    def selected_index(self):
        row = self.card_tree.currentRow()
        return row if 0 <= row < len(self.cards) else None

    def show_card_context_menu(self, point):
        row = self.card_tree.rowAt(point.y())
        if row < 0:
            return
        self.card_tree.selectRow(row)
        self.popup_card_menu(self.card_tree.viewport().mapToGlobal(point))

    def popup_card_menu(self, global_position):
        self.card_menu.exec(global_position)

    def prompt_card_amount(self):
        index = self.selected_index()
        if index is None:
            return
        amount, accepted = QInputDialog.getInt(
            self,
            "Set amount",
            "Number of copies for {} (5–60):".format(os.path.basename(self.cards[index].path)),
            max(5, self.cards[index].count),
            5,
            MAX_CARD_COPIES,
        )
        if accepted:
            self.set_card_count(index, amount)

    def set_selected_count(self, amount):
        index = self.selected_index()
        if index is not None:
            self.set_card_count(index, amount)

    def update_card_actions(self):
        index = self.selected_index()
        if index is not None:
            self.count_var.blockSignals(True)
            self.count_var.setValue(self.cards[index].count)
            self.count_var.blockSignals(False)

    def set_count(self, count):
        index = self.selected_index()
        if index is not None:
            self.set_card_count(index, count)

    def set_card_count(self, index, count):
        if not 0 <= index < len(self.cards) or not 1 <= count <= MAX_CARD_COPIES:
            return
        if count != self.cards[index].count:
            self.snapshot()
            self.cards[index].count = count
            self.refresh_cards()

    def crop_selected(self):
        index = self.selected_index()
        if index is None:
            return
        try:
            dialog = CropDialog(self, self.cards[index])
        except OSError as error:
            QMessageBox.critical(self, "Could not open image", str(error))
            return
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result != self.cards[index].crop:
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
            self.card_tree.selectRow(index + 1)

    def delete_selected(self):
        index = self.selected_index()
        if index is not None:
            self.snapshot()
            del self.cards[index]
            self.refresh_cards()

    def clear_all_cards(self):
        if not self.cards:
            return
        answer = QMessageBox.question(
            self,
            "Clear all cards",
            "Remove all cards from this project?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.snapshot()
        self.cards.clear()
        self.page_index = 0
        self.refresh_cards()
        self.status.setText("All cards cleared")
