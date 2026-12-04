import json
import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .preview import PreviewCanvas
from .splitters import RoundedSplitter
from .tinting import DEFAULT_PRESET, DEFAULT_PRESET_NAME


class TintWorkflowMixin:
    def _initialize_tint_workflow(self):
        app_data = Path(
            os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")
        )
        self._tint_presets_path = app_data / "ProxLocal" / "tint-presets.json"
        self._legacy_tint_presets_path = app_data / "PDF CMYK Tint" / "presets.json"
        self.tint_presets = {}
        self.tint_preset_warning = ""
        self._load_tint_presets()
        self.tint_values = dict(self.tint_presets[DEFAULT_PRESET_NAME])
        self.tint_enabled = False
        self.tint_print_values = True

    def _load_tint_presets(self):
        source_path = self._tint_presets_path
        if not source_path.is_file() and self._legacy_tint_presets_path.is_file():
            source_path = self._legacy_tint_presets_path
        if not source_path.is_file():
            self.tint_presets = {DEFAULT_PRESET_NAME: dict(DEFAULT_PRESET)}
            try:
                self._write_tint_presets(self.tint_presets)
            except OSError as error:
                self.tint_preset_warning = "Could not save tint presets: {}".format(error)
            return
        try:
            data = json.loads(source_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("The preset file must contain an object.")
            presets = {}
            for name, values in data.items():
                if (
                    not isinstance(name, str)
                    or not name.strip()
                    or not isinstance(values, dict)
                    or set(values) != set(DEFAULT_PRESET)
                    or any(
                        type(values[key]) is not int or not 0 <= values[key] <= 100
                        for key in DEFAULT_PRESET
                    )
                ):
                    raise ValueError("The preset file contains an invalid preset.")
                presets[name] = dict(values)
            if not presets:
                presets = {DEFAULT_PRESET_NAME: dict(DEFAULT_PRESET)}
            if DEFAULT_PRESET_NAME in presets:
                presets = {
                    DEFAULT_PRESET_NAME: presets.pop(DEFAULT_PRESET_NAME),
                    **presets,
                }
            self.tint_presets = presets
            self._write_tint_presets(presets)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
            self.tint_presets = {DEFAULT_PRESET_NAME: dict(DEFAULT_PRESET)}
            self.tint_preset_warning = "Could not load tint presets: {}".format(error)

    def _write_tint_presets(self, presets):
        self._tint_presets_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._tint_presets_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(presets, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self._tint_presets_path)

    def _build_exporter_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        workspace = RoundedSplitter(Qt.Orientation.Horizontal, page)
        workspace.setChildrenCollapsible(False)
        self.exporter_splitter = workspace
        preview_panel = QFrame(objectName="PreviewPanel")
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(15, 14, 15, 12)
        preview_layout.setSpacing(10)
        preview_header = QHBoxLayout()
        preview_header.addWidget(QLabel("Print preview", objectName="SectionTitle"))
        preview_header.addStretch(1)
        self.export_layout_summary = QLabel("")
        preview_header.addWidget(self.export_layout_summary)
        self.export_page_info = QLabel("", objectName="PageBadge")
        preview_header.addWidget(self.export_page_info)
        self.export_zoom_in_button = QPushButton("Zoom in")
        self.export_zoom_in_button.setAccessibleName("Zoom in exporter preview")
        preview_header.addWidget(self.export_zoom_in_button)
        self.export_zoom_out_button = QPushButton("Zoom out")
        self.export_zoom_out_button.setAccessibleName("Zoom out exporter preview")
        preview_header.addWidget(self.export_zoom_out_button)
        self.export_zoom_reset_button = QPushButton("Reset zoom")
        self.export_zoom_reset_button.setAccessibleName(
            "Reset exporter preview zoom"
        )
        preview_header.addWidget(self.export_zoom_reset_button)
        preview_layout.addLayout(preview_header)
        self.export_canvas = PreviewCanvas(self, preview_panel, interactive=False)
        self.export_zoom_in_button.clicked.connect(self.export_canvas.zoom_in)
        self.export_zoom_out_button.clicked.connect(self.export_canvas.zoom_out)
        self.export_zoom_reset_button.clicked.connect(self.export_canvas.reset_zoom)
        preview_layout.addWidget(self.export_canvas, 1)
        preview_layout.addWidget(
            QLabel("Scroll over the preview to move between sheets.", objectName="Status")
        )
        workspace.addWidget(preview_panel)

        controls_scroll = QScrollArea()
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setFrameShape(QFrame.Shape.NoFrame)
        controls = QFrame(objectName="Sidebar")
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(14, 14, 14, 14)
        controls_layout.setSpacing(12)
        controls_layout.addWidget(QLabel("EXPORT SETTINGS", objectName="Eyebrow"))

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Tint preset"))
        self.tint_preset_combo = QComboBox()
        self.tint_preset_combo.addItems(list(self.tint_presets))
        preset_row.addWidget(self.tint_preset_combo, 1)
        self.tint_save_preset_button = QPushButton("Save preset…")
        self.tint_save_preset_button.clicked.connect(self.save_tint_preset)
        preset_row.addWidget(self.tint_save_preset_button)
        self.tint_delete_preset_button = QPushButton("Delete preset")
        self.tint_delete_preset_button.clicked.connect(self.delete_tint_preset)
        preset_row.addWidget(self.tint_delete_preset_button)
        controls_layout.addLayout(preset_row)

        self.tint_enable_checkbox = QCheckBox("Apply CMYK tint to exported PDF")
        self.tint_enable_checkbox.setChecked(False)
        self.tint_enable_checkbox.toggled.connect(self._set_tint_enabled)
        controls_layout.addWidget(self.tint_enable_checkbox)

        sliders = QWidget()
        form = QFormLayout(sliders)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(9)
        self.tint_sliders = {}
        self.tint_value_labels = {}
        for name in ("Cyan", "Magenta", "Yellow", "Black", "Opacity"):
            row = QHBoxLayout()
            decrement = QPushButton("−")
            decrement.setFixedWidth(36)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(self.tint_values[name])
            value_label = QLabel("{}%".format(self.tint_values[name]))
            value_label.setMinimumWidth(44)
            increment = QPushButton("+")
            increment.setFixedWidth(36)
            row.addWidget(decrement)
            row.addWidget(slider, 1)
            row.addWidget(value_label)
            row.addWidget(increment)
            form.addRow("{} (%)".format(name), row)
            self.tint_sliders[name] = slider
            self.tint_value_labels[name] = value_label
            slider.valueChanged.connect(
                lambda value, field=name: self._tint_value_changed(field, value)
            )
            decrement.clicked.connect(
                lambda _checked=False, field=name: self.tint_sliders[field].setValue(
                    self.tint_sliders[field].value() - 1
                )
            )
            increment.clicked.connect(
                lambda _checked=False, field=name: self.tint_sliders[field].setValue(
                    self.tint_sliders[field].value() + 1
                )
            )
        controls_layout.addWidget(sliders)

        reset_row = QHBoxLayout()
        reset_preset = QPushButton("Reset to preset defaults")
        reset_preset.clicked.connect(self.reset_tint_to_preset)
        reset_row.addWidget(reset_preset)
        reset_zero = QPushButton("Reset all values to zero")
        reset_zero.clicked.connect(self.reset_tint_to_zero)
        reset_row.addWidget(reset_zero)
        reset_row.addStretch(1)
        controls_layout.addLayout(reset_row)

        self.tint_print_values_checkbox = QCheckBox("Print slider values at page bottom")
        self.tint_print_values_checkbox.setChecked(True)
        self.tint_print_values_checkbox.toggled.connect(self.schedule_redraw)
        controls_layout.addWidget(self.tint_print_values_checkbox)

        self.export_warning = QLabel(
            "The exporter uses upscaled images where available. Originals without an upscale "
            "are listed before export and can be sent to the Upscaler tab."
        )
        self.export_warning.setWordWrap(True)
        self.export_warning.setObjectName("Status")
        controls_layout.addWidget(self.export_warning)

        self.export_button = QPushButton("Export PDF")
        self.export_button.setObjectName("PrimaryButton")
        self.export_button.clicked.connect(self.export_pdf)
        controls_layout.addWidget(self.export_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.export_status = self._status_label(
            self.tint_preset_warning or "Ready to export.", "Exporter"
        )
        controls_layout.addWidget(self.export_status)
        controls_layout.addStretch(1)
        controls_scroll.setWidget(controls)
        workspace.addWidget(controls_scroll)
        workspace.setStretchFactor(0, 3)
        workspace.setStretchFactor(1, 2)
        workspace.setSizes([720, 420])
        layout.addWidget(workspace, 1)
        self.tint_preset_combo.currentTextChanged.connect(self.load_tint_preset)
        self.tint_delete_preset_button.setEnabled(len(self.tint_presets) > 1)
        return page

    def read_tint_settings(self):
        self.tint_values = {
            name: slider.value() for name, slider in self.tint_sliders.items()
        }
        return {
            "enabled": self.tint_enable_checkbox.isChecked(),
            "cyan": self.tint_values["Cyan"],
            "magenta": self.tint_values["Magenta"],
            "yellow": self.tint_values["Yellow"],
            "black": self.tint_values["Black"],
            "opacity": self.tint_values["Opacity"] / 100,
            "print_values": self.tint_print_values_checkbox.isChecked(),
        }

    def _set_tint_enabled(self, enabled):
        self.tint_enabled = enabled
        self.export_status.setText(
            "Tint is shown in the preview and applied during PDF export."
            if enabled
            else "Tint is off in both the preview and exported PDF."
        )
        self.schedule_redraw()

    def _tint_value_changed(self, name, value):
        self.tint_values[name] = value
        self.tint_value_labels[name].setText("{}%".format(value))
        self.schedule_redraw()

    def load_tint_preset(self, name):
        values = self.tint_presets.get(name)
        if not values:
            return
        for field, value in values.items():
            self.tint_sliders[field].setValue(value)
        self.tint_values = dict(values)
        self.schedule_redraw()

    def reset_tint_to_preset(self):
        self.load_tint_preset(self.tint_preset_combo.currentText())

    def reset_tint_to_zero(self):
        for slider in self.tint_sliders.values():
            slider.setValue(0)

    def save_tint_preset(self):
        name, accepted = QInputDialog.getText(
            self,
            "Save tint preset",
            "Preset name:",
            text=self.tint_preset_combo.currentText(),
        )
        if not accepted:
            return
        name = name.strip()
        if not name:
            QMessageBox.warning(self, "Invalid preset name", "Enter a preset name.")
            return
        if name in self.tint_presets and QMessageBox.question(
            self,
            "Replace tint preset",
            'Replace the preset "{}"?'.format(name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        presets = dict(self.tint_presets)
        presets[name] = {
            field: slider.value() for field, slider in self.tint_sliders.items()
        }
        try:
            self._write_tint_presets(presets)
        except OSError as error:
            QMessageBox.critical(
                self, "Could not save tint preset", str(error)
            )
            return
        self.tint_presets = presets
        self.tint_preset_combo.blockSignals(True)
        self.tint_preset_combo.clear()
        self.tint_preset_combo.addItems(list(presets))
        self.tint_preset_combo.setCurrentText(name)
        self.tint_preset_combo.blockSignals(False)
        self.tint_delete_preset_button.setEnabled(len(presets) > 1)
        self.export_status.setText("Tint preset saved.")

    def delete_tint_preset(self):
        name = self.tint_preset_combo.currentText()
        if name not in self.tint_presets:
            return
        if len(self.tint_presets) <= 1:
            QMessageBox.information(
                self, "Cannot delete preset", "At least one preset must remain."
            )
            return
        if QMessageBox.question(
            self,
            "Delete tint preset",
            'Delete the preset "{}"?'.format(name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        presets = {
            key: value for key, value in self.tint_presets.items() if key != name
        }
        try:
            self._write_tint_presets(presets)
        except OSError as error:
            QMessageBox.critical(
                self, "Could not delete tint preset", str(error)
            )
            return
        self.tint_presets = presets
        self.tint_preset_combo.blockSignals(True)
        self.tint_preset_combo.clear()
        self.tint_preset_combo.addItems(list(presets))
        self.tint_preset_combo.setCurrentIndex(0)
        self.tint_preset_combo.blockSignals(False)
        self.tint_delete_preset_button.setEnabled(len(presets) > 1)
        self.load_tint_preset(self.tint_preset_combo.currentText())

