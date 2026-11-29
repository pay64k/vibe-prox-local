import math

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .config import APP_VERSION, CARD_PRESETS, DEFAULTS, MAX_CARD_COPIES, PAPER_SIZES, layout_for
from .preview import PreviewCanvas


class UIMixin:
    def _build_ui(self):
        self.vars = {}
        self.setObjectName("MainWindow")
        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(14, 12, 14, 14)
        root_layout.setSpacing(12)
        self.setCentralWidget(central)

        header = QFrame(objectName="Header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 10, 16, 10)
        header_layout.setSpacing(9)
        badge = QLabel("PX", objectName="BrandMark")
        header_layout.addWidget(badge)
        brand_stack = QVBoxLayout()
        brand_stack.setSpacing(1)
        brand = QLabel("PROX LOCAL v{}".format(APP_VERSION), objectName="Brand")
        eyebrow = QLabel("CARD PRINT STUDIO", objectName="Eyebrow")
        brand_stack.addWidget(brand)
        brand_stack.addWidget(eyebrow)
        header_layout.addLayout(brand_stack)
        header_layout.addStretch(1)
        self.status = QLabel("READY", objectName="Status")
        header_layout.addWidget(self.status)
        for text, command, object_name in (
            ("Add cards", self.import_files, ""),
            ("Add folder", self.import_folder, ""),
            ("Open project", self.open_project, ""),
            ("Save project", self.save_project, ""),
            ("Export PDF", self.export_pdf, "PrimaryButton"),
        ):
            button = QPushButton(text)
            button.setObjectName(object_name)
            button.clicked.connect(command)
            header_layout.addWidget(button)
        root_layout.addWidget(header)

        workspace = QFrame()
        workspace_layout = QHBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(12)
        root_layout.addWidget(workspace, 1)

        sidebar = QFrame(objectName="Sidebar")
        sidebar.setMinimumWidth(330)
        sidebar.setMaximumWidth(440)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(14, 14, 14, 14)
        heading = QHBoxLayout()
        heading.addWidget(QLabel("Card library", objectName="SectionTitle"))
        heading.addStretch(1)
        self.library_summary = QLabel("0 designs")
        self.library_summary.setObjectName("Eyebrow")
        heading.addWidget(self.library_summary)
        sidebar_layout.addLayout(heading)

        self.notebook = QTabWidget()
        cards_tab = QWidget()
        cards_layout = QVBoxLayout(cards_tab)
        cards_layout.setContentsMargins(10, 12, 10, 10)
        cards_layout.setSpacing(9)
        cards_layout.addWidget(QLabel("IMAGE FILES", objectName="Eyebrow"))
        help_label = QLabel("Drop images or folders here. Right-click a card to set quantity.")
        help_label.setWordWrap(True)
        cards_layout.addWidget(help_label)

        from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget

        self.card_tree = QTableWidget(0, 3)
        self.card_tree.setHorizontalHeaderLabels(("Image", "Qty", "Pixels"))
        self.card_tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.card_tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.card_tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.card_tree.setAlternatingRowColors(True)
        self.card_tree.verticalHeader().hide()
        self.card_tree.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.card_tree.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.card_tree.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.card_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.card_tree.customContextMenuRequested.connect(self.show_card_context_menu)
        self.card_tree.itemSelectionChanged.connect(self.update_card_actions)
        cards_layout.addWidget(self.card_tree, 1)
        self.card_menu = QMenu(self)
        for amount in range(1, 5):
            action = self.card_menu.addAction(str(amount))
            action.triggered.connect(lambda _checked=False, value=amount: self.set_selected_count(value))
        self.card_menu.addSeparator()
        other_amount = self.card_menu.addAction("Other…")
        other_amount.triggered.connect(self.prompt_card_amount)

        actions = QGridLayout()
        actions.setSpacing(6)
        for index, (text, callback) in enumerate(
            (
                ("Crop", self.crop_selected),
                ("Rotate", self.rotate_selected),
                ("Duplicate", self.duplicate_selected),
                ("Remove", self.delete_selected),
            )
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            actions.addWidget(button, index // 2, index % 2)
        clear_button = QPushButton("Clear all cards")
        clear_button.clicked.connect(self.clear_all_cards)
        actions.addWidget(clear_button, 2, 0, 1, 2)
        cards_layout.addLayout(actions)
        count_row = QHBoxLayout()
        count_row.addWidget(QLabel("Copies in print run"))
        self.count_var = QSpinBox()
        self.count_var.setRange(1, MAX_CARD_COPIES)
        self.count_var.valueChanged.connect(self.set_count)
        count_row.addWidget(self.count_var)
        cards_layout.addLayout(count_row)
        self.notebook.addTab(cards_tab, "Cards")

        layout_tab = self._settings_tab()
        self.notebook.addTab(layout_tab, "Sheet")
        finish_tab = self._finish_tab()
        self.notebook.addTab(finish_tab, "Finish")
        sidebar_layout.addWidget(self.notebook, 1)
        workspace_layout.addWidget(sidebar)

        preview_panel = QFrame(objectName="PreviewPanel")
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(15, 14, 15, 12)
        preview_layout.setSpacing(10)
        preview_header = QHBoxLayout()
        preview_header.addWidget(QLabel("Print preview", objectName="SectionTitle"))
        preview_header.addStretch(1)
        self.layout_summary = QLabel("")
        preview_header.addWidget(self.layout_summary)
        self.page_info = QLabel("")
        self.page_info.setObjectName("PageBadge")
        preview_header.addWidget(self.page_info)
        preview_layout.addLayout(preview_header)
        self.canvas = PreviewCanvas(self, preview_panel)
        preview_layout.addWidget(self.canvas, 1)
        footer = QHBoxLayout()
        footer.addWidget(QLabel("DRAG CARDS TO REORDER", objectName="Eyebrow"))
        footer.addStretch(1)
        previous = QPushButton("←  Previous")
        previous.clicked.connect(lambda: self.change_page(-1))
        following = QPushButton("Next  →")
        following.clicked.connect(lambda: self.change_page(1))
        footer.addWidget(previous)
        footer.addWidget(following)
        preview_layout.addLayout(footer)
        workspace_layout.addWidget(preview_panel, 1)

    def _settings_tab(self):
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(8, 8, 8, 8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(12)

        card_group, card_form = self._form_group("CARD FORMAT")
        self._combo_row(card_form, "Preset", "card_preset", tuple(CARD_PRESETS), "Poker / Standard (63 x 88 mm)")
        self._entry_row(card_form, "Width (mm)", "card_width", self.settings["card_width"])
        self._entry_row(card_form, "Height (mm)", "card_height", self.settings["card_height"])
        layout.addWidget(card_group)

        paper_group, paper_form = self._form_group("PAPER & PLACEMENT")
        self._combo_row(paper_form, "Paper", "paper", tuple(PAPER_SIZES), self.settings["paper"])
        self._combo_row(paper_form, "Orientation", "orientation", ("Portrait", "Landscape"), self.settings["orientation"])
        self._entry_row(paper_form, "Margin (mm)", "margin", self.settings["margin"])
        self._entry_row(paper_form, "Card gap (mm)", "gap", self.settings["gap"])
        offsets = QPushButton("Adjust row/column offsets…")
        offsets.clicked.connect(self.adjust_row_column_offsets)
        paper_form.addRow(offsets)
        note = QLabel("Offsets move whole rows/columns in mm on every page.")
        note.setWordWrap(True)
        paper_form.addRow(note)
        layout.addWidget(paper_group)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return tab

    def _finish_tab(self):
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(8, 8, 8, 8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(12)

        image_group, image_form = self._form_group("IMAGE TREATMENT")
        self._entry_row(image_form, "Bleed (mm)", "bleed", self.settings["bleed"])
        self._combo_row(image_form, "Image fit", "fit_mode", ("Fill (crop)", "Fit (contain)"), self.settings["fit_mode"])
        self._check_row(image_form, "Rounded corners", "rounded", self.settings["rounded"])
        self._entry_row(image_form, "Corner radius (mm)", "round_radius", self.settings["round_radius"])
        layout.addWidget(image_group)

        print_group, print_form = self._form_group("PRINT OPTIONS")
        self._entry_row(print_form, "Export DPI", "dpi", self.settings["dpi"])
        self._check_row(print_form, "Trim marks", "trim_marks", self.settings["trim_marks"])
        self._entry_row(print_form, "Cut line width (px)", "trim_mark_width", self.settings["trim_mark_width"])
        self._check_row(print_form, "Print name labels", "show_labels", self.settings["show_labels"])
        self._check_row(print_form, "Sort by name", "sort_by_name", self.settings["sort_by_name"])
        self._check_row(print_form, "Dark mode", "dark_mode", self.settings["dark_mode"])
        layout.addWidget(print_group)

        back_row = QHBoxLayout()
        back_button = QPushButton("Set card back…")
        back_button.clicked.connect(self.set_back)
        self.back_label = QLabel("None")
        self.back_label.setWordWrap(True)
        back_row.addWidget(back_button)
        back_row.addWidget(self.back_label, 1)
        layout.addLayout(back_row)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return tab

    @staticmethod
    def _form_group(title):
        group = QFrame(objectName="Panel")
        layout = QFormLayout(group)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setHorizontalSpacing(12)
        layout.setVerticalSpacing(9)
        label = QLabel(title, objectName="Eyebrow")
        layout.addRow(label)
        return group, layout

    def _combo_row(self, parent, title, key, values, initial):
        combo = QComboBox()
        combo.addItems(values)
        combo.setCurrentText(str(initial))
        parent.addRow(title, combo)
        self.vars[key] = combo
        if key == "card_preset":
            combo.currentTextChanged.connect(self.preset_changed)
        else:
            combo.currentTextChanged.connect(self.settings_changed)

    def _entry_row(self, parent, title, key, initial):
        entry = QLineEdit(str(initial))
        parent.addRow(title, entry)
        self.vars[key] = entry
        entry.editingFinished.connect(lambda k=key: self.commit_entry(k))

    def _check_row(self, parent, title, key, initial):
        checkbox = QCheckBox(title)
        checkbox.setChecked(bool(initial))
        parent.addRow(checkbox)
        self.vars[key] = checkbox
        checkbox.toggled.connect(self.settings_changed)

    def commit_entry(self, key):
        if key in ("card_width", "card_height") and not self._building:
            self.vars["card_preset"].setCurrentText("Custom")
        self.settings_changed()

    def _widget_value(self, widget):
        if isinstance(widget, QLineEdit):
            return widget.text()
        if isinstance(widget, QComboBox):
            return widget.currentText()
        if isinstance(widget, QCheckBox):
            return widget.isChecked()
        raise TypeError("Unsupported settings widget: {}".format(type(widget).__name__))

    def _set_widget_value(self, widget, value):
        if isinstance(widget, QLineEdit):
            widget.setText(str(value))
        elif isinstance(widget, QComboBox):
            widget.setCurrentText(str(value))
        elif isinstance(widget, QCheckBox):
            widget.setChecked(bool(value))

    def read_settings(self):
        settings = {
            "column_offsets": list(self.settings.get("column_offsets", [])),
            "row_offsets": list(self.settings.get("row_offsets", [])),
        }
        for key, widget in self.vars.items():
            if key == "card_preset":
                continue
            value = self._widget_value(widget)
            if key in ("card_width", "card_height", "margin", "gap", "bleed", "round_radius"):
                value = float(value)
                if not math.isfinite(value):
                    raise ValueError("{} must be a finite number.".format(key.replace("_", " ").capitalize()))
                if value < 0:
                    raise ValueError("{} cannot be negative.".format(key.replace("_", " ").capitalize()))
            elif key == "dpi":
                value = int(value)
                if not 72 <= value <= 1200:
                    raise ValueError("Export DPI must be between 72 and 1200.")
            elif key == "trim_mark_width":
                value = int(value)
                if not 1 <= value <= 20:
                    raise ValueError("Cut line width must be between 1 and 20 pixels.")
            settings[key] = value
        if settings["card_width"] <= 0 or settings["card_height"] <= 0:
            raise ValueError("Card width and height must be greater than zero.")
        return settings

    def adjust_row_column_offsets(self):
        try:
            settings = self.read_settings()
            base_settings = dict(settings, column_offsets=[], row_offsets=[])
            layout = layout_for(base_settings, 1)
        except ValueError as error:
            QMessageBox.critical(self, "Invalid layout", str(error))
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Row and column offsets")
        dialog.resize(430, 500)
        dialog.setModal(True)
        content = QVBoxLayout(dialog)
        explanation = QLabel(
            "Offsets move whole rows or columns from their normal positions. "
            "Positive moves right/down; negative moves left/up. "
            "Offsets apply by row/column number on every page."
        )
        explanation.setWordWrap(True)
        content.addWidget(explanation)
        notebook = QTabWidget()
        content.addWidget(notebook, 1)
        column_widgets = self._offset_editor_tab(
            notebook, "Columns", "Column", layout["columns"], settings["column_offsets"]
        )
        row_widgets = self._offset_editor_tab(
            notebook, "Rows", "Row", layout["rows"], settings["row_offsets"]
        )
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        apply = QPushButton("Apply")
        apply.setObjectName("AccentButton")
        buttons.addWidget(cancel)
        buttons.addWidget(apply)
        content.addLayout(buttons)

        def save_offsets():
            try:
                candidate = self._settings_with_offsets(
                    settings,
                    [widget.value() for widget in column_widgets],
                    [widget.value() for widget in row_widgets],
                )
            except ValueError as error:
                QMessageBox.critical(dialog, "Invalid offsets", str(error))
                return
            self.settings = candidate
            self.schedule_redraw()
            dialog.accept()

        apply.clicked.connect(save_offsets)
        dialog.exec()

    @staticmethod
    def _settings_with_offsets(settings, column_values, row_values):
        candidate = dict(settings)
        for key, values in (
            ("column_offsets", column_values),
            ("row_offsets", row_values),
        ):
            updated = list(candidate[key])
            updated.extend([0.0] * max(0, len(values) - len(updated)))
            updated[: len(values)] = [float(value) for value in values]
            candidate[key] = updated
        layout_for(candidate, 1)
        return candidate

    def _offset_editor_tab(self, notebook, title, axis, count, current_values):
        tab = QWidget()
        notebook.addTab(tab, title)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        form = QFormLayout()
        form.setVerticalSpacing(8)
        widgets = []
        for index in range(count):
            spin = QDoubleSpinBox()
            spin.setRange(-10000, 10000)
            spin.setDecimals(2)
            spin.setSuffix(" mm")
            value = current_values[index] if index < len(current_values) else 0
            spin.setValue(float(value))
            form.addRow("{} {} offset".format(axis, index + 1), spin)
            widgets.append(spin)
        layout.addLayout(form)
        layout.addStretch(1)
        return widgets

    def settings_changed(self, *_args):
        if self._building:
            return
        try:
            settings = self.read_settings()
            theme_changed = settings["dark_mode"] != self.settings.get("dark_mode")
            self.settings = settings
            if theme_changed:
                self.apply_theme()
            self.schedule_redraw()
        except (ValueError, TypeError):
            self.status.setText("Check the layout values")

    def schedule_redraw(self, *_args):
        if self._redraw_timer is None:
            self._redraw_timer = QTimer(self)
            self._redraw_timer.setSingleShot(True)
            self._redraw_timer.timeout.connect(self._run_scheduled_redraw)
        self._redraw_timer.start(70)

    def _run_scheduled_redraw(self):
        self.redraw()

    def preset_changed(self, value):
        if self._building:
            return
        if value in CARD_PRESETS and value != "Custom":
            width, height = CARD_PRESETS[value]
            self.vars["card_width"].setText(str(width))
            self.vars["card_height"].setText(str(height))
        self.settings_changed()
