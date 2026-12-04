import os
import queue
import threading
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QItemSelectionModel, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
    QAbstractItemView,
)

from .config import Card
from .preview import ZoomPanMixin
from .splitters import RoundedSplitter
from .theme import PRIMARY_COLOR
from .upscaler.card_library import (
    LIBRARY_CATEGORIES,
    CardLibrary,
    load_library_root,
    save_library_root,
)
from .upscaler.decklist import DeckCard, DeckListError, parse_decklist
from .upscaler.image_engine import SUPPORTED_SUFFIXES, UPSCALE_ENGINE_METADATA_KEY
from .upscaler.limitless_import import CardImageFetchError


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

    def set_source_pixmap(self, pixmap):
        self._source_pixmap = pixmap
        self._zoom_has_content = not pixmap.isNull()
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
        image_rect = self._zoom_rect(
            self._source_pixmap.size(), self.contentsRect(), True
        )
        painter.drawPixmap(image_rect, self._display_pixmap, self._display_pixmap.rect())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            image_rect = self._zoom_rect(
                self._source_pixmap.size(), self.contentsRect(), True
            )
            if self._begin_pan(event.position().toPoint(), image_rect):
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._move_pan(
            event.position(),
            self._source_pixmap.size(),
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

    def _zoom_changed(self):
        self._update_zoom_cursor()
        self._update_scaled_pixmap()

    def _update_scaled_pixmap(self):
        if self._source_pixmap.isNull():
            self._display_pixmap = QPixmap()
            self.update()
            return
        image_rect = self._zoom_rect(
            self._source_pixmap.size(), self.contentsRect(), True
        )
        if image_rect.isEmpty():
            self._display_pixmap = QPixmap()
            return
        self._display_pixmap = self._source_pixmap.scaled(
            image_rect.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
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

    def _build_library_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 14, 0, 0)
        title = QLabel("Card library", objectName="SectionTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.library_count = QLabel("0 images", objectName="Eyebrow")
        header.addWidget(self.library_count)
        layout.addLayout(header)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        self.library_search = QLineEdit(objectName="LibrarySearch")
        self.library_search.setPlaceholderText("Search cards...")
        self.library_search.setClearButtonEnabled(True)
        self.library_search.setMinimumWidth(180)
        self.library_search.setMaximumWidth(280)
        self.library_search.textChanged.connect(self._filter_library_grid)
        actions.addWidget(self.library_search, 1)
        for text, callback in (
            ("Import local images", self.import_library_images),
            ("Import Limitless decklist", self.open_limitless_import),
            ("Choose library folder", self.choose_library_folder),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            actions.addWidget(button)
        self.send_deck_button = QPushButton("Send fetched deck to arranger")
        self.send_deck_button.setEnabled(False)
        self.send_deck_button.clicked.connect(self.send_fetched_deck_to_arranger)
        actions.addWidget(self.send_deck_button)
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
        self.library_grid.currentItemChanged.connect(self._show_library_details)
        self.library_grid.itemSelectionChanged.connect(
            self._update_library_delete_button
        )
        splitter.addWidget(self.library_grid)

        details = QFrame(objectName="Sidebar")
        detail_layout = QVBoxLayout(details)
        detail_layout.setContentsMargins(18, 10, 10, 10)
        detail_layout.setSpacing(10)

        self.library_preview_splitter = RoundedSplitter(
            Qt.Orientation.Vertical, details
        )
        self.library_preview_splitter.setChildrenCollapsible(False)
        self.library_preview = ResizableImagePreview("Select an image to inspect it")
        self.library_preview.setMinimumSize(220, 180)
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
        self.library_preview_previous = QPushButton("←")
        self.library_preview_previous.setToolTip("Show previous image")
        self.library_preview_previous.setAccessibleName("Previous library preview")
        self.library_preview_previous.setEnabled(False)
        self.library_preview_previous.clicked.connect(
            lambda: self._step_library_preview(-1)
        )
        preview_navigation.addWidget(self.library_preview_previous)
        self.library_preview_indicator = QLabel("Original")
        self.library_preview_indicator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_navigation.addWidget(self.library_preview_indicator, 1)
        self.library_preview_next = QPushButton("→")
        self.library_preview_next.setToolTip("Show next image")
        self.library_preview_next.setAccessibleName("Next library preview")
        self.library_preview_next.setEnabled(False)
        self.library_preview_next.clicked.connect(
            lambda: self._step_library_preview(1)
        )
        preview_navigation.addWidget(self.library_preview_next)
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

        self.library_open_original = QPushButton("Open original")
        self.library_open_original.clicked.connect(self.open_library_original)
        self.library_open_upscaled = QPushButton("Open upscaled")
        self.library_open_upscaled.clicked.connect(self.open_library_upscaled)

        transfer = QHBoxLayout()
        self.library_send_upscaler = QPushButton("Send to upscaler")
        self.library_send_upscaler.setObjectName("AccentButton")
        self.library_send_upscaler.clicked.connect(self.send_library_to_upscaler)
        self.library_send_arranger = QPushButton("Send to arranger")
        self.library_send_arranger.setObjectName("PrimaryButton")
        self.library_send_arranger.clicked.connect(self.send_library_to_arranger)
        transfer.addWidget(self.library_send_upscaler)
        transfer.addWidget(self.library_send_arranger)
        details_scroll = QScrollArea()
        details_scroll.setObjectName("LibraryDetailsScroll")
        details_scroll.setWidgetResizable(True)
        details_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        details_scroll.setMinimumHeight(120)
        details_scroll.setWidget(details_content)
        self.library_preview_splitter.addWidget(details_scroll)
        self.library_preview_splitter.setStretchFactor(0, 3)
        self.library_preview_splitter.setStretchFactor(1, 2)
        self.library_preview_splitter.setSizes([380, 240])
        detail_layout.addWidget(self.library_preview_splitter, 1)
        detail_layout.addWidget(self.library_open_original)
        detail_layout.addWidget(self.library_open_upscaled)
        detail_layout.addLayout(transfer)
        self.library_delete_button = QPushButton("Delete selected")
        self.library_delete_button.setEnabled(False)
        self.library_delete_button.clicked.connect(self.delete_selected_library_images)
        detail_layout.addWidget(self.library_delete_button)
        splitter.addWidget(details)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([650, 360])
        layout.addWidget(splitter, 1)

        self.library_status = self._status_label(
            "Import images or paste a Limitless-format decklist.", "Library"
        )
        status_layout = QHBoxLayout()
        status_layout.setContentsMargins(0, 0, 0, 12)
        status_layout.addWidget(self.library_status)
        layout.addLayout(status_layout)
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
            self.library_grid.addItem(item)
            if select_path and os.path.normcase(str(path)) == os.path.normcase(str(select_path)):
                selected_row = row
        self.library_count.setText(
            "{} image{}".format(len(paths), "" if len(paths) == 1 else "s")
        )
        if selected_row is not None:
            self.library_grid.setCurrentRow(selected_row)
        elif paths and self.library_grid.currentRow() < 0:
            self.library_grid.setCurrentRow(0)
        elif not paths:
            self._show_library_details(None, None)
        self._filter_library_grid(self.library_search.text())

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

    def _update_library_delete_button(self):
        self.library_delete_button.setEnabled(bool(self.library_grid.selectedItems()))

    def delete_selected_library_images(self):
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
        self._update_library_preview()

    def _update_library_preview(self):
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
            self.library_preview.set_source_pixmap(pixmap)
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
            self.library_open_original.setEnabled(False)
            self.library_open_upscaled.setEnabled(False)
            self.library_send_upscaler.setEnabled(False)
            self.library_send_arranger.setEnabled(False)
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
        self.library_open_original.setEnabled(path.is_file())
        self.library_open_upscaled.setEnabled(upscaled)
        self.library_send_upscaler.setEnabled(True)
        self.library_send_arranger.setEnabled(True)

    def import_library_images(self):
        paths, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            "Import card images",
            "",
            "Image files (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.gif);;All files (*)",
        )
        if not paths:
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
        self._library_quantity_by_path.clear()
        self._latest_deck_paths.clear()
        self.send_deck_button.setEnabled(False)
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

    def send_library_to_arranger(self):
        paths = self._selected_library_paths()
        if not paths:
            path = self._current_library_path()
            paths = [path] if path else []
        self._send_paths_to_arranger(paths)

    def send_fetched_deck_to_arranger(self):
        self._send_paths_to_arranger(self._latest_deck_paths)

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

    def _send_paths_to_arranger(self, paths):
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
            output = self.card_library.existing_upscaled_path_for(path)
            upscaled_path = str(output) if output is not None else None
            quantity = self._library_quantity_by_path.get(normalized, 1)
            additions.append(Card(str(path), quantity, upscaled_path))

        if additions:
            self.snapshot()
            self.cards.extend(additions)
            self.refresh_cards()
            self.workflow_tabs.setCurrentIndex(2)
            self.library_status.setText(
                "{} image(s) sent to arranger.".format(len(additions))
            )
        else:
            self.library_status.setText("The selected images are already in the arranger.")

    def open_limitless_import(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Import Limitless decklist")
        dialog.resize(640, 560)
        dialog.setMinimumSize(520, 440)
        dialog.setModal(True)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Paste Limitless-format card rows. The list is parsed locally."))
        editor = QPlainTextEdit()
        editor.setPlaceholderText("4 Duskull PRE 35\n2 Ultra Ball MEG 131")
        layout.addWidget(editor, 1)
        progress = QProgressBar()
        progress.setVisible(False)
        layout.addWidget(progress)
        status = self._status_label(
            "Downloaded originals are added to the library; upscaling is a separate step.",
            "Library",
        )
        status.setWordWrap(True)
        layout.addWidget(status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close_button = QPushButton("Close")
        fetch_button = QPushButton("Fetch card images")
        fetch_button.setObjectName("AccentButton")
        buttons.addWidget(close_button)
        buttons.addWidget(fetch_button)
        layout.addLayout(buttons)
        cancel_event = threading.Event()
        self._library_import_cancel = cancel_event
        events = queue.Queue()
        state = {"active": False}
        timer = QTimer(dialog)

        def finish_import(payload):
            saved, failures, cancelled = payload
            state["active"] = False
            fetch_button.setEnabled(True)
            close_button.setEnabled(True)
            close_button.setText("Close")
            progress.setVisible(False)
            for path, quantity in saved:
                self._library_quantity_by_path[
                    os.path.normcase(os.path.abspath(path))
                ] = quantity
            self._refresh_library_grid(saved[-1][0] if saved else None)
            self._latest_deck_paths = [path for path, _quantity in saved]
            self.send_deck_button.setEnabled(bool(self._latest_deck_paths))
            status.setText(
                "Fetched {} image(s); {} failed{}.".format(
                    len(saved),
                    len(failures),
                    " · cancelled" if cancelled else "",
                )
            )
            if failures:
                details = "\n".join(failures[:8])
                if len(failures) > 8:
                    details += "\n…and {} more.".format(len(failures) - 8)
                QMessageBox.warning(dialog, "Some images could not be fetched", details)
            self.library_status.setText(
                "{} Limitless original(s) added to the library.".format(len(saved))
            )

        def poll_import():
            while True:
                try:
                    event, value = events.get_nowait()
                except queue.Empty:
                    break
                if event == "progress":
                    complete, total, name = value
                    progress.setMaximum(total)
                    progress.setValue(complete)
                    status.setText("Fetching {} of {}: {}".format(complete, total, name))
                elif event == "finished":
                    timer.stop()
                    finish_import(value)

        def start_import():
            if state["active"]:
                return
            try:
                cards = parse_decklist(editor.toPlainText())
            except DeckListError as error:
                QMessageBox.critical(dialog, "Invalid decklist", str(error))
                return
            cancel_event.clear()
            state["active"] = True
            fetch_button.setEnabled(False)
            close_button.setText("Cancel download")
            progress.setVisible(True)
            progress.setMaximum(len(cards))
            progress.setValue(0)
            status.setText("Fetching full-size card images…")
            timer.start(50)

            def download():
                saved = []
                failures = []
                cancelled = False
                originals = self.card_library.root / "Limitless" / "originals"
                try:
                    originals.mkdir(parents=True, exist_ok=True)
                    for index, card in enumerate(cards):
                        if cancel_event.is_set():
                            cancelled = True
                            break
                        try:
                            path = self.card_library.add_limitless_card(card)
                            saved.append((path, card.quantity))
                        except (CardImageFetchError, OSError, ValueError) as error:
                            failures.append("{}: {}".format(card.display_name, error))
                        events.put(("progress", (index + 1, len(cards), card.display_name)))
                except OSError as error:
                    failures.append(str(error))
                if cancel_event.is_set():
                    cancelled = True
                events.put(("finished", (tuple(saved), tuple(failures), cancelled)))

            self._library_import_thread = threading.Thread(target=download, daemon=True)
            self._library_import_thread.start()

        def cancel_or_close():
            if state["active"]:
                cancel_event.set()
                status.setText("Cancelling after the current card image…")
                return
            dialog.reject()

        fetch_button.clicked.connect(start_import)
        close_button.clicked.connect(cancel_or_close)
        dialog.rejected.connect(lambda: cancel_event.set())
        timer.timeout.connect(poll_import)
        dialog.exec()

    def _stop_library_workflow(self):
        self._library_import_cancel.set()
