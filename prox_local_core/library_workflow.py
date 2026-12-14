import json
import os
import queue
import re
import threading
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QAbstractItemView,
)

from .config import MAX_CARD_COPIES, Card
from .preview import ZoomPanMixin, logical_pixmap_size, widget_device_pixel_ratio
from .splitters import RoundedSplitter
from .theme import PRIMARY_COLOR
from .upscaler.card_library import (
    LIBRARY_CATEGORIES,
    CardLibrary,
    load_library_root,
    save_library_root,
)
from .upscaler.decklist import (
    DeckCard,
    DeckListError,
    basic_energy_variant,
    parse_decklist,
)
from .upscaler.image_engine import SUPPORTED_SUFFIXES, UPSCALE_ENGINE_METADATA_KEY
from .upscaler.limitless_import import CardImageFetchError


_LOCAL_DECKLIST_ROW = re.compile(r"^@local\s+(\d+)\s+(.+)$", re.IGNORECASE)
_DECKLIST_SECTION = re.compile(r"^[^:]+:\s*\d+\s*$")
_LIMITLESS_IMAGE_NAME = re.compile(
    r"(?P<name>.+)_(?P<set>[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)_"
    r"(?P<number>\d{3})(?:_x\d+)?(?:_\d+)?$",
    re.IGNORECASE,
)


def _library_path_key(path):
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _scan_library_for_refresh(root, previous_signatures):
    library = CardLibrary(root)
    entries = []
    for category in LIBRARY_CATEGORIES:
        originals = root / category / "originals"
        if not originals.is_dir():
            continue
        for path in originals.iterdir():
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
                continue
            try:
                file_stat = path.stat()
            except FileNotFoundError:
                continue
            has_upscaled = library.contains_upscaled(path)
            signature = (
                file_stat.st_mtime_ns,
                file_stat.st_size,
                has_upscaled,
            )
            thumbnail = None
            if previous_signatures.get(_library_path_key(path)) != signature:
                try:
                    with Image.open(path) as image:
                        thumbnail = image.convert("RGBA")
                        thumbnail.thumbnail((132, 184), Image.Resampling.LANCZOS)
                        thumbnail = thumbnail.copy()
                except OSError:
                    thumbnail = None
            entries.append((path, signature, thumbnail))
    return sorted(
        entries,
        key=lambda entry: (entry[0].name.casefold(), str(entry[0]).casefold()),
    )


class ResizableImagePreview(ZoomPanMixin, QWidget):
    def __init__(self, text):
        super().__init__()
        self._initialize_zoom_pan()
        self._text = text
        self._source_pixmap = QPixmap()
        self._display_pixmap = QPixmap()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    def setText(self, text):
        self._text = text
        self.update()

    def pixmap(self):
        return self._display_pixmap

    def set_source_pixmap(self, pixmap, preserve_zoom=False):
        self._source_pixmap = pixmap
        self._zoom_has_content = not pixmap.isNull()
        if not preserve_zoom or pixmap.isNull():
            self.reset_zoom()
        self._update_scaled_pixmap()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scaled_pixmap()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        if self._display_pixmap.isNull():
            painter.setPen(self.palette().color(self.foregroundRole()))
            painter.drawText(
                self.contentsRect(),
                Qt.AlignmentFlag.AlignCenter,
                self._text,
            )
            return
        if abs(
            self._display_pixmap.devicePixelRatio() - widget_device_pixel_ratio(self)
        ) > 0.01:
            self._update_scaled_pixmap()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        image_rect = self._zoom_rect(
            logical_pixmap_size(self._source_pixmap), self.contentsRect(), True
        )
        painter.drawPixmap(image_rect, self._display_pixmap, self._display_pixmap.rect())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            image_rect = self._zoom_rect(
                logical_pixmap_size(self._source_pixmap), self.contentsRect(), True
            )
            if self._begin_pan(event.position().toPoint(), image_rect):
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._move_pan(
            event.position(),
            logical_pixmap_size(self._source_pixmap),
            self.contentsRect(),
            True,
        ):
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._end_pan()
        ):
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        if self._handle_zoom_wheel(event):
            return
        super().wheelEvent(event)

    def _zoom_changed(self):
        self._update_zoom_cursor()
        self._update_scaled_pixmap()

    def _update_scaled_pixmap(self):
        if self._source_pixmap.isNull():
            self._display_pixmap = QPixmap()
            self.update()
            return
        image_rect = self._zoom_rect(
            logical_pixmap_size(self._source_pixmap), self.contentsRect(), True
        )
        if image_rect.isEmpty():
            self._display_pixmap = QPixmap()
            return
        device_pixel_ratio = widget_device_pixel_ratio(self)
        physical_size = QSize(
            max(1, round(image_rect.width() * device_pixel_ratio)),
            max(1, round(image_rect.height() * device_pixel_ratio)),
        )
        self._display_pixmap = self._source_pixmap.scaled(
            physical_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._display_pixmap.setDevicePixelRatio(device_pixel_ratio)
        self.update()


class LibraryWorkflowMixin:
    def _initialize_library_workflow(self):
        try:
            stored_root = load_library_root()
            if stored_root is None:
                local_app_data = os.environ.get("LOCALAPPDATA")
                base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
                library_root = base / "ProxLocal" / "Card Library"
            else:
                library_root = stored_root

            self.card_library = CardLibrary(library_root)
            self.card_library.initialize()
            if stored_root is None:
                save_library_root(self.card_library.root)
        except OSError as error:
            QMessageBox.critical(
                self, "Card library could not be initialized", str(error)
            )
            raise

        self._library_quantity_by_path = {}
        self._latest_deck_paths = []
        self._library_import_events = queue.Queue()
        self._library_import_cancel = threading.Event()
        self._library_import_thread = None
        self._library_import_timer = None
        self._library_import_active = False
        self._library_refresh_events = queue.Queue()
        self._library_refresh_thread = None
        self._library_refresh_timer = None
        self._library_refresh_active = False
        self._library_refresh_repeat = False
        self._decklist_sync_timer = None
        self._decklist_sync_pending = False
        self._decklist_sync_pending_record_undo = True
        self._limitless_cards_by_path = {}
        self._library_grid_needs_refresh = False

    def _build_limitless_panel(self):
        project_panel = QFrame(objectName="Sidebar")
        project_panel.setMinimumWidth(230)
        decklist_layout = QVBoxLayout(project_panel)
        decklist_layout.setContentsMargins(12, 12, 12, 12)
        decklist_layout.setSpacing(6)
        decklist_layout.addWidget(QLabel("Project", objectName="SectionTitle"))
        decklist_layout.addWidget(self._build_project_controls())
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        decklist_layout.addWidget(divider)
        decklist_layout.addWidget(QLabel("Decklist", objectName="SectionTitle"))
        self.library_decklist_editor = QPlainTextEdit()
        self.library_decklist_editor.setObjectName("LimitlessDecklist")
        self.library_decklist_editor.setPlaceholderText(
            "4 Duskull PRE 35\n2 Ultra Ball MEG 131"
        )
        self.library_decklist_editor.textChanged.connect(
            self._decklist_editor_changed
        )
        decklist_layout.addWidget(self.library_decklist_editor, 1)
        self.limitless_progress = QProgressBar()
        self.limitless_progress.setVisible(False)
        decklist_layout.addWidget(self.limitless_progress)
        self.limitless_status = self._status_label("", "Library", display=False)
        self.limitless_fetch_button = QPushButton("Fetch card images")
        self.limitless_fetch_button.setObjectName("AccentButton")
        self.limitless_fetch_button.clicked.connect(self.start_limitless_import)
        decklist_layout.addWidget(self.limitless_fetch_button)
        decklist_layout.addWidget(QLabel("Basic Energy printing"))
        self.energy_variant_combo = QComboBox()
        self.energy_variant_combo.addItem("Do not convert energies", None)
        self.energy_variant_combo.addItem(
            "HeartGold & SoulSilver (HS)", "HS"
        )
        self.energy_variant_combo.addItem("Full Bling", "Full Bling")
        self.energy_variant_combo.addItem("Mega Evolution (MEE)", "Mega Evolution")
        self.energy_variant_combo.addItem("Scarlet & Violet (SVE)", "SVE")
        self.energy_variant_combo.setCurrentIndex(0)
        self.energy_variant_combo.currentIndexChanged.connect(
            self._energy_variant_selection_changed
        )
        decklist_layout.addWidget(self.energy_variant_combo)
        self.limitless_cancel_button = QPushButton("Cancel fetch")
        self.limitless_cancel_button.setEnabled(False)
        self.limitless_cancel_button.clicked.connect(self.cancel_limitless_import)
        decklist_layout.addWidget(self.limitless_cancel_button)
        self.send_deck_upscale_button = QPushButton("Send to upscale")
        self.send_deck_upscale_button.setEnabled(False)
        self.send_deck_upscale_button.clicked.connect(self.send_fetched_deck_to_upscale)
        decklist_layout.addWidget(self.send_deck_upscale_button)
        self._library_import_timer = QTimer(self)
        self._library_import_timer.timeout.connect(self.poll_library_import)
        self._decklist_sync_timer = QTimer(self)
        self._decklist_sync_timer.setSingleShot(True)
        self._decklist_sync_timer.setInterval(600)
        self._decklist_sync_timer.timeout.connect(self.sync_decklist_to_arranger)
        return project_panel

    def _build_library_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 14, 0, 0)
        title = QLabel("Card library", objectName="SectionTitle")
        header.addWidget(title)
        self.library_count = QLabel("0 cards", objectName="Eyebrow")
        header.addWidget(self.library_count)
        header.addStretch(1)
        layout.addLayout(header)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        self.library_search = QLineEdit(objectName="LibrarySearch")
        self.library_search.setPlaceholderText("Search cards...")
        self.library_search.setClearButtonEnabled(True)
        self.library_search.setFixedWidth(266)
        self.library_search.textChanged.connect(self._filter_library_grid)
        actions.addWidget(self.library_search)
        self.library_import_button = QPushButton("Import local images")
        self.library_refresh_button = QPushButton("Refresh library")
        self.library_refresh_button.setAccessibleName("Refresh card library")
        self.library_refresh_button.setToolTip(
            "Check the library folder for externally added, removed, or changed images."
        )
        for button, callback in (
            (self.library_import_button, self.import_library_images),
            (self.library_refresh_button, self.refresh_library),
        ):
            button.setStyleSheet("padding: 8px 8px; font-size: 8.5pt;")
            button.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
            )
            button.setFixedWidth(button.sizeHint().width())
            button.clicked.connect(callback)
            actions.addWidget(button)
        self._library_refresh_timer = QTimer(self)
        self._library_refresh_timer.timeout.connect(self.poll_library_refresh)
        actions.addStretch(1)
        layout.addLayout(actions)

        splitter = RoundedSplitter(Qt.Orientation.Horizontal)
        self.library_splitter = splitter
        self.library_grid = QListWidget()
        self.library_grid.setViewMode(QListView.ViewMode.IconMode)
        self.library_grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.library_grid.setMovement(QListView.Movement.Static)
        self.library_grid.setWrapping(True)
        self.library_grid.setWordWrap(True)
        self.library_grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.library_grid.setIconSize(QSize(132, 184))
        self.library_grid.setGridSize(QSize(166, 232))
        self.library_grid.setSpacing(6)
        self.library_grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.library_grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.library_grid.customContextMenuRequested.connect(
            self._show_library_context_menu
        )
        self.library_grid.currentItemChanged.connect(self._show_library_details)
        splitter.addWidget(self.library_grid)

        details = QFrame(objectName="Sidebar")
        detail_layout = QVBoxLayout(details)
        detail_layout.setContentsMargins(18, 10, 10, 10)
        detail_layout.setSpacing(10)

        self.library_preview_splitter = RoundedSplitter(
            Qt.Orientation.Vertical, details
        )
        self.library_preview = ResizableImagePreview("Select an image to inspect it")
        self.library_preview.setObjectName("ImagePreview")
        self._library_preview_paths = []
        self._library_preview_index = 0
        self.library_preview_container = QWidget()
        preview_layout = QVBoxLayout(self.library_preview_container)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(6)
        preview_layout.addWidget(self.library_preview, 1)
        preview_navigation = QHBoxLayout()
        preview_navigation.setContentsMargins(0, 0, 0, 0)
        self.library_preview_previous = QPushButton("<")
        self.library_preview_previous.setObjectName("LibraryPreviewArrowButton")
        self.library_preview_previous.setToolTip("Show previous image")
        self.library_preview_previous.setAccessibleName("Previous library preview")
        self.library_preview_previous.setEnabled(False)
        self.library_preview_previous.clicked.connect(
            lambda: self._step_library_preview(-1)
        )
        preview_navigation.addWidget(self.library_preview_previous)
        self.library_preview_next = QPushButton(">")
        self.library_preview_next.setObjectName("LibraryPreviewArrowButton")
        self.library_preview_next.setToolTip("Show next image")
        self.library_preview_next.setAccessibleName("Next library preview")
        self.library_preview_next.setEnabled(False)
        self.library_preview_next.clicked.connect(
            lambda: self._step_library_preview(1)
        )
        preview_navigation.addWidget(self.library_preview_next)
        self.library_preview_indicator = QLabel("Original")
        self.library_preview_indicator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_navigation.addWidget(self.library_preview_indicator, 1)
        self.library_zoom_in_button = QPushButton("Zoom in")
        self.library_zoom_in_button.setAccessibleName("Zoom in library preview")
        self.library_zoom_in_button.clicked.connect(self.library_preview.zoom_in)
        preview_navigation.addWidget(self.library_zoom_in_button)
        self.library_zoom_out_button = QPushButton("Zoom out")
        self.library_zoom_out_button.setAccessibleName("Zoom out library preview")
        self.library_zoom_out_button.clicked.connect(self.library_preview.zoom_out)
        preview_navigation.addWidget(self.library_zoom_out_button)
        self.library_zoom_reset_button = QPushButton("Reset zoom")
        self.library_zoom_reset_button.setAccessibleName(
            "Reset library preview zoom"
        )
        self.library_zoom_reset_button.clicked.connect(self.library_preview.reset_zoom)
        preview_navigation.addWidget(self.library_zoom_reset_button)
        preview_layout.addLayout(preview_navigation)
        self.library_preview_splitter.addWidget(self.library_preview_container)

        details_content = QFrame(objectName="LibraryDetails")
        details_content_layout = QVBoxLayout(details_content)
        details_content_layout.setContentsMargins(0, 0, 0, 0)
        details_content_layout.setSpacing(10)
        self.library_detail_name = QLabel("No image selected", objectName="SectionTitle")
        self.library_detail_name.setWordWrap(True)
        details_content_layout.addWidget(self.library_detail_name)
        detail_form = QFormLayout()
        self.library_detail_category = QLabel("—")
        self.library_detail_size = QLabel("—")
        self.library_detail_status = QLabel("—")
        self.library_detail_model = QLabel("—")
        self.library_detail_upscaled_size = QLabel("—")
        self.library_detail_original_path = QLabel("—")
        self.library_detail_upscaled_path = QLabel("—")
        for label, field in (
            ("Category", self.library_detail_category),
            ("Original size", self.library_detail_size),
            ("Upscale status", self.library_detail_status),
            ("Upscale model", self.library_detail_model),
            ("Upscaled size", self.library_detail_upscaled_size),
            ("Original file", self.library_detail_original_path),
            ("Upscaled file", self.library_detail_upscaled_path),
        ):
            field.setWordWrap(True)
            detail_form.addRow(label, field)
        details_content_layout.addLayout(detail_form)

        details_scroll = QScrollArea()
        details_scroll.setObjectName("LibraryDetailsScroll")
        details_scroll.setWidgetResizable(True)
        details_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        details_scroll.setWidget(details_content)
        self.library_preview_splitter.addWidget(details_scroll)
        self.library_preview_splitter.setStretchFactor(0, 3)
        self.library_preview_splitter.setStretchFactor(1, 2)
        self.library_preview_splitter.setSizes([380, 240])
        detail_layout.addWidget(self.library_preview_splitter, 1)
        splitter.addWidget(details)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([650, 360])
        layout.addWidget(splitter, 1)

        self.library_status = self._status_label("", "Library", display=False)
        self._refresh_library_grid()
        return page

    def _library_paths(self):
        paths = []
        for category in LIBRARY_CATEGORIES:
            originals = self.card_library.root / category / "originals"
            if originals.is_dir():
                paths.extend(
                    path
                    for path in originals.iterdir()
                    if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
                )
        return sorted(paths, key=lambda path: path.name.casefold())

    def _refresh_library_grid(self, select_path=None):
        if not hasattr(self, "library_grid"):
            return
        if self._library_refresh_active:
            self._library_refresh_repeat = True
            return
        self._library_grid_needs_refresh = False
        paths = self._library_paths()
        self.library_grid.clear()
        selected_row = None
        for row, path in enumerate(paths):
            thumbnail = QPixmap(str(path))
            has_upscaled = self.card_library.contains_upscaled(path)
            if not thumbnail.isNull():
                thumbnail = thumbnail.scaled(
                    self.library_grid.iconSize(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                if has_upscaled:
                    self._draw_upscaled_badge(thumbnail)
            item = QListWidgetItem(QIcon(thumbnail), path.name)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            tooltip = str(path)
            if has_upscaled:
                tooltip += "\nUpscaled version available"
            item.setToolTip(tooltip)
            try:
                file_stat = path.stat()
                signature = (
                    file_stat.st_mtime_ns,
                    file_stat.st_size,
                    has_upscaled,
                )
            except OSError:
                signature = None
            item.setData(Qt.ItemDataRole.UserRole + 1, signature)
            self.library_grid.addItem(item)
            if select_path and os.path.normcase(str(path)) == os.path.normcase(str(select_path)):
                selected_row = row
        self.library_count.setText(
            "{} card{}".format(len(paths), "" if len(paths) == 1 else "s")
        )
        if selected_row is not None:
            self.library_grid.setCurrentRow(selected_row)
        elif paths and self.library_grid.currentRow() < 0:
            self.library_grid.setCurrentRow(0)
        elif not paths:
            self._show_library_details(None, None)
        self._filter_library_grid(self.library_search.text())

    def refresh_library(self):
        if self._library_refresh_active:
            return
        if self._library_import_active:
            self.library_status.setText(
                "Wait for the current image import to finish before refreshing."
            )
            return

        previous_signatures = {}
        for index in range(self.library_grid.count()):
            item = self.library_grid.item(index)
            signature = item.data(Qt.ItemDataRole.UserRole + 1)
            if signature is not None:
                previous_signatures[
                    _library_path_key(item.data(Qt.ItemDataRole.UserRole))
                ] = signature

        self._library_refresh_active = True
        self._library_refresh_repeat = False
        self.library_refresh_button.setText("Refreshing...")
        self.library_refresh_button.setEnabled(False)
        self.library_import_button.setEnabled(False)
        self.limitless_fetch_button.setEnabled(False)
        self.settings_library_choose_button.setEnabled(False)
        self.library_status.setText("Refreshing library...")
        root = self.card_library.root

        def scan():
            try:
                entries = _scan_library_for_refresh(root, previous_signatures)
            except OSError as error:
                self._library_refresh_events.put(("failed", error))
            else:
                self._library_refresh_events.put(("finished", entries))

        self._library_refresh_thread = threading.Thread(target=scan, daemon=True)
        self._library_refresh_thread.start()
        self._library_refresh_timer.start(50)

    def poll_library_refresh(self):
        while True:
            try:
                event, value = self._library_refresh_events.get_nowait()
            except queue.Empty:
                return
            if event == "failed":
                self._finish_library_refresh()
                self.library_status.setText("Library refresh failed: {}".format(value))
                QMessageBox.critical(
                    self,
                    "Could not refresh library",
                    str(value),
                )
                self._schedule_pending_decklist_sync()
                return
            if event == "finished":
                old_paths = {
                    _library_path_key(
                        self.library_grid.item(index).data(
                            Qt.ItemDataRole.UserRole
                        )
                    )
                    for index in range(self.library_grid.count())
                }
                new_paths = {
                    _library_path_key(path)
                    for path, _signature, _thumbnail in value
                }
                added = len(new_paths - old_paths)
                removed = len(old_paths - new_paths)
                self._apply_library_refresh(value)
                self.library_status.setText(
                    "Library refreshed: {} added, {} removed.".format(
                        added, removed
                    )
                )
                repeat = self._library_refresh_repeat
                self._finish_library_refresh()
                self._schedule_pending_decklist_sync()
                if repeat:
                    QTimer.singleShot(0, self.refresh_library)
                return

    def _finish_library_refresh(self):
        self._library_refresh_timer.stop()
        self._library_refresh_active = False
        self.library_refresh_button.setText("Refresh library")
        self.library_refresh_button.setEnabled(True)
        self.library_import_button.setEnabled(True)
        self.limitless_fetch_button.setEnabled(True)
        self.settings_library_choose_button.setEnabled(True)

    def _apply_library_refresh(self, entries):
        self._library_grid_needs_refresh = False
        existing_items = {}
        selected_paths = set()
        for index in range(self.library_grid.count()):
            item = self.library_grid.item(index)
            path = item.data(Qt.ItemDataRole.UserRole)
            key = _library_path_key(path)
            existing_items[key] = item
            if item.isSelected():
                selected_paths.add(key)
        current_path = self._current_library_path()
        current_key = _library_path_key(current_path) if current_path else None
        new_paths = {
            _library_path_key(path)
            for path, _signature, _thumbnail in entries
        }

        self.library_grid.setUpdatesEnabled(False)
        blocker = QSignalBlocker(self.library_grid)
        try:
            for row in range(self.library_grid.count() - 1, -1, -1):
                item = self.library_grid.item(row)
                key = _library_path_key(item.data(Qt.ItemDataRole.UserRole))
                if key not in new_paths:
                    self.library_grid.takeItem(row)
                    existing_items.pop(key, None)

            for path, signature, thumbnail in entries:
                key = _library_path_key(path)
                item = existing_items.get(key)
                has_upscaled = signature[2]
                if item is None:
                    item = QListWidgetItem(path.name)
                    item.setData(Qt.ItemDataRole.UserRole, str(path))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
                    self._insert_library_item(item, path)
                if item.data(Qt.ItemDataRole.UserRole + 1) != signature:
                    self._set_library_item_thumbnail(item, thumbnail, has_upscaled)
                    item.setToolTip(
                        str(path)
                        + ("\nUpscaled version available" if has_upscaled else "")
                    )
                    item.setData(Qt.ItemDataRole.UserRole + 1, signature)
                item.setSelected(key in selected_paths)
                existing_items[key] = item

            current_item = existing_items.get(current_key)
            if current_item is None and self.library_grid.count():
                current_item = self.library_grid.item(0)
            if current_item is None:
                self.library_grid.setCurrentRow(-1)
            else:
                self.library_grid.setCurrentItem(
                    current_item,
                    QItemSelectionModel.SelectionFlag.NoUpdate,
                )
        finally:
            del blocker
            self.library_grid.setUpdatesEnabled(True)
            self.library_grid.viewport().update()

        self.library_count.setText(
            "{} card{}".format(
                len(entries),
                "" if len(entries) == 1 else "s",
            )
        )
        self._filter_library_grid(self.library_search.text())
        self._show_library_details(self.library_grid.currentItem(), None)

    def _insert_library_item(self, item, path):
        key = (path.name.casefold(), str(path).casefold())
        low = 0
        high = self.library_grid.count()
        while low < high:
            middle = (low + high) // 2
            current = self.library_grid.item(middle)
            current_path = current.data(Qt.ItemDataRole.UserRole)
            current_key = (current.text().casefold(), str(current_path).casefold())
            if current_key < key:
                low = middle + 1
            else:
                high = middle
        self.library_grid.insertItem(low, item)

    def _set_library_item_thumbnail(self, item, thumbnail, has_upscaled):
        if thumbnail is None:
            item.setIcon(QIcon())
            return
        rgba = thumbnail.convert("RGBA")
        qimage = QImage(
            rgba.tobytes("raw", "RGBA"),
            rgba.width,
            rgba.height,
            rgba.width * 4,
            QImage.Format.Format_RGBA8888,
        ).copy()
        pixmap = QPixmap.fromImage(qimage)
        if has_upscaled:
            self._draw_upscaled_badge(pixmap)
        item.setIcon(QIcon(pixmap))

    def _filter_library_grid(self, query):
        if not hasattr(self, "library_grid"):
            return
        query = query.strip().casefold()
        current_item = self.library_grid.currentItem()
        matching_items = []
        for row in range(self.library_grid.count()):
            item = self.library_grid.item(row)
            matches = query in item.text().casefold()
            self.library_grid.setRowHidden(row, not matches)
            if matches:
                matching_items.append(item)
            elif item.isSelected():
                item.setSelected(False)

        if current_item is not None and not current_item.isHidden():
            return
        self.library_grid.clearSelection()
        if matching_items:
            self.library_grid.setCurrentItem(
                matching_items[0],
                QItemSelectionModel.SelectionFlag.ClearAndSelect,
            )
        else:
            self.library_grid.setCurrentRow(-1)

    @staticmethod
    def _draw_upscaled_badge(thumbnail):
        size = 24
        x = thumbnail.width() - size - 5
        y = 5
        painter = QPainter(thumbnail)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(0.7)
        painter.setPen(QPen(QColor("#17111a"), 1))
        painter.setBrush(QColor(PRIMARY_COLOR))
        painter.drawEllipse(x, y, size, size)
        pen = QPen(QColor("#17111a"), 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(x + 6, y + 12, x + 10, y + 16)
        painter.drawLine(x + 10, y + 16, x + 18, y + 8)

    def _selected_library_paths(self):
        paths = []
        for item in sorted(self.library_grid.selectedItems(), key=self.library_grid.row):
            path = item.data(Qt.ItemDataRole.UserRole)
            if path:
                paths.append(Path(path))
        return paths

    def _library_context_menu(self, item):
        if not item.isSelected():
            self.library_grid.setCurrentItem(
                item, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        else:
            self.library_grid.setCurrentItem(
                item, QItemSelectionModel.SelectionFlag.NoUpdate
            )

        value = item.data(Qt.ItemDataRole.UserRole)
        path = Path(value) if value else None
        menu = QMenu(self.library_grid)
        menu.addAction("Add to decklist", self.add_library_to_decklist)
        menu.addAction("Upscale", self.send_library_to_upscaler)
        menu.addAction("Delete", self.delete_selected_library_images)
        open_original = menu.addAction("Open original", self.open_library_original)
        open_upscaled = menu.addAction("Open upscaled", self.open_library_upscaled)
        open_original.setEnabled(bool(path and path.is_file()))
        open_upscaled.setEnabled(
            bool(path and self.card_library.existing_upscaled_path_for(path))
        )
        return menu

    def _show_library_context_menu(self, position):
        item = self.library_grid.itemAt(position)
        if item is None:
            return
        menu = self._library_context_menu(item)
        menu.exec(self.library_grid.viewport().mapToGlobal(position))

    def delete_selected_library_images(self):
        if self._library_refresh_active:
            self.library_status.setText(
                "Wait for the library refresh to finish before deleting images."
            )
            return
        paths = self._selected_library_paths()
        if not paths:
            return
        answer = QMessageBox.question(
            self,
            "Delete selected images",
            f"Permanently delete {len(paths)} selected image(s) and any upscaled "
            "versions? This cannot be undone and may affect projects that use these files.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        deleted = []
        failures = []
        for path in paths:
            try:
                self.card_library.remove_image(path)
            except (OSError, ValueError) as error:
                failures.append("{}: {}".format(path.name, error))
            else:
                deleted.append(path)

        self._refresh_library_grid()
        if failures:
            self.library_status.setText(
                "{} image(s) deleted; {} could not be deleted.".format(
                    len(deleted), len(failures)
                )
            )
            QMessageBox.critical(
                self,
                "Could not delete all selected images",
                "Some images could not be deleted:\n\n{}".format("\n".join(failures)),
            )
        else:
            self.library_status.setText(
                "Deleted {} image(s) and any available upscaled versions.".format(
                    len(deleted)
                )
            )

    def _current_library_path(self):
        item = self.library_grid.currentItem()
        value = item.data(Qt.ItemDataRole.UserRole) if item else None
        return Path(value) if value else None

    def _set_library_preview_paths(self, source_path):
        self._library_preview_paths = [source_path]
        self._library_preview_paths.extend(
            self.card_library.upscaled_paths_for(source_path)
        )
        self._library_preview_index = 0
        self._update_library_preview()

    def _step_library_preview(self, step):
        if len(self._library_preview_paths) < 2:
            return
        self._library_preview_index = (
            self._library_preview_index + step
        ) % len(self._library_preview_paths)
        self._update_library_preview(preserve_zoom=True)

    def _update_library_preview(self, preserve_zoom=False):
        count = len(self._library_preview_paths)
        if not count:
            self.library_preview.set_source_pixmap(QPixmap())
            self.library_preview.setText("Select an image to inspect it")
            self.library_preview_indicator.setText("—")
            self.library_preview_previous.setEnabled(False)
            self.library_preview_next.setEnabled(False)
            return

        path = self._library_preview_paths[self._library_preview_index]
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self.library_preview.set_source_pixmap(QPixmap())
            self.library_preview.setText("Preview unavailable")
            label = path.stem
        else:
            self.library_preview.setText("")
            self.library_preview.set_source_pixmap(
                pixmap,
                preserve_zoom=preserve_zoom,
            )
            if self._library_preview_index == 0:
                label = "Original"
            else:
                try:
                    with Image.open(path) as image:
                        label = image.info.get(UPSCALE_ENGINE_METADATA_KEY, path.stem)
                except OSError:
                    label = path.stem
        self.library_preview_indicator.setText(
            "{} · {} of {}".format(label, self._library_preview_index + 1, count)
        )
        can_navigate = count > 1
        self.library_preview_previous.setEnabled(can_navigate)
        self.library_preview_next.setEnabled(can_navigate)

    def _show_library_details(self, item, _previous_item):
        value = item.data(Qt.ItemDataRole.UserRole) if item else None
        path = Path(value) if value else None
        if path is None:
            self._library_preview_paths = []
            self._library_preview_index = 0
            self._update_library_preview()
            self.library_detail_name.setText("No image selected")
            for field in (
                self.library_detail_category,
                self.library_detail_size,
                self.library_detail_status,
                self.library_detail_model,
                self.library_detail_upscaled_size,
                self.library_detail_original_path,
                self.library_detail_upscaled_path,
            ):
                field.setText("—")
            return

        self._set_library_preview_paths(path)
        self.library_detail_name.setText(path.name)
        try:
            with Image.open(path) as image:
                dimensions = "{} × {}".format(image.width, image.height)
                image_format = image.format or "Unknown"
        except OSError:
            dimensions, image_format = "Unreadable", "Unknown"
        category = self.card_library.category_for_source(path)
        upscaled = self.card_library.contains_upscaled(path)
        upscaled_path = self.card_library.existing_upscaled_path_for(path) if upscaled else None
        upscaled_size = "—"
        if upscaled_path and upscaled_path.is_file():
            try:
                with Image.open(upscaled_path) as image:
                    upscaled_size = "{} × {} px".format(image.width, image.height)
            except OSError:
                upscaled_size = "Unreadable"
        self.library_detail_category.setText(category)
        self.library_detail_size.setText("{} px · {}".format(dimensions, image_format))
        self.library_detail_status.setText("Available" if upscaled else "Not upscaled")
        self.library_detail_model.setText(
            self.card_library.upscale_mode(path) if upscaled else "—"
        )
        self.library_detail_upscaled_size.setText(upscaled_size)
        self.library_detail_original_path.setText(str(path))
        self.library_detail_original_path.setToolTip(str(path))
        self.library_detail_upscaled_path.setText(str(upscaled_path) if upscaled_path else "—")
        self.library_detail_upscaled_path.setToolTip(
            str(upscaled_path) if upscaled_path else ""
        )

    def import_library_images(self):
        paths, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            "Import card images",
            "",
            "Image files (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.gif);;All files (*)",
        )
        if not paths:
            return
        self.add_library_images(paths)

    def add_library_images(self, paths):
        if not paths:
            return
        if self._library_refresh_active:
            self.library_status.setText(
                "Wait for the library refresh to finish before importing images."
            )
            return
        try:
            added = self.card_library.add_manual_images([Path(path) for path in paths])
        except OSError as error:
            QMessageBox.critical(self, "Could not import images", str(error))
            return
        self._refresh_library_grid(added[-1] if added else None)
        self.library_status.setText(
            "{} image(s) added to the library.".format(len(added))
            if added
            else "No supported images were added."
        )

    def choose_library_folder(self):
        if self._library_import_active or self._library_refresh_active:
            return
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose card library folder",
            str(self.card_library.root),
        )
        if not folder:
            return
        library = CardLibrary(Path(folder))
        try:
            library.initialize()
            save_library_root(library.root)
        except OSError as error:
            QMessageBox.critical(self, "Cannot use library folder", str(error))
            return
        self.card_library = library
        self.library_root_label.setText(str(library.root))
        self._library_quantity_by_path.clear()
        self._latest_deck_paths.clear()
        self.send_deck_upscale_button.setEnabled(False)
        self._refresh_library_grid()
        self.library_status.setText("Library folder changed.")

    def open_library_original(self):
        path = self._current_library_path()
        if path:
            self._open_image_in_viewer(path)

    def open_library_upscaled(self):
        path = self._current_library_path()
        if not path:
            return
        output = self.card_library.existing_upscaled_path_for(path)
        if output is not None:
            self._open_image_in_viewer(output)

    def _open_image_in_viewer(self, path):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.critical(self, "Could not open image", str(path))

    def send_library_to_upscaler(self):
        paths = self._selected_library_paths()
        if not paths:
            path = self._current_library_path()
            paths = [path] if path else []
        if not paths:
            return
        self.queue_upscale_paths(paths)
        self.workflow_tabs.setCurrentIndex(1)

    def add_library_to_decklist(self):
        paths = self._selected_library_paths()
        if not paths:
            path = self._current_library_path()
            paths = [path] if path else []
        self._add_paths_to_decklist(paths)

    def send_fetched_deck_to_upscale(self):
        if not self._latest_deck_paths:
            return
        library_paths = []
        outside_library = []
        for path in self._latest_deck_paths:
            try:
                self.card_library.category_for_source(path)
            except ValueError:
                outside_library.append(path)
            else:
                library_paths.append(path)
        if outside_library:
            QMessageBox.information(
                self,
                "Images outside the library",
                "Only card-library originals can be queued. Import these images into the "
                "Library first:\n\n{}".format(
                    "\n".join(path.name for path in outside_library[:8])
                ),
            )
        if library_paths:
            self.queue_upscale_paths(library_paths)
            self.workflow_tabs.setCurrentIndex(1)

    def queue_missing_arranger_upscales(self):
        missing = [
            Path(card.path)
            for card in self.cards
            if not card.upscaled_path or not os.path.isfile(card.upscaled_path)
        ]
        library_paths = []
        outside_library = []
        for path in missing:
            try:
                self.card_library.category_for_source(path)
            except ValueError:
                outside_library.append(path)
            else:
                library_paths.append(path)
        if outside_library:
            QMessageBox.information(
                self,
                "Images outside the library",
                "Only card-library originals can be queued. Import these images into the "
                "Library first:\n\n{}".format(
                    "\n".join(path.name for path in outside_library[:8])
                ),
            )
        if library_paths:
            self.queue_upscale_paths(library_paths)
            self.workflow_tabs.setCurrentIndex(1)
        elif not outside_library:
            QMessageBox.information(
                self, "No missing upscales", "Every arranged card has an available upscale."
            )

    def _add_paths_to_decklist(self, paths):
        if not paths:
            return

        existing = {
            os.path.normcase(os.path.abspath(card.path)) for card in self.cards
        }
        additions = []
        for path in paths:
            normalized = os.path.normcase(os.path.abspath(path))
            if normalized in existing:
                continue
            upscaled_path = self.default_upscaled_path_for(path)
            if upscaled_path is None:
                output = self.card_library.existing_upscaled_path_for(path)
                upscaled_path = str(output) if output is not None else None
            quantity = self._library_quantity_by_path.get(normalized, 1)
            additions.append(Card(str(path), quantity, upscaled_path))

        if additions:
            self.snapshot()
            self.cards.extend(additions)
            self.refresh_cards()
            self.library_status.setText(
                "{} image(s) added to the decklist.".format(len(additions))
            )
        else:
            self.library_status.setText("The selected images are already in the decklist.")

    def _set_decklist_text(self, text):
        if self.library_decklist_editor.toPlainText() == text:
            return
        signals_were_blocked = self.library_decklist_editor.blockSignals(True)
        try:
            self.library_decklist_editor.setPlainText(text)
        finally:
            self.library_decklist_editor.blockSignals(signals_were_blocked)

    def _decklist_editor_changed(self):
        self._update_header_project_state()
        if not self._building:
            self._queue_decklist_sync()

    def _queue_decklist_sync(self):
        self._latest_deck_paths = []
        self.send_deck_upscale_button.setEnabled(False)
        self._decklist_sync_timer.start()

    def _energy_variant_selection_changed(self, _index):
        if self.library_decklist_editor.toPlainText().strip():
            self.sync_decklist_to_arranger()

    def _basic_energy_variant_selection(self):
        return self.energy_variant_combo.currentData()

    def _library_workflow_tab_changed(self, index):
        if index == 0 and self._library_grid_needs_refresh:
            self._refresh_library_grid()

    @staticmethod
    def _merge_decklist_entry(entries, positions, kind, key, value, quantity, line_number):
        if not 1 <= quantity <= MAX_CARD_COPIES:
            raise DeckListError(
                "Line {}: quantity must be between 1 and {}.".format(
                    line_number, MAX_CARD_COPIES
                )
            )
        index = positions.get(key)
        if index is None:
            positions[key] = len(entries)
            entries.append(
                {"kind": kind, "value": value, "quantity": quantity}
            )
            return
        entry = entries[index]
        total = entry["quantity"] + quantity
        if total > MAX_CARD_COPIES:
            raise DeckListError(
                "Line {}: combined quantity for a card exceeds {}.".format(
                    line_number, MAX_CARD_COPIES
                )
            )
        entry["quantity"] = total

    def _parse_arranger_decklist(self, text):
        lines = text.splitlines()
        regular_lines = [
            "" if _LOCAL_DECKLIST_ROW.fullmatch(line.strip()) else line
            for line in lines
        ]
        has_regular_rows = any(
            line.strip()
            and not line.strip().startswith("#")
            and not _DECKLIST_SECTION.fullmatch(line.strip())
            for line in regular_lines
        )
        if has_regular_rows:
            parse_decklist("\n".join(regular_lines))

        entries = []
        positions = {}
        for line_number, raw_line in enumerate(lines, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#") or _DECKLIST_SECTION.fullmatch(line):
                continue
            local_match = _LOCAL_DECKLIST_ROW.fullmatch(line)
            if local_match:
                quantity = int(local_match.group(1))
                try:
                    local_path_text = json.loads(local_match.group(2))
                except json.JSONDecodeError as error:
                    raise DeckListError(
                        "Line {}: local image path must be a JSON-quoted string.".format(
                            line_number
                        )
                    ) from error
                if not isinstance(local_path_text, str):
                    raise DeckListError(
                        "Line {}: local image path must be a string.".format(line_number)
                    )
                local_path = Path(local_path_text).expanduser()
                if not local_path.is_absolute():
                    raise DeckListError(
                        "Line {}: local image path must be absolute.".format(line_number)
                    )
                local_path = Path(os.path.abspath(local_path))
                if (
                    not local_path.is_file()
                    or local_path.suffix.lower() not in SUPPORTED_SUFFIXES
                ):
                    raise DeckListError(
                        "Line {}: local image file was not found or is unsupported.".format(
                            line_number
                        )
                    )
                try:
                    with Image.open(local_path) as image:
                        image.verify()
                except OSError as error:
                    raise DeckListError(
                        "Line {}: local image could not be read: {}".format(
                            line_number, error
                        )
                    ) from error
                key = ("local", os.path.normcase(os.path.abspath(local_path)))
                self._merge_decklist_entry(
                    entries,
                    positions,
                    "local",
                    key,
                    local_path,
                    quantity,
                    line_number,
                )
                continue

            card = parse_decklist(line)[0]
            card = basic_energy_variant(
                card, self._basic_energy_variant_selection()
            )
            key = ("limitless", card.key)
            self._merge_decklist_entry(
                entries,
                positions,
                "limitless",
                key,
                card,
                card.quantity,
                line_number,
            )
        return entries

    def _deck_card_for_path(self, path):
        key = os.path.normcase(os.path.abspath(path))
        card = self._limitless_cards_by_path.get(key)
        if card is not None:
            return basic_energy_variant(
                card, self._basic_energy_variant_selection()
            )
        try:
            if self.card_library.category_for_source(Path(path)) != "Limitless":
                return None
        except ValueError:
            return None
        match = _LIMITLESS_IMAGE_NAME.fullmatch(Path(path).stem)
        if match is None:
            return None
        name = match.group("name").replace("_", " ").strip()
        if not name:
            return None
        card = DeckCard(
            1,
            name,
            match.group("set").upper(),
            str(int(match.group("number"))),
        )
        return basic_energy_variant(
            card, self._basic_energy_variant_selection()
        )

    def _sync_decklist_from_arranger(self):
        if (
            self._building
            or not hasattr(self, "library_decklist_editor")
        ):
            return
        if self._decklist_sync_timer is not None:
            self._decklist_sync_timer.stop()
        if self._library_import_active:
            self._decklist_sync_superseded = True
            self._library_import_cancel.set()
        lines = []
        paths = []
        positions = {}
        quantities = {}
        for card in self.cards:
            path = Path(card.path)
            paths.append(path)
            deck_card = self._deck_card_for_path(path)
            if deck_card is not None:
                key = ("limitless", deck_card.key)
                index = positions.get(key)
                quantity = quantities.get(key, 0) + card.count
                if index is not None:
                    if quantity <= 99:
                        lines[index] = "{} {} {} {}".format(
                            quantity,
                            deck_card.name,
                            deck_card.set_code,
                            deck_card.number,
                        )
                        quantities[key] = quantity
                        continue
                positions[key] = len(lines)
                quantities[key] = quantity
                lines.append(
                    "{} {} {} {}".format(
                        card.count,
                        deck_card.name,
                        deck_card.set_code,
                        deck_card.number,
                    )
                )
            else:
                key = ("local", os.path.normcase(os.path.abspath(path)))
                index = positions.get(key)
                quantity = quantities.get(key, 0) + card.count
                if index is not None:
                    if quantity <= 99:
                        lines[index] = "@local {} {}".format(
                            quantity,
                            json.dumps(os.path.abspath(path)),
                        )
                        quantities[key] = quantity
                        continue
                positions[key] = len(lines)
                quantities[key] = quantity
                lines.append(
                    "@local {} {}".format(
                        card.count,
                        json.dumps(os.path.abspath(path)),
                    )
                )
        self._latest_deck_paths = paths
        self.send_deck_upscale_button.setEnabled(bool(paths))
        self._set_decklist_text("\n".join(lines))

    def _apply_decklist_entries(self, resolved_entries, record_undo=True):
        current_cards = {
            os.path.normcase(os.path.abspath(card.path)): card
            for card in self.cards
        }
        cards = []
        for path, quantity, deck_card in resolved_entries:
            key = os.path.normcase(os.path.abspath(path))
            if deck_card is not None:
                self._limitless_cards_by_path[key] = DeckCard(
                    1, deck_card.name, deck_card.set_code, deck_card.number
                )
            current = current_cards.get(key)
            upscaled_path = (
                current.upscaled_path if current is not None else None
            )
            if upscaled_path is None:
                upscaled_path = self.default_upscaled_path_for(path)
            if upscaled_path is None:
                try:
                    output = self.card_library.existing_upscaled_path_for(path)
                except ValueError:
                    output = None
                upscaled_path = str(output) if output is not None else None
            cards.append(Card(str(path), quantity, upscaled_path))

        if cards != self.cards:
            if record_undo:
                self.snapshot()
            self.cards = cards
            self.page_index = 0
            self.refresh_cards(defer_preview=True)
        else:
            self._sync_decklist_from_arranger()

    def sync_decklist_to_arranger(self, record_undo=None):
        self._decklist_sync_timer.stop()
        if record_undo is None:
            record_undo = not getattr(self, "_loading_project", False)
        if self._library_refresh_active:
            self._decklist_sync_pending = True
            self._decklist_sync_pending_record_undo = record_undo
            return
        if self._library_import_active:
            self._decklist_sync_pending = True
            self._decklist_sync_pending_record_undo = record_undo
            self._decklist_sync_superseded = True
            self._library_import_cancel.set()
            return
        try:
            entries = self._parse_arranger_decklist(
                self.library_decklist_editor.toPlainText()
            )
        except DeckListError as error:
            self.limitless_status.setText(
                "Decklist not synced: {}".format(error)
            )
            return

        if not entries:
            self._latest_deck_paths = []
            self.send_deck_upscale_button.setEnabled(False)
            self._apply_decklist_entries(
                [], record_undo=record_undo
            )
            if not record_undo:
                self._saved_project_data = self.project_data()
            self.limitless_status.setText("Empty decklist; Arrange was cleared.")
            return

        if not any(entry["kind"] == "limitless" for entry in entries):
            resolved = [
                (entry["value"], entry["quantity"], None)
                for entry in entries
            ]
            self._apply_decklist_entries(
                resolved, record_undo=record_undo
            )
            if not record_undo:
                self._saved_project_data = self.project_data()
            self.limitless_status.setText("Arrange synced from the decklist.")
            return

        self._library_import_cancel.clear()
        self._library_import_active = True
        self._decklist_sync_superseded = False
        self._decklist_sync_record_undo = record_undo
        self._latest_deck_paths = []
        self.send_deck_upscale_button.setEnabled(False)
        self.library_decklist_editor.setEnabled(False)
        self.limitless_fetch_button.setEnabled(False)
        self.limitless_cancel_button.setEnabled(True)
        self.settings_library_choose_button.setEnabled(False)
        self.limitless_progress.setVisible(True)
        self.limitless_progress.setMaximum(len(entries))
        self.limitless_progress.setValue(0)
        self.limitless_status.setText("Syncing decklist and fetching missing images…")
        self._library_import_timer.start(50)

        def download():
            resolved = []
            failures = []
            cancelled = False
            library = self.card_library
            for index, entry in enumerate(entries):
                if self._library_import_cancel.is_set():
                    cancelled = True
                    break
                value = entry["value"]
                quantity = entry["quantity"]
                if entry["kind"] == "local":
                    path = value
                    if not path.is_file():
                        failures.append("{}: local image file was not found.".format(path.name))
                        continue
                    deck_card = None
                    name = path.name
                else:
                    deck_card = DeckCard(
                        quantity, value.name, value.set_code, value.number
                    )
                    name = deck_card.display_name
                    try:
                        path = library.add_limitless_card(deck_card)
                    except (CardImageFetchError, OSError, ValueError) as error:
                        failures.append("{}: {}".format(name, error))
                        self._library_import_events.put(
                            ("progress", (index + 1, len(entries), name))
                        )
                        continue
                resolved.append((path, quantity, deck_card))
                self._library_import_events.put(
                    ("progress", (index + 1, len(entries), name))
                )
            if self._library_import_cancel.is_set():
                cancelled = True
            self._library_import_events.put(
                ("finished", (tuple(resolved), tuple(failures), cancelled))
            )

        self._library_import_thread = threading.Thread(target=download, daemon=True)
        self._library_import_thread.start()

    def start_limitless_import(self):
        self.sync_decklist_to_arranger()

    def poll_library_import(self):
        while True:
            try:
                event, value = self._library_import_events.get_nowait()
            except queue.Empty:
                break
            if event == "progress":
                complete, total, name = value
                self.limitless_progress.setMaximum(total)
                self.limitless_progress.setValue(complete)
                self.limitless_status.setText(
                    "Fetching {} of {}: {}".format(complete, total, name)
                )
            elif event == "finished":
                self._library_import_timer.stop()
                self.finish_limitless_import(value)

    def finish_limitless_import(self, payload):
        resolved, failures, cancelled = payload
        self._library_import_active = False
        self.limitless_fetch_button.setEnabled(True)
        self.limitless_cancel_button.setEnabled(False)
        self.settings_library_choose_button.setEnabled(True)
        self.library_decklist_editor.setEnabled(True)
        self.limitless_progress.setVisible(False)
        saved = [(path, quantity) for path, quantity, _deck_card in resolved]
        for path, quantity, deck_card in resolved:
            self._library_quantity_by_path[
                os.path.normcase(os.path.abspath(path))
            ] = quantity
            if deck_card is not None:
                self._limitless_cards_by_path[
                    os.path.normcase(os.path.abspath(path))
                ] = DeckCard(1, deck_card.name, deck_card.set_code, deck_card.number)
        grid_paths = set()
        if hasattr(self, "library_grid") and not self._library_grid_needs_refresh:
            grid_paths = {
                os.path.normcase(
                    os.path.abspath(
                        self.library_grid.item(index).data(Qt.ItemDataRole.UserRole)
                    )
                )
                for index in range(self.library_grid.count())
            }
        grid_needs_refresh = self._library_grid_needs_refresh or any(
            os.path.normcase(os.path.abspath(path)) not in grid_paths
            for path, _quantity in saved
        )
        if grid_needs_refresh:
            if self.workflow_tabs.currentIndex() == 0:
                self._refresh_library_grid(saved[-1][0] if saved else None)
            else:
                self._library_grid_needs_refresh = True
        if self._decklist_sync_superseded:
            self._decklist_sync_superseded = False
            self.limitless_status.setText(
                "Decklist sync superseded; the current arrangement was preserved."
            )
            self._schedule_pending_decklist_sync()
            return
        if failures or cancelled:
            self.limitless_status.setText(
                "Decklist was not synced: {} image(s) fetched; {} failed{}.".format(
                    len(saved),
                    len(failures),
                    " · cancelled" if cancelled else "",
                )
            )
            if failures:
                details = "\n".join(failures[:8])
                if len(failures) > 8:
                    details += "\n…and {} more.".format(len(failures) - 8)
                QMessageBox.warning(self, "Some images could not be fetched", details)
            self._schedule_pending_decklist_sync()
            return

        self._latest_deck_paths = [path for path, _quantity in saved]
        self._apply_decklist_entries(
            resolved, record_undo=self._decklist_sync_record_undo
        )
        if not self._decklist_sync_record_undo:
            self._saved_project_data = self.project_data()
        self.send_deck_upscale_button.setEnabled(bool(self._latest_deck_paths))
        self.limitless_status.setText(
            "Decklist synced to Arrange; {} image(s) ready.".format(len(saved))
        )
        self.library_status.setText(
            "{} image(s) synchronized from the decklist.".format(len(saved))
        )
        self._schedule_pending_decklist_sync()

    def _schedule_pending_decklist_sync(self):
        if not self._decklist_sync_pending:
            return
        self._decklist_sync_pending = False
        record_undo = self._decklist_sync_pending_record_undo
        QTimer.singleShot(
            0, lambda: self.sync_decklist_to_arranger(record_undo=record_undo)
        )

    def cancel_limitless_import(self):
        if not self._library_import_active:
            return
        self._library_import_cancel.set()
        self.limitless_cancel_button.setEnabled(False)
        self.limitless_status.setText("Cancelling after the current card image…")

    def _stop_library_workflow(self):
        self._library_import_cancel.set()
        if self._library_import_timer is not None:
            self._library_import_timer.stop()
        if self._library_refresh_timer is not None:
            self._library_refresh_timer.stop()
        if self._decklist_sync_timer is not None:
            self._decklist_sync_timer.stop()
