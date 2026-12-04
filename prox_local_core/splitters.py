from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSplitter, QSplitterHandle


class RoundedSplitterHandle(QSplitterHandle):
    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self._hovered = False
        self.setMouseTracking(True)

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#8b83ff" if self._hovered else "#354151"))
        if self.orientation() == Qt.Orientation.Horizontal:
            width = 6
            height = min(52, max(12, self.height() - 16))
            rect = QRectF(
                (self.width() - width) / 2,
                (self.height() - height) / 2,
                width,
                height,
            )
        else:
            width = min(52, max(12, self.width() - 16))
            height = 6
            rect = QRectF(
                (self.width() - width) / 2,
                (self.height() - height) / 2,
                width,
                height,
            )
        painter.drawRoundedRect(rect, 3, 3)


class RoundedSplitter(QSplitter):
    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setHandleWidth(14)
        self.setChildrenCollapsible(True)

    def createHandle(self):
        return RoundedSplitterHandle(self.orientation(), self)
