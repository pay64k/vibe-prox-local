import copy
import os
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QInputDialog,
    QMessageBox,
    QTableWidgetItem,
)

from .config import Card, IMAGE_TYPES, MAX_CARD_COPIES, card_slot, layout_for
from .rendering import card_image_path
from .upscaler.image_engine import (
    UPSCALE_ENGINE_METADATA_KEY,
    output_variant_for_engine,
    scale_factor_for_engine,
)


class CardLibraryMixin:
    def default_upscaled_path_for(self, source_path):
        try:
            output = self.card_library.output_path_for(
                Path(source_path),
                scale_factor_for_engine(self.default_upscale_engine),
                output_variant_for_engine(self.default_upscale_engine),
            )
        except ValueError:
            return None
        return str(output) if output.is_file() else None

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

    def ordered_cards(self):
        return (
            sorted(self.cards, key=lambda card: os.path.basename(card.path).casefold())
            if self.settings["sort_by_name"]
            else self.cards
        )

    def expanded_cards(self):
        return [
            (card, copy_number)
            for card in self.ordered_cards()
            for copy_number in range(1, card.count + 1)
        ]

    def _normalize_card_positions(self):
        if not self.settings.get("card_positions"):
            return
        expanded = self.expanded_cards()
        capacity = layout_for(self.settings, len(expanded))["capacity"]
        occupied = {}
        positions = {}
        for index in range(len(expanded)):
            page, default_slot = divmod(index, capacity)
            page_slots = occupied.setdefault(page, set())
            slot = card_slot(self.settings, index, default_slot, capacity)
            if slot in page_slots:
                slot = next(
                    candidate
                    for candidate in range(capacity)
                    if candidate not in page_slots
                )
            page_slots.add(slot)
            if slot != default_slot:
                positions[str(index)] = slot
        self.settings["card_positions"] = positions

    def refresh_cards(self, defer_preview=False):
        self._normalize_card_positions()
        selection = self.selected_index()
        self.card_tree.setRowCount(0)
        for index, card in enumerate(self.cards):
            try:
                size = "{}×{}".format(*self._image_size(card_image_path(card)))
            except OSError:
                size = "Missing"
            self.card_tree.insertRow(index)
            name_item = QTableWidgetItem(os.path.basename(card.path))
            name_item.setToolTip(card.path)
            self.card_tree.setItem(index, 0, name_item)
            self.card_tree.setItem(index, 1, QTableWidgetItem(str(card.count)))
            self.card_tree.setItem(index, 2, QTableWidgetItem(size))
            upscale_selector = QComboBox()
            options = self._upscaled_options_for_card(card)
            selected_index = 0
            for label, output_path in options:
                upscale_selector.addItem(label, output_path)
                if self._same_upscaled_path(output_path, card.upscaled_path):
                    selected_index = upscale_selector.count() - 1
                if output_path:
                    upscale_selector.setItemData(
                        upscale_selector.count() - 1,
                        output_path,
                        Qt.ItemDataRole.ToolTipRole,
                    )
            upscale_selector.setCurrentIndex(selected_index)
            upscale_selector.currentIndexChanged.connect(
                lambda _value, card_index=index, selector=upscale_selector: (
                    self.set_card_upscaled_path(card_index, selector.currentData())
                )
            )
            self.card_tree.setCellWidget(index, 3, upscale_selector)
        if self.cards:
            target = min(selection if selection is not None else 0, len(self.cards) - 1)
            self.card_tree.selectRow(target)
            self.card_tree.scrollToItem(self.card_tree.item(target, 0))
        self.redraw(defer_render=defer_preview)
        self._sync_decklist_from_arranger()
        self._update_header_project_state()

    def _upscaled_options_for_card(self, card):
        options = [("Original", None)]
        known_paths = set()
        try:
            outputs = self.card_library.upscaled_paths_for(Path(card.path))
        except ValueError:
            outputs = ()
        for output in outputs:
            output_path = str(output)
            known_paths.add(os.path.normcase(os.path.abspath(output_path)))
            try:
                with Image.open(output) as image:
                    label = image.info.get(UPSCALE_ENGINE_METADATA_KEY, output.name)
            except OSError:
                label = "Unreadable: {}".format(output.name)
            options.append((label, output_path))

        selected_path = card.upscaled_path
        if (
            selected_path
            and os.path.normcase(os.path.abspath(selected_path)) not in known_paths
        ):
            if os.path.isfile(selected_path):
                try:
                    with Image.open(selected_path) as image:
                        label = image.info.get(
                            UPSCALE_ENGINE_METADATA_KEY,
                            os.path.basename(selected_path),
                        )
                except OSError:
                    label = "Unreadable: {}".format(os.path.basename(selected_path))
            else:
                label = "Unavailable: {}".format(os.path.basename(selected_path))
            options.append((label, selected_path))
        return options

    @staticmethod
    def _same_upscaled_path(left, right):
        if left is None or right is None:
            return left is right
        return os.path.normcase(os.path.abspath(left)) == os.path.normcase(
            os.path.abspath(right)
        )

    def set_card_upscaled_path(self, index, upscaled_path):
        if not 0 <= index < len(self.cards):
            return
        self.card_tree.selectRow(index)
        card = self.cards[index]
        if self._same_upscaled_path(card.upscaled_path, upscaled_path):
            return
        self.snapshot()
        card.upscaled_path = upscaled_path
        self.refresh_cards()

    def selected_index(self):
        row = self.card_tree.currentRow()
        return row if 0 <= row < len(self.cards) else None

    def set_selected_count(self, amount):
        index = self.selected_index()
        if index is not None:
            self.set_card_count(index, amount)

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

    def set_card_count(self, index, count):
        if not 0 <= index < len(self.cards) or not 1 <= count <= MAX_CARD_COPIES:
            return
        if count != self.cards[index].count:
            self.snapshot()
            self.cards[index].count = count
            self.refresh_cards()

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

    def reset_card_positions(self):
        if not self.settings.get("card_positions"):
            return
        self.snapshot()
        self.settings["card_positions"] = {}
        self.refresh_cards()
        self.status.setText("Card positions reset")
