import copy
import json
import math
import os
from dataclasses import asdict

from PySide6.QtWidgets import QFileDialog, QMessageBox

from .config import Card, DEFAULTS, MAX_CARD_COPIES, layout_for


class ProjectMixin:
    def set_back(self):
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Select card-back image",
            "",
            "Image files (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All files (*)",
        )
        if path:
            self.back_path = os.path.abspath(path)
            self.back_label.setText(os.path.basename(path))
            self.redraw()

    def open_project(self):
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Open project",
            "",
            "Prox Local project (*.proxlocal.json);;JSON (*.json)",
        )
        if path:
            self._open_project_from(path)

    def _open_project_from(self, path):
        try:
            with open(path, "r", encoding="utf-8") as file:
                data = json.load(file)
            if not isinstance(data, dict):
                raise ValueError("The project file must contain a JSON object.")
            if data.get("format") != "prox-local-project" or data.get("version") != 1:
                raise ValueError("This file is not a supported Prox Local project.")
            if not isinstance(data.get("settings"), dict) or not isinstance(data.get("cards"), list):
                raise ValueError("The project is missing its settings or card list.")
            settings = copy.deepcopy(DEFAULTS)
            settings.update({key: value for key, value in data["settings"].items() if key in DEFAULTS})
            for key, axis in (("column_offsets", "Column"), ("row_offsets", "Row")):
                offsets = settings[key]
                if not isinstance(offsets, list):
                    raise ValueError("{} offsets must be a list.".format(axis))
                converted_offsets = []
                for value in offsets:
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        raise ValueError("{} offsets must contain finite numbers.".format(axis))
                    try:
                        offset = float(value)
                    except (OverflowError, ValueError):
                        raise ValueError("{} offsets must contain finite numbers.".format(axis))
                    if not math.isfinite(offset):
                        raise ValueError("{} offsets must contain finite numbers.".format(axis))
                    converted_offsets.append(offset)
                settings[key] = converted_offsets
            cards = []
            for item in data["cards"]:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                    raise ValueError("A card entry has no valid image path.")
                count = item.get("count", 1)
                rotation = item.get("rotation", 0)
                crop = item.get("crop")
                if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_CARD_COPIES:
                    raise ValueError("Card copy counts must be between 1 and {}.".format(MAX_CARD_COPIES))
                if isinstance(rotation, bool) or not isinstance(rotation, int) or rotation not in (0, 90, 180, 270):
                    raise ValueError("Card rotations must be 0, 90, 180, or 270 degrees.")
                if crop is not None:
                    if not isinstance(crop, (list, tuple)) or len(crop) != 4:
                        raise ValueError("A card crop region is invalid.")
                    crop = tuple(float(value) for value in crop)
                    if not all(math.isfinite(value) for value in crop) or not (
                        0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1
                    ):
                        raise ValueError("A card crop region is outside the image.")
                cards.append(Card(item["path"], count, rotation, crop))
            layout_for(settings, max(1, len(cards)))
            missing = [card.path for card in cards if not os.path.isfile(card.path)]
            back_path = data.get("back_path")
            if back_path is not None and not isinstance(back_path, str):
                raise ValueError("The card-back image path is invalid.")
            if back_path and not os.path.isfile(back_path):
                missing.append(back_path)
            self._building = True
            self.settings = settings
            for key, value in settings.items():
                if key in self.vars:
                    self._set_widget_value(self.vars[key], value)
            self.vars["card_preset"].setCurrentText("Custom")
            self._building = False
            self.cards = cards
            self.back_path = back_path if back_path and os.path.isfile(back_path) else None
            self.project_path = path
            self.back_label.setText(os.path.basename(self.back_path) if self.back_path else "None")
            self.history.clear()
            self.redo_history.clear()
            self.refresh_cards()
            self.apply_theme()
            if missing:
                QMessageBox.warning(
                    self,
                    "Missing files",
                    "These project files could not be found:\n\n" + "\n".join(missing[:10]),
                )
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
            self._building = False
            QMessageBox.critical(self, "Could not open project", str(error))

    def project_data(self):
        return {
            "format": "prox-local-project",
            "version": 1,
            "settings": self.read_settings(),
            "cards": [asdict(card) for card in self.cards],
            "back_path": self.back_path,
        }

    def save_project(self):
        if not self.project_path:
            return self.save_project_as()
        self._save_to(self.project_path)

    def save_project_as(self):
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Save project",
            "",
            "Prox Local project (*.proxlocal.json)",
        )
        if path:
            if not path.lower().endswith(".proxlocal.json"):
                path += ".proxlocal.json"
            self._save_to(path)

    def _save_to(self, path):
        try:
            data = self.project_data()
            with open(path, "w", encoding="utf-8") as file:
                json.dump(data, file, indent=2)
            self.project_path = path
            self.status.setText("Project saved")
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Could not save project", str(error))
