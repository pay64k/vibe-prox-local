import copy
import math
import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QSettings,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QIcon, QPixmap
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
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabBar,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .config import APP_VERSION, CARD_PRESETS, PAPER_SIZES, layout_for
from .preview import PreviewCanvas
from .splitters import RoundedSplitter
from .upscaler.card_library import save_default_upscale_engine
from .upscaler.image_engine import Engine


class StatusLabel(QLabel):
    messageChanged = Signal(str)

    def __init__(self, text="", parent=None, display=True):
        super().__init__(parent)
        self._display = display
        self.setText(text)

    def setText(self, text):
        text = str(text)
        changed = text != self.text()
        super().setText(text)
        if self._display:
            self.setVisible(bool(text))
        else:
            self.hide()
        if changed:
            self.messageChanged.emit(text)


class ElidedLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._full_text = ""

    def set_full_text(self, text):
        self._full_text = str(text)
        self._update_display_text()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_display_text()

    def _update_display_text(self):
        text = self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, max(0, self.width())
        )
        if text != self.text():
            super().setText(text)


class AppHeader(QFrame):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_workflow_width()

    def update_workflow_width(self):
        layout = self.layout()
        tab_bar = getattr(self, "workflow_tab_bar", None)
        utilities = getattr(self, "header_utilities", None)
        if layout is None or tab_bar is None or utilities is None:
            return
        margins = layout.contentsMargins()
        available_width = self.contentsRect().width() - margins.left() - margins.right()
        right_edge = (
            self.contentsRect().x() + self.contentsRect().width() - margins.right()
        )
        max_tab_width = (
            right_edge
            - tab_bar.geometry().x()
            - max(utilities.minimumWidth(), utilities.sizeHint().width())
            - layout.spacing()
        )
        tab_bar.setFixedWidth(
            max(0, min(int(available_width * 0.7), max_tab_width))
        )
        layout.activate()


class WorkflowTabBar(QTabBar):
    def add_workflow_tab(self, icon, text):
        return self.addTab(icon, text)


class UIMixin:
    def _layout_settings(self):
        if getattr(self, "_ui_state_unavailable", False):
            return None
        settings = getattr(self, "_ui_state_settings", None)
        if settings is not None:
            return settings

        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        settings_path = base / "ProxLocal" / "ui-state.ini"
        try:
            settings_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._ui_state_unavailable = True
            self.log_console_message(
                "Application", "Could not access saved window layout: {}".format(error)
            )
            return None

        settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
        self._ui_state_settings = settings
        return settings

    def _window_splitters(self):
        return (
            ("main", self.main_splitter),
            ("decklist", self.decklist_splitter),
            ("library", self.library_splitter),
            ("library_preview", self.library_preview_splitter),
            ("upscaler", self.upscaler_splitter),
            ("arranger", self.arranger_splitter),
            ("exporter", self.exporter_splitter),
        )

    def _restore_ui_state(self):
        settings = self._layout_settings()
        if settings is None:
            return
        settings.sync()
        if settings.status() != QSettings.Status.NoError:
            self.log_console_message("Application", "Could not read saved window layout.")
            return

        geometry = settings.value("window/geometry")
        if geometry is not None and not self.restoreGeometry(geometry):
            self.log_console_message(
                "Application", "Saved window geometry was invalid; using the default size."
            )
        for name, splitter in self._window_splitters():
            state = settings.value("splitters/{}".format(name))
            if name in ("arranger", "exporter"):
                if state is not None:
                    self._preview_splitter_states[name] = state
                continue
            if state is not None and not splitter.restoreState(state):
                self.log_console_message(
                    "Application",
                    "Saved {} panel sizes were invalid; using the default layout.".format(name),
                )

    def _save_ui_state(self):
        settings = self._layout_settings()
        if settings is None:
            return
        settings.setValue("window/geometry", self.saveGeometry())
        for name, splitter in self._window_splitters():
            if name in ("arranger", "exporter"):
                state = self._preview_splitter_states.get(name)
                if self._preview_splitter_user_moved:
                    state = self._preview_splitter_states.get(
                        self._preview_splitter_active_name
                    )
                elif state is None and name in self._preview_splitters_initialized:
                    state = splitter.saveState()
                if state is not None:
                    settings.setValue("splitters/{}".format(name), state)
                continue
            settings.setValue("splitters/{}".format(name), splitter.saveState())
        settings.sync()
        if settings.status() != QSettings.Status.NoError:
            self.log_console_message("Application", "Could not save window layout.")

    def _build_ui(self):
        self.vars = {}
        self.setObjectName("MainWindow")
        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(14, 12, 14, 14)
        root_layout.setSpacing(12)
        self.setCentralWidget(central)

        self._build_app_header(root_layout)
        console_panel = self._build_console_panel()
        self.workflow_tabs = QTabWidget()
        self.workflow_tabs.addTab(self._build_library_page(), "Library")
        self.workflow_tabs.addTab(self._build_upscaler_page(), "Upscale")
        self.workflow_tabs.addTab(self._build_arranger_page(), "Arrange")
        self.workflow_tabs.addTab(self._build_exporter_page(), "Export")
        self.workflow_tabs.tabBar().hide()
        for index in range(self.workflow_tabs.count()):
            self.workflow_tab_bar.add_workflow_tab(
                self.workflow_tab_icons[index],
                self.workflow_tabs.tabText(index),
            )
        self.workflow_tab_bar.currentChanged.connect(self.workflow_tabs.setCurrentIndex)
        self.workflow_tabs.currentChanged.connect(self.workflow_tab_bar.setCurrentIndex)
        self.workflow_tabs.currentChanged.connect(
            self._library_workflow_tab_changed
        )
        self._syncing_preview_splitters = False
        self._preview_splitters_initialized = set()
        self._preview_splitter_states = {}
        self._preview_splitter_user_moved = False
        self._preview_splitter_active_name = None
        self._preview_splitter_sizes = [900, 390]
        self.arranger_splitter.splitterMoved.connect(
            lambda _position, _index: self._preview_splitter_moved(
                self.arranger_splitter
            )
        )
        self.exporter_splitter.splitterMoved.connect(
            lambda _position, _index: self._preview_splitter_moved(
                self.exporter_splitter
            )
        )
        self.workflow_tabs.currentChanged.connect(
            self._schedule_preview_splitter_sync
        )
        self.main_splitter = RoundedSplitter(Qt.Orientation.Vertical)
        self.main_splitter.addWidget(self.workflow_tabs)
        self.main_splitter.addWidget(console_panel)
        self.main_splitter.setStretchFactor(0, 1)
        self.main_splitter.setStretchFactor(1, 0)
        self.main_splitter.setSizes([680, 110])
        self.decklist_splitter = RoundedSplitter(Qt.Orientation.Horizontal)
        self.decklist_splitter.addWidget(self._build_limitless_panel())
        self.decklist_splitter.addWidget(self.main_splitter)
        self.decklist_splitter.setCollapsible(0, False)
        self.decklist_splitter.setStretchFactor(0, 0)
        self.decklist_splitter.setStretchFactor(1, 1)
        self.decklist_splitter.setSizes([300, 1030])
        root_layout.addWidget(self.decklist_splitter, 1)
        self._build_settings_dialog()

    def _preview_splitter_moved(self, source):
        if self._syncing_preview_splitters:
            return
        self._preview_splitter_sizes = source.sizes()
        name = "arranger" if source is self.arranger_splitter else "exporter"
        self._preview_splitter_states[name] = source.saveState()
        self._preview_splitter_user_moved = True
        self._preview_splitter_active_name = name

    def _schedule_preview_splitter_sync(self, tab_index):
        if tab_index not in (2, 3):
            return
        splitter = (
            self.arranger_splitter if tab_index == 2 else self.exporter_splitter
        )
        QTimer.singleShot(
            0,
            lambda: self._restore_or_sync_preview_splitter(splitter, tab_index),
        )

    def _restore_or_sync_preview_splitter(self, splitter, tab_index):
        if self.workflow_tabs.currentIndex() != tab_index:
            return
        self._syncing_preview_splitters = True
        try:
            page_layout = splitter.parentWidget().layout()
            if page_layout is not None:
                page_layout.activate()
            name = "arranger" if tab_index == 2 else "exporter"
            if name not in self._preview_splitters_initialized:
                state = self._preview_splitter_states.get(name)
                if self._preview_splitter_user_moved:
                    splitter.setSizes(self._preview_splitter_sizes)
                elif state is not None:
                    if not splitter.restoreState(state):
                        self.log_console_message(
                            "Application",
                            "Saved {} panel sizes were invalid; using the default layout.".format(
                                name
                            ),
                        )
                        self._preview_splitter_states.pop(name, None)
                        splitter.setSizes(self._preview_splitter_sizes)
                else:
                    splitter.setSizes(self._preview_splitter_sizes)
                self._preview_splitters_initialized.add(name)
            elif self._preview_splitter_user_moved:
                splitter.setSizes(self._preview_splitter_sizes)
            self._preview_splitter_sizes = splitter.sizes()
            self._preview_splitter_states[name] = splitter.saveState()
            self._preview_splitter_active_name = name
        finally:
            self._syncing_preview_splitters = False

    def _build_app_header(self, parent_layout):
        header = AppHeader(objectName="AppHeader")
        self.brand_header = header
        layout = QHBoxLayout(header)
        layout.setContentsMargins(12, 5, 14, 5)
        layout.setSpacing(12)
        asset_directory = (
            Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
            / "assets"
        )
        self.workflow_tab_icons = []
        for icon_name in ("library.svg", "upscale.svg", "arrange.svg", "export.svg"):
            icon_path = asset_directory / icon_name
            icon = QIcon(str(icon_path))
            if icon.isNull():
                raise RuntimeError(
                    "Could not load workflow icon: {}".format(icon_path)
                )
            self.workflow_tab_icons.append(icon)
        logo_path = asset_directory / "prox_local_logo.png"
        logo_pixmap = QPixmap(str(logo_path))
        if logo_pixmap.isNull():
            raise RuntimeError("Could not load Prox Local logo: {}".format(logo_path))
        brand_mark = QLabel(objectName="BrandMark")
        brand_mark.setFixedSize(48, 48)
        brand_mark.setPixmap(
            logo_pixmap.scaled(
                brand_mark.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        layout.addWidget(brand_mark)
        window_icon = QIcon(str(logo_path))
        if window_icon.isNull():
            raise RuntimeError("Could not load Prox Local window icon: {}".format(logo_path))
        self.setWindowIcon(window_icon)
        brand = QVBoxLayout()
        brand.setSpacing(1)
        brand.addWidget(QLabel("PROX LOCAL", objectName="Brand"))
        brand.addWidget(QLabel("v{}".format(APP_VERSION), objectName="Eyebrow"))
        layout.addLayout(brand)
        layout.addSpacing(12)
        self.workflow_tab_bar = WorkflowTabBar(header)
        self.workflow_tab_bar.setObjectName("WorkflowTabBar")
        self.workflow_tab_bar.setDrawBase(False)
        self.workflow_tab_bar.setIconSize(QSize(24, 24))
        self.workflow_tab_bar.setExpanding(False)
        self.workflow_tab_bar.setUsesScrollButtons(False)
        self.workflow_tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
        header.workflow_tab_bar = self.workflow_tab_bar
        layout.addWidget(self.workflow_tab_bar)
        layout.addStretch(1)
        utilities = QWidget(header, objectName="HeaderUtilities")
        utilities.setMinimumWidth(302)
        header.header_utilities = utilities
        utilities_layout = QHBoxLayout(utilities)
        utilities_layout.setContentsMargins(0, 0, 0, 0)
        utilities_layout.setSpacing(5)
        self.header_project_name = ElidedLabel()
        self.header_project_name.setObjectName("HeaderProjectName")
        self.header_project_name.setFixedWidth(140)
        header.header_project_name = self.header_project_name
        self.header_dirty_indicator = QLabel(
            "Unsaved changes", objectName="ProjectDirtyIndicator"
        )
        self.header_dirty_indicator.setFixedWidth(120)
        self.header_dirty_indicator.setToolTip("This project has unsaved changes.")
        utilities_layout.addWidget(self.header_dirty_indicator)
        utilities_layout.addWidget(self.header_project_name)

        header_buttons = (
            ("undo", "Undo", self.undo, "Ctrl+Z"),
            ("redo", "Redo", self.redo, "Ctrl+Y"),
            ("save", "Save project", self.save_project, "Ctrl+S"),
        )
        self.header_action_buttons = {}
        for icon_name, label, command, shortcut in header_buttons:
            icon_path = asset_directory / "{}.svg".format(icon_name)
            icon = QIcon(str(icon_path))
            if icon.isNull():
                raise RuntimeError(
                    "Could not load header action icon: {}".format(icon_path)
                )
            button = QPushButton(utilities)
            button.setObjectName(
                "AccentButton" if icon_name == "save" else "HeaderActionButton"
            )
            button.setIcon(icon)
            button.setIconSize(QSize(20, 20))
            button.setFixedSize(38, 38)
            button.setToolTip("{} ({})".format(label, shortcut))
            button.setAccessibleName(label)
            button.clicked.connect(command)
            utilities_layout.addWidget(button)
            self.header_action_buttons[icon_name] = button
        self.undo_button = self.header_action_buttons["undo"]
        self.redo_button = self.header_action_buttons["redo"]
        self.header_save_button = self.header_action_buttons["save"]
        settings_icon_path = asset_directory / "settings.svg"
        settings_icon = QIcon(str(settings_icon_path))
        if settings_icon.isNull():
            raise RuntimeError(
                "Could not load settings icon: {}".format(settings_icon_path)
            )
        self.settings_button = QPushButton(utilities)
        self.settings_button.setObjectName("HeaderActionButton")
        self.settings_button.setIcon(settings_icon)
        self.settings_button.setIconSize(QSize(20, 20))
        self.settings_button.setFixedSize(38, 38)
        self.settings_button.setToolTip("Settings")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.clicked.connect(self.show_settings)
        utilities_layout.addWidget(self.settings_button)
        self.tutorial_button = QPushButton("?", utilities)
        self.tutorial_button.setObjectName("HeaderActionButton")
        self.tutorial_button.setFixedSize(38, 38)
        self.tutorial_button.setToolTip("Tutorials")
        self.tutorial_button.setAccessibleName("Tutorials")
        self.tutorial_button.clicked.connect(self.show_tutorial_menu)
        utilities_layout.addWidget(self.tutorial_button)
        layout.addWidget(utilities)
        parent_layout.addWidget(header)

    def show_welcome_if_first_run(self):
        settings = self._layout_settings()
        if settings is not None:
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                self.log_console_message(
                    "Tutorial", "Could not read the saved tutorial preference."
                )
            elif settings.value("tutorial/welcome-shown", False, bool):
                return

        dialog = QDialog(self)
        dialog.setObjectName("WelcomeDialog")
        dialog.setWindowTitle("Welcome to Prox Local")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        layout.addWidget(QLabel("Welcome to Prox Local", objectName="SectionTitle"))
        description = QLabel("Turn card images into print-ready sheets.")
        description.setWordWrap(True)
        layout.addWidget(description)

        self.welcome_tour_button = QPushButton("Start quick tour")
        self.welcome_tour_button.setObjectName("AccentButton")
        self.welcome_decklist_button = QPushButton("I have a decklist")
        self.welcome_explore_button = QPushButton("Explore on my own")
        layout.addWidget(self.welcome_tour_button)
        layout.addWidget(self.welcome_decklist_button)
        layout.addWidget(self.welcome_explore_button)

        choice = {"tour": False, "decklist": False}

        def start_tour():
            choice["tour"] = True
            dialog.accept()

        def start_decklist_tour():
            choice["decklist"] = True
            dialog.accept()

        self.welcome_tour_button.clicked.connect(start_tour)
        self.welcome_decklist_button.clicked.connect(start_decklist_tour)
        self.welcome_explore_button.clicked.connect(dialog.accept)
        dialog.exec()

        if settings is not None:
            settings.setValue("tutorial/welcome-shown", True)
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                self.log_console_message(
                    "Tutorial", "Could not save the tutorial preference."
                )

        if choice["tour"]:
            self.start_tutorial()
        elif choice["decklist"]:
            self.start_tutorial(decklist_mode=True)

    def show_tutorial_menu(self):
        if not hasattr(self, "tutorial_menu"):
            self.tutorial_menu = QMenu(self)
            tutorial_actions = (
                ("Quick start tour", 0, False),
                ("Use a decklist", 0, True),
                ("Import local images", 0, False),
                ("Upscale images (optional)", 1, False),
                ("Arrange a sheet", 2, False),
                ("Export a PDF", 3, False),
            )
            self.tutorial_actions = {}
            for label, step, decklist_mode in tutorial_actions:
                action = self.tutorial_menu.addAction(label)
                action.triggered.connect(
                    lambda _checked=False, start=step, decklist=decklist_mode:
                    self.start_tutorial(start, decklist)
                )
                self.tutorial_actions[label] = action
        position = self.tutorial_button.mapToGlobal(
            self.tutorial_button.rect().bottomLeft()
        )
        self.tutorial_menu.popup(position)

    def start_tutorial(self, start_step=0, decklist_mode=False):
        if not hasattr(self, "tutorial_dialog"):
            self._build_tutorial_dialog()
        self._tutorial_decklist_mode = decklist_mode
        self._show_tutorial_step(start_step)
        self.tutorial_dialog.show()
        self.tutorial_dialog.raise_()
        self.tutorial_dialog.activateWindow()

    def _build_tutorial_dialog(self):
        dialog = QDialog(self)
        dialog.setObjectName("TutorialDialog")
        dialog.setWindowTitle("Prox Local Tutorial")
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        self.tutorial_progress_label = QLabel(objectName="Eyebrow")
        layout.addWidget(self.tutorial_progress_label)
        self.tutorial_title_label = QLabel(objectName="SectionTitle")
        layout.addWidget(self.tutorial_title_label)
        self.tutorial_body_label = QLabel()
        self.tutorial_body_label.setWordWrap(True)
        layout.addWidget(self.tutorial_body_label)

        buttons = QHBoxLayout()
        self.tutorial_back_button = QPushButton("Back")
        self.tutorial_next_button = QPushButton("Next")
        self.tutorial_next_button.setObjectName("AccentButton")
        self.tutorial_skip_button = QPushButton("Skip tutorial")
        buttons.addWidget(self.tutorial_back_button)
        buttons.addStretch(1)
        buttons.addWidget(self.tutorial_skip_button)
        buttons.addWidget(self.tutorial_next_button)
        layout.addLayout(buttons)
        self.tutorial_back_button.clicked.connect(
            lambda: self._show_tutorial_step(self._tutorial_step - 1)
        )
        self.tutorial_next_button.clicked.connect(self._advance_tutorial)
        self.tutorial_skip_button.clicked.connect(dialog.hide)
        self.tutorial_dialog = dialog

    def _show_tutorial_step(self, step):
        if self._tutorial_decklist_mode:
            steps = (
                (
                    "Decklist",
                    "Paste your Limitless decklist into the Project panel on the left. Prox Local syncs the cards and fetches missing artwork; review the result in Arrange.",
                    2,
                ),
                (
                    "Arrange",
                    "Set copy counts, reorder cards by dragging the preview, and adjust paper and print settings.",
                    2,
                ),
                (
                    "Export",
                    "Review the sheet, adjust tint if needed, then export a print-ready PDF.",
                    3,
                ),
                (
                    "Ready to print",
                    "Your decklist is ready to arrange and export. Use Tutorials in the header to revisit any step.",
                    None,
                ),
            )
        else:
            steps = (
                (
                    "Library",
                    "Import local images here, or paste a decklist in Project. Prox Local fetches missing Limitless card art.",
                    0,
                ),
                (
                    "Upscale (optional)",
                    "Upscaling can improve low-resolution images. Queue cards from Library or Arrange; you can skip this and still export.",
                    1,
                ),
                (
                    "Arrange",
                    "Set copy counts, reorder cards by dragging the preview, and adjust paper and print settings.",
                    2,
                ),
                (
                    "Export",
                    "Review the sheet, adjust tint if needed, then export a print-ready PDF.",
                    3,
                ),
                (
                    "Ready to print",
                    "Add images, arrange the sheet, and export a PDF. Use Tutorials in the header to revisit any step.",
                    None,
                ),
            )
        self._tutorial_step = max(0, min(step, len(steps) - 1))
        self._tutorial_step_count = len(steps)
        title, body, tab_index = steps[self._tutorial_step]
        self.tutorial_progress_label.setText(
            "STEP {} OF {}".format(self._tutorial_step + 1, len(steps))
        )
        self.tutorial_title_label.setText(title)
        self.tutorial_body_label.setText(body)
        self.tutorial_back_button.setEnabled(self._tutorial_step > 0)
        self.tutorial_next_button.setText(
            "Done" if self._tutorial_step == len(steps) - 1 else "Next"
        )
        self.tutorial_skip_button.setVisible(
            self._tutorial_step < len(steps) - 1
        )
        if tab_index is not None:
            self.workflow_tabs.setCurrentIndex(tab_index)

    def _advance_tutorial(self):
        if self._tutorial_step == self._tutorial_step_count - 1:
            self.tutorial_dialog.hide()
            return
        self._show_tutorial_step(self._tutorial_step + 1)

    def _build_settings_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Settings")
        dialog.setObjectName("SettingsDialog")
        dialog.setMinimumWidth(440)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addWidget(QLabel("Settings", objectName="SectionTitle"))

        engine_group = QFrame(objectName="Sidebar")
        engine_layout = QVBoxLayout(engine_group)
        engine_layout.setContentsMargins(14, 14, 14, 14)
        engine_layout.setSpacing(9)
        engine_layout.addWidget(
            QLabel(
                "DEFAULT UPSCALE VERSION FOR ARRANGER",
                objectName="Eyebrow",
            )
        )
        self.upscale_engine = QComboBox()
        for engine in Engine:
            self.upscale_engine.addItem(engine.display_name, engine.value)
        index = self.upscale_engine.findData(self.default_upscale_engine.value)
        self.upscale_engine.setCurrentIndex(max(0, index))
        self.upscale_engine.currentIndexChanged.connect(
            self._default_upscale_engine_changed
        )
        engine_layout.addWidget(self.upscale_engine)
        self.upscale_engine_hint = QLabel()
        self.upscale_engine_hint.setWordWrap(True)
        engine_layout.addWidget(self.upscale_engine_hint)
        layout.addWidget(engine_group)
        self._update_upscale_engine_hint(self.upscale_engine.currentIndex())

        library_group = QFrame(objectName="Sidebar")
        library_layout = QVBoxLayout(library_group)
        library_layout.setContentsMargins(14, 14, 14, 14)
        library_layout.setSpacing(9)
        library_layout.addWidget(QLabel("CARD LIBRARY", objectName="Eyebrow"))
        self.library_root_label = QLabel(str(self.card_library.root))
        self.library_root_label.setWordWrap(True)
        self.library_root_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        library_layout.addWidget(self.library_root_label)
        self.settings_library_choose_button = QPushButton("Choose library folder")
        self.settings_library_choose_button.clicked.connect(self.choose_library_folder)
        library_layout.addWidget(self.settings_library_choose_button)
        layout.addWidget(library_group)

        ai_group = QFrame(objectName="Sidebar")
        ai_layout = QVBoxLayout(ai_group)
        ai_layout.setContentsMargins(14, 14, 14, 14)
        ai_layout.setSpacing(9)
        ai_layout.addWidget(QLabel("LOCAL AI UPSCALING", objectName="Eyebrow"))
        self.install_ai_button = QPushButton("Install CPU AI (~345 MB)")
        self.install_ai_button.clicked.connect(self.install_upscale_ai)
        ai_layout.addWidget(self.install_ai_button)
        self.settings_ai_progress = QProgressBar()
        self.settings_ai_progress.setRange(0, 100)
        self.settings_ai_progress.setValue(0)
        ai_layout.addWidget(self.settings_ai_progress)
        self.settings_ai_status = QLabel()
        self.settings_ai_status.setWordWrap(True)
        ai_layout.addWidget(self.settings_ai_status)
        layout.addWidget(ai_group)

        vulkan_group = QFrame(objectName="Sidebar")
        vulkan_layout = QVBoxLayout(vulkan_group)
        vulkan_layout.setContentsMargins(14, 14, 14, 14)
        vulkan_layout.setSpacing(9)
        vulkan_layout.addWidget(QLabel("VULKAN GPU UPSCALING", objectName="Eyebrow"))
        vulkan_layout.addWidget(
            QLabel(
                "Download four Vulkan-ready models for supported AMD, NVIDIA, or Intel GPUs.",
                wordWrap=True,
            )
        )
        self.install_vulkan_ai_button = QPushButton("Install Vulkan GPU AI (~70 MB)")
        self.install_vulkan_ai_button.clicked.connect(self.install_vulkan_upscale_ai)
        vulkan_layout.addWidget(self.install_vulkan_ai_button)
        self.settings_vulkan_progress = QProgressBar()
        self.settings_vulkan_progress.setRange(0, 100)
        self.settings_vulkan_progress.setValue(0)
        vulkan_layout.addWidget(self.settings_vulkan_progress)
        self.settings_vulkan_status = QLabel()
        self.settings_vulkan_status.setWordWrap(True)
        vulkan_layout.addWidget(self.settings_vulkan_status)
        layout.addWidget(vulkan_group)

        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)
        self.settings_dialog = dialog
        self._update_ai_install_status()

    def show_settings(self):
        self._update_ai_install_status()
        self.library_root_label.setText(str(self.card_library.root))
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def _default_upscale_engine_changed(self, index):
        try:
            engine = Engine(self.upscale_engine.itemData(index))
            save_default_upscale_engine(engine)
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.critical(self, "Could not save settings", str(error))
            previous_index = self.upscale_engine.findData(
                self.default_upscale_engine.value
            )
            self.upscale_engine.blockSignals(True)
            self.upscale_engine.setCurrentIndex(previous_index)
            self.upscale_engine.blockSignals(False)
            return
        self.default_upscale_engine = engine
        self._update_ai_install_status()
        self._update_upscale_engine_hint(index)
        defaults = [
            (card, self.default_upscaled_path_for(card.path))
            for card in self.cards
            if card.upscaled_path is None
        ]
        defaults = [(card, path) for card, path in defaults if path is not None]
        if defaults:
            self.snapshot()
            for card, upscaled_path in defaults:
                card.upscaled_path = upscaled_path
            self.refresh_cards()

    def _build_console_panel(self):
        panel = QFrame(objectName="ConsolePanel")
        self.console_panel = panel
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 7, 10, 8)
        layout.setSpacing(5)
        layout.addWidget(QLabel("CONSOLE LOG", objectName="Eyebrow"))
        self.console_log = QPlainTextEdit()
        self.console_log.setObjectName("ConsoleLog")
        self.console_log.setReadOnly(True)
        self.console_log.document().setMaximumBlockCount(200)
        layout.addWidget(self.console_log)
        return panel

    def _status_label(self, text, tab_name, display=True):
        label = StatusLabel(
            text,
            parent=None if display else self,
            display=display,
        )
        label.setObjectName("Status")
        label.messageChanged.connect(
            lambda message, source=tab_name: self.log_console_message(source, message)
        )
        self.log_console_message(tab_name, text)
        return label

    def log_console_message(self, tab_name, message):
        message = " ".join(str(message).split())
        if not message:
            return
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.console_log.appendPlainText(
            "{} [{}] {}".format(timestamp, tab_name, message)
        )
        scrollbar = self.console_log.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _build_arranger_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        workspace = RoundedSplitter(Qt.Orientation.Horizontal, page)
        self.arranger_splitter = workspace
        page_layout.addWidget(workspace, 1)

        sidebar = QFrame(objectName="Sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(14, 14, 14, 14)
        self.notebook = QTabWidget()
        self.notebook.setObjectName("ArrangeNotebook")
        cards_tab = QWidget()
        cards_tab.setObjectName("ArrangeCardsTab")
        cards_layout = QVBoxLayout(cards_tab)
        cards_layout.setContentsMargins(10, 12, 10, 10)
        cards_layout.setSpacing(9)
        from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget

        self.card_tree = QTableWidget(0, 4)
        self.card_tree.setHorizontalHeaderLabels(("Image", "Qty", "Pixels", "Upscaled"))
        self.card_tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.card_tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.card_tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.card_tree.setAlternatingRowColors(True)
        self.card_tree.verticalHeader().hide()
        self.card_tree.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.card_tree.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.card_tree.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.card_tree.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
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
                ("Duplicate", self.duplicate_selected),
                ("Remove", self.delete_selected),
            )
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            actions.addWidget(button, index // 2, index % 2)
        clear_button = QPushButton("Clear all cards")
        clear_button.clicked.connect(self.clear_all_cards)
        actions.addWidget(clear_button, 1, 0, 1, 2)
        reset_positions = QPushButton("Reset all card positions")
        reset_positions.clicked.connect(self.reset_card_positions)
        actions.addWidget(reset_positions, 2, 0, 1, 2)
        upscale_missing = QPushButton("Queue missing upscales")
        upscale_missing.clicked.connect(self.queue_missing_arranger_upscales)
        actions.addWidget(upscale_missing, 3, 0, 1, 2)
        cards_layout.addLayout(actions)
        self.notebook.addTab(cards_tab, "Cards")

        layout_tab = self._settings_tab()
        layout_tab.setObjectName("ArrangePageTab")
        self.notebook.addTab(layout_tab, "Page")
        finish_tab = self._finish_tab()
        finish_tab.setObjectName("ArrangeFinishTab")
        self.notebook.addTab(finish_tab, "Finish")
        sidebar_layout.addWidget(self.notebook, 1)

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
        self.page_info.setMinimumHeight(30)
        preview_details = QHBoxLayout()
        preview_layout.addLayout(preview_header)
        preview_details.addWidget(self.page_info)
        preview_details.addStretch(1)
        preview_layout.addLayout(preview_details)
        self.canvas = PreviewCanvas(self, preview_panel)
        preview_layout.addWidget(self.canvas, 1)
        workspace.addWidget(preview_panel)
        workspace.addWidget(sidebar)
        workspace.setStretchFactor(0, 1)
        workspace.setStretchFactor(1, 0)
        workspace.setSizes([900, 390])
        return page

    def _settings_tab(self):
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(8, 8, 8, 8)
        scroll = QScrollArea()
        scroll.setObjectName("ArrangePageScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("ArrangePageContent")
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
        scroll.setObjectName("ArrangeFinishScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("ArrangeFinishContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(12)

        image_group, image_form = self._form_group("IMAGE TREATMENT")
        self._entry_row(image_form, "Bleed (mm)", "bleed", self.settings["bleed"])
        self._check_row(image_form, "Rounded corners", "rounded", self.settings["rounded"])
        self._entry_row(image_form, "Corner radius (mm)", "round_radius", self.settings["round_radius"])
        layout.addWidget(image_group)

        print_group, print_form = self._form_group("PRINT OPTIONS")
        self._entry_row(print_form, "Export DPI", "dpi", self.settings["dpi"])
        self._check_row(print_form, "Cut lines", "cut_lines", self.settings["cut_lines"])
        self._entry_row(print_form, "Cut line width (px)", "cut_line_width", self.settings["cut_line_width"])
        self._check_row(
            print_form,
            "Partial corner cut marks",
            "partial_cut_marks",
            self.settings["partial_cut_marks"],
        )
        self._check_row(
            print_form,
            "Green cut marks on all cards",
            "all_card_cut_marks",
            self.settings["all_card_cut_marks"],
        )
        self._check_row(print_form, "Sort by name", "sort_by_name", self.settings["sort_by_name"])
        self._check_row(print_form, "Debug mode", "debug_mode", self.settings["debug_mode"])
        layout.addWidget(print_group)

        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return tab

    def _build_project_controls(self):
        controls = QWidget()
        controls.setObjectName("ProjectControls")
        layout = QVBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        actions = QGridLayout()
        actions.setSpacing(6)
        for text, command, object_name in (
            ("New project", self.new_project, ""),
            ("Open project", self.open_project, ""),
            ("Save project", self.save_project, ""),
            ("Save project as", self.save_project_as, ""),
        ):
            button = QPushButton(text)
            button.setObjectName(object_name)
            button.clicked.connect(command)
            index = actions.count()
            actions.addWidget(button, index // 2, index % 2)
        layout.addLayout(actions)
        layout.addWidget(QLabel("Project name", objectName="Eyebrow"))
        self.project_name = QLineEdit()
        self.project_name.setPlaceholderText("Project name")
        self.project_name.textChanged.connect(self._update_header_project_state)
        layout.addWidget(self.project_name)
        layout.addWidget(QLabel("Description", objectName="Eyebrow"))
        self.project_description = QTextEdit()
        self.project_description.setFixedHeight(52)
        self.project_description.setPlaceholderText("Project description")
        self.project_description.textChanged.connect(
            self._update_header_project_state
        )
        layout.addWidget(self.project_description)
        layout.addWidget(QLabel("Decklist URL", objectName="Eyebrow"))
        self.project_decklist_url = QLineEdit()
        self.project_decklist_url.setPlaceholderText("https://")
        self.project_decklist_url.textChanged.connect(
            self._update_header_project_state
        )
        layout.addWidget(self.project_decklist_url)
        self.status = self._status_label("", "Arrange")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        return controls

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
            "card_positions": copy.deepcopy(self.settings.get("card_positions", {})),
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
            elif key == "cut_line_width":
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
            previous_capacity = layout_for(self.settings, 1)["capacity"]
            if (
                settings["sort_by_name"] != self.settings["sort_by_name"]
                or layout_for(settings, 1)["capacity"] != previous_capacity
            ):
                settings["card_positions"] = {}
            self.settings = settings
            self._update_header_project_state()
            self.schedule_redraw()
        except (ValueError, TypeError):
            self.status.setText("Check the layout values")
            self._update_header_project_state()

    def _update_header_project_state(self, *_args):
        if not hasattr(self, "header_project_name") or not hasattr(
            self, "project_name"
        ):
            return
        name = self.project_name.text().strip()
        if not name and self.project_path:
            name = Path(self.project_path).name.removesuffix(".proxlocal.json")
        if not name:
            name = "Untitled project"
        self.header_project_name.set_full_text(name)
        self.header_project_name.setToolTip(name)
        dirty = self.project_is_dirty()
        self.header_dirty_indicator.setVisible(dirty)
        self.undo_button.setEnabled(bool(self.history))
        self.redo_button.setEnabled(bool(self.redo_history))
        self.brand_header.update_workflow_width()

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
