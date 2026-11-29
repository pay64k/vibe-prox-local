from PIL import Image, ImageOps
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget


class ImageCropWidget(QWidget):
    def __init__(self, preview, parent=None):
        super().__init__(parent)
        self.preview = preview
        self.selection = None
        self.start = None
        self.setFixedSize(preview.width(), preview.height())
        self.setCursor(Qt.CursorShape.CrossCursor)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.preview)
        if self.selection:
            painter.setPen(QPen(QColor("#ff4f72"), 2))
            painter.setBrush(QColor(255, 79, 114, 35))
            painter.drawRect(self.selection.normalized())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.start = event.position()
            self.selection = QRectF(self.start, self.start)
            self.update()

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.selection = QRectF(self.start, event.position()).normalized()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.start is not None:
            self.selection = QRectF(self.start, event.position()).normalized()
            self.start = None
            self.update()


class CropDialog(QDialog):
    def __init__(self, parent, card):
        super().__init__(parent)
        self.setWindowTitle("Crop card image")
        self.setModal(True)
        self.card = card
        self.result = card.crop
        with Image.open(card.path) as source:
            self.original = ImageOps.exif_transpose(source).convert("RGB")
        self.preview = self.original.copy()
        self.preview.thumbnail((700, 600), Image.Resampling.LANCZOS)
        self.scale_x = self.original.width / self.preview.width
        self.scale_y = self.original.height / self.preview.height
        image = QImage(
            self.preview.tobytes("raw", "RGB"),
            self.preview.width,
            self.preview.height,
            self.preview.width * 3,
            QImage.Format.Format_RGB888,
        ).copy()
        self.canvas = ImageCropWidget(QPixmap.fromImage(image))
        layout = QVBoxLayout(self)
        layout.addWidget(self.canvas, 0, Qt.AlignmentFlag.AlignCenter)
        buttons = QHBoxLayout()
        reset = QPushButton("Reset crop")
        reset.clicked.connect(self.reset)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        apply = QPushButton("Apply crop")
        apply.setObjectName("PrimaryButton")
        apply.clicked.connect(self.apply)
        buttons.addWidget(reset)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(apply)
        layout.addLayout(buttons)
        self.resize(min(740, self.preview.width + 40), min(680, self.preview.height + 70))

    def reset(self):
        self.result = None
        self.accept()

    def apply(self):
        selection = self.canvas.selection
        if selection and (selection.width() < 5 or selection.height() < 5):
            QMessageBox.warning(self, "Crop area too small", "Drag a larger crop area.")
            return
        if selection:
            left = max(0.0, min(self.preview.width, selection.left()))
            right = max(0.0, min(self.preview.width, selection.right()))
            top = max(0.0, min(self.preview.height, selection.top()))
            bottom = max(0.0, min(self.preview.height, selection.bottom()))
            self.result = (
                min(1.0, left * self.scale_x / self.original.width),
                min(1.0, top * self.scale_y / self.original.height),
                min(1.0, right * self.scale_x / self.original.width),
                min(1.0, bottom * self.scale_y / self.original.height),
            )
        self.accept()
