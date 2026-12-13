import copy
import json
import math
import os
import re
import unicodedata
from dataclasses import asdict

from PySide6.QtWidgets import QFileDialog, QMessageBox

from .config import Card, DEFAULTS, MAX_CARD_COPIES, card_slot, layout_for


class ProjectMixin:
    @staticmethod
    def normalized_project_filename(project_name):
        ascii_name = unicodedata.normalize("NFKD", project_name).encode("ascii", "ignore").decode("ascii")
        slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
        if not slug:
            slug = "untitled"
        if slug.upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5",
                            "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4",
                            "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"}:
            slug = "project-" + slug
        return slug + ".proxlocal.json"

    def new_project(self):
        if not self.confirm_discard_or_save("create a new project"):
            return
        self._building = True
        self.settings = copy.deepcopy(DEFAULTS)
        for key, value in self.settings.items():
            if key in self.vars:
                self._set_widget_value(self.vars[key], value)
        self.vars["card_preset"].setCurrentText("Poker / Standard (63 x 88 mm)")
        self.project_name.clear()
        self.project_description.clear()
        self.library_decklist_editor.clear()
        self.project_decklist_url.clear()
        self._building = False
        self.cards = []
        self.project_path = None
        self._loading_project = False
        self.page_index = 0
        self.history.clear()
        self.redo_history.clear()
        self.refresh_cards()
        self.apply_theme()
        self._saved_project_data = copy.deepcopy(self.project_data())
        self._update_header_project_state()
        self.status.setText("New project")

    def open_project(self):
        if not self.confirm_discard_or_save("open another project"):
            return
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
            saved_settings = dict(data["settings"])
            for old_key, new_key in (
                ("trim_marks", "cut_lines"),
                ("trim_mark_width", "cut_line_width"),
            ):
                if new_key not in saved_settings and old_key in saved_settings:
                    saved_settings[new_key] = saved_settings[old_key]
            settings.update({key: value for key, value in saved_settings.items() if key in DEFAULTS})
            card_positions = settings["card_positions"]
            if not isinstance(card_positions, dict):
                raise ValueError("Card positions must be a JSON object.")
            validated_positions = {}
            for key, position in card_positions.items():
                if not isinstance(key, str):
                    raise ValueError("Card positions contain an invalid entry.")
                if isinstance(position, dict):
                    continue
                try:
                    item_index = int(key)
                except ValueError:
                    raise ValueError("Card positions contain an invalid card index.")
                if item_index < 0 or str(item_index) != key:
                    raise ValueError("Card positions contain an invalid card index.")
                if isinstance(position, bool) or not isinstance(position, int):
                    raise ValueError("Card positions must contain valid sheet slots.")
                validated_positions[key] = position
            settings["card_positions"] = validated_positions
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
                if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_CARD_COPIES:
                    raise ValueError("Card copy counts must be between 1 and {}.".format(MAX_CARD_COPIES))
                upscaled_path = item.get("upscaled_path")
                if upscaled_path is not None and (
                    not isinstance(upscaled_path, str) or not upscaled_path
                ):
                    raise ValueError("A card entry has an invalid upscaled image path.")
                cards.append(Card(item["path"], count, upscaled_path))
            expanded_count = sum(card.count for card in cards)
            layout = layout_for(settings, max(1, expanded_count))
            for page_start in range(0, expanded_count, layout["capacity"]):
                occupied_slots = set()
                page_end = min(page_start + layout["capacity"], expanded_count)
                for item_index in range(page_start, page_end):
                    slot = card_slot(
                        settings,
                        item_index,
                        item_index - page_start,
                        layout["capacity"],
                    )
                    if slot in occupied_slots:
                        raise ValueError("Multiple cards cannot occupy the same sheet slot.")
                    occupied_slots.add(slot)
            missing = [card.path for card in cards if not os.path.isfile(card.path)]
            self._building = True
            self.settings = settings
            for key, value in settings.items():
                if key in self.vars:
                    self._set_widget_value(self.vars[key], value)
            self.vars["card_preset"].setCurrentText("Custom")
            self.project_name.setText(
                data["project_name"] if isinstance(data.get("project_name"), str) else ""
            )
            self.project_description.setPlainText(
                data["project_description"] if isinstance(data.get("project_description"), str) else ""
            )
            self.library_decklist_editor.setPlainText(
                data["decklist"] if isinstance(data.get("decklist"), str) else ""
            )
            self.project_decklist_url.setText(
                data["decklist_url"] if isinstance(data.get("decklist_url"), str) else ""
            )
            self.cards = cards
            self.project_path = path
            self.history.clear()
            self.redo_history.clear()
            self.refresh_cards()
            self.apply_theme()
            self._building = False
            self._saved_project_data = copy.deepcopy(self.project_data())
            if self.library_decklist_editor.toPlainText().strip():
                self._loading_project = True
                try:
                    self.sync_decklist_to_arranger()
                finally:
                    self._loading_project = False
                if not self._library_import_active:
                    self._saved_project_data = copy.deepcopy(self.project_data())
            else:
                self._sync_decklist_from_arranger()
                self._saved_project_data = copy.deepcopy(self.project_data())
            self._update_header_project_state()
            if missing:
                QMessageBox.warning(
                    self,
                    "Missing files",
                    "These project files could not be found:\n\n" + "\n".join(missing[:10]),
                )
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
            self._building = False
            self._loading_project = False
            QMessageBox.critical(self, "Could not open project", str(error))

    def project_data(self):
        return {
            "format": "prox-local-project",
            "version": 1,
            "project_name": self.project_name.text(),
            "project_description": self.project_description.toPlainText(),
            "decklist": self.library_decklist_editor.toPlainText(),
            "decklist_url": self.project_decklist_url.text(),
            "settings": self.read_settings(),
            "cards": [
                {
                    key: value
                    for key, value in asdict(card).items()
                    if key != "upscaled_path" or value is not None
                }
                for card in self.cards
            ],
        }

    def save_project(self):
        if not self.project_path:
            return self.save_project_as()
        return self._save_to(self.project_path)

    def save_project_as(self):
        default_name = self.normalized_project_filename(self.project_name.text())
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Save project",
            default_name,
            "Prox Local project (*.proxlocal.json)",
        )
        if path:
            if not path.lower().endswith(".proxlocal.json"):
                path += ".proxlocal.json"
            return self._save_to(path)
        return False

    def project_is_dirty(self):
        try:
            return getattr(self, "_saved_project_data", None) != self.project_data()
        except (ValueError, TypeError, KeyError):
            return True

    def confirm_discard_or_save(self, action):
        if not self.project_is_dirty():
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved project",
            "Save changes before {}?".format(action),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self.save_project()
        return True

    def _save_to(self, path):
        try:
            data = self.project_data()
            with open(path, "w", encoding="utf-8") as file:
                json.dump(data, file, indent=2)
            self.project_path = path
            self._saved_project_data = copy.deepcopy(data)
            self._update_header_project_state()
            self.status.setText("Project saved")
            return True
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Could not save project", str(error))
            return False
