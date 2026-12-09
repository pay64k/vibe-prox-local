from PySide6.QtCore import (
    QAbstractAnimation,
    QEvent,
    QEasingCurve,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QPointF,
    QObject,
)
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QPushButton


PRIMARY_COLOR = "#ef65c2"


class ButtonHoverAnimation(QObject):
    def __init__(self, button):
        super().__init__(button)
        self.button = button
        self.shadow = QGraphicsDropShadowEffect(button)
        self.shadow.setBlurRadius(0)
        self.shadow.setOffset(QPointF(0, 0))
        self.shadow.setColor(QColor(0, 0, 0, 0))
        button.setGraphicsEffect(self.shadow)

        self.animation = QParallelAnimationGroup(self)
        self._add_animation(b"blurRadius", 0.0, 20.0)
        self._add_animation(b"offset", QPointF(0, 0), QPointF(3, 6))
        self._add_animation(b"color", QColor(0, 0, 0, 0), QColor(0, 0, 0, 180))
        button.installEventFilter(self)

    def _add_animation(self, property_name, start_value, end_value):
        animation = QPropertyAnimation(self.shadow, property_name, self.animation)
        animation.setDuration(240)
        animation.setStartValue(start_value)
        animation.setEndValue(end_value)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.animation.addAnimation(animation)

    def eventFilter(self, watched, event):
        if watched is self.button:
            if event.type() == QEvent.Type.Enter:
                self.animation.setDirection(QAbstractAnimation.Direction.Forward)
                self.animation.start()
            elif event.type() == QEvent.Type.Leave:
                self.animation.setDirection(QAbstractAnimation.Direction.Backward)
                self.animation.start()
        return False


class ThemeMixin:
    def apply_theme(self):
        colors = {
            "background": "#11151b",
            "header": "#191f28",
            "surface": "#1b222c",
            "panel": "#202833",
            "soft": "#293341",
            "line": "#354151",
            "text": "#e9edf4",
            "muted": "#9aa7b8",
            "accent": "#8b83ff",
            "accent_hover": "#a39dff",
            "accent_text": "#10131b",
            "primary": PRIMARY_COLOR,
            "primary_hover": "#ff83d2",
            "canvas": "#12171e",
        }
        self.colors = colors
        self.setStyleSheet(
            """
            QWidget {{
                color: {text};
                background: {background};
                font-family: "Segoe UI";
                font-size: 9pt;
                selection-background-color: transparent;
                selection-color: {text};
            }}
            QLabel {{ background: transparent; }}
            QCheckBox, QRadioButton {{ background: transparent; }}
            QMainWindow {{ background: {background}; }}
            QFrame#Sidebar, QFrame#PreviewPanel, QFrame#AppHeader, QFrame#ConsolePanel {{
                background: {surface};
                border: 1px solid {line};
                border-radius: 12px;
            }}
            QFrame#Panel {{ background: {panel}; border-radius: 9px; }}
            QWidget#ProjectControls {{
                background: {surface};
                border-radius: 8px;
            }}
            QWidget#ExportTintSliders {{ background: {surface}; }}
            QFrame#LibraryDetails {{ background: transparent; border: 0; }}
            QLabel#BrandMark {{
                background: transparent; padding: 0;
            }}
            QLabel#Brand {{ background: transparent; font-size: 13pt; font-weight: 750; }}
            QWidget#HeaderUtilities {{ background: transparent; }}
            QLabel#HeaderProjectName {{ color: {text}; font-weight: 700; }}
            QLabel#ProjectDirtyIndicator {{
                color: {primary_hover}; font-size: 8pt; font-weight: 700;
            }}
            QLabel#Eyebrow {{
                color: {muted}; background: transparent; font-size: 8pt; font-weight: 700;
                letter-spacing: 1px;
            }}
            QLabel#SectionTitle {{ background: transparent; font-size: 14pt; font-weight: 700; }}
            QLabel#Status {{
                color: {muted}; background: transparent; border-radius: 8px;
                padding: 8px 11px; font-size: 8pt; font-weight: 700;
            }}
            QLabel#PageBadge {{
                color: {accent}; background: transparent; border-radius: 8px;
                padding: 7px 10px; font-size: 9pt; font-weight: 700;
            }}
            QWidget#ImagePreview {{
                color: {muted}; background: {canvas};
                border: 1px solid {line}; border-radius: 8px;
            }}
            QPushButton {{
                color: {text}; background: {soft};
                border-top: 1px solid #3b4858;
                border-left: 1px solid #3b4858;
                border-right: 1px solid #171e27;
                border-bottom: 1px solid #171e27;
                border-radius: 11px; padding: 8px 12px; font-weight: 600;
            }}
            QPushButton:hover {{
                background: {line};
                border-top-color: #4b596a; border-left-color: #4b596a;
                border-right-color: #202833; border-bottom-color: #202833;
            }}
            QPushButton:pressed {{
                color: {accent_text};
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #b5afff, stop: 0.48 {accent}, stop: 1 #5e57b8
                );
                border-top-color: #615bb6; border-left-color: #615bb6;
                border-right-color: #b5afff; border-bottom-color: #b5afff;
            }}
            QPushButton#PrimaryButton {{
                color: #17111a;
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #ff9bdd, stop: 0.48 {primary}, stop: 1 #d84ca8
                );
                border-top: 1px solid #ffa7df; border-left: 1px solid #ffa7df;
                border-right: 1px solid #ad3f86; border-bottom: 1px solid #ad3f86;
                padding: 9px 14px; font-weight: 750;
            }}
            QPushButton#PrimaryButton:hover {{
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #ffc1e9, stop: 0.48 {primary_hover}, stop: 1 #e55caf
                );
                border-top-color: #ffd0ed; border-left-color: #ffd0ed;
                border-right-color: #c14a95; border-bottom-color: #c14a95;
            }}
            QPushButton#PrimaryButton:pressed {{
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #ff9bdd, stop: 0.48 {primary}, stop: 1 #d84ca8
                );
                border-top-color: #ad3f86; border-left-color: #ad3f86;
                border-right-color: #ffa7df; border-bottom-color: #ffa7df;
            }}
            QPushButton#AccentButton {{
                color: {accent_text};
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #b5afff, stop: 0.48 {accent}, stop: 1 #5e57b8
                );
                border-top: 1px solid #b5afff; border-left: 1px solid #b5afff;
                border-right: 1px solid #5e57b8; border-bottom: 1px solid #5e57b8;
            }}
            QPushButton#AccentButton:hover {{
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #d3ceff, stop: 0.48 {accent_hover}, stop: 1 #7169ce
                );
                border-top-color: #d3ceff; border-left-color: #d3ceff;
                border-right-color: #7169ce; border-bottom-color: #7169ce;
            }}
            QPushButton#AccentButton:pressed {{
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #b5afff, stop: 0.48 {accent}, stop: 1 #5e57b8
                );
                border-top-color: #5e57b8; border-left-color: #5e57b8;
                border-right-color: #c5c1ff; border-bottom-color: #c5c1ff;
            }}
            QPushButton#LibraryPreviewArrowButton {{ font-weight: 800; }}
            QTabWidget::pane {{
                border: 0; border-radius: 8px; top: 0;
                background: {panel};
            }}
            QTabWidget#ArrangeNotebook::pane,
            QWidget#ArrangeCardsTab, QWidget#ArrangePageTab, QWidget#ArrangeFinishTab {{
                background: {surface};
            }}
            QScrollArea#ArrangePageScroll, QWidget#ArrangePageContent,
            QScrollArea#ArrangeFinishScroll, QWidget#ArrangeFinishContent {{
                background: {surface};
            }}
            QTabWidget, QTabBar {{
                background: {surface}; border: 0;
            }}
            QTabBar::tab {{
                color: {muted}; background: {soft}; border: 0;
                padding: 8px 9px; margin: 0 1px 0 0;
                border-top-left-radius: 7px; border-top-right-radius: 7px;
            }}
            QTabBar::tab:selected {{
                color: {text}; background: {panel}; font-weight: 700;
                border: 0;
            }}
            QTabBar#WorkflowTabBar {{
                background: transparent; padding: 3px 0;
            }}
            QTabBar#WorkflowTabBar::tab {{
                color: {muted};
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #1c242e, stop: 1 #131820
                );
                border-top: 1px solid #11161d;
                border-left: 1px solid #11161d;
                border-right: 1px solid #303a47;
                border-bottom: 1px solid #303a47;
                border-radius: 13px; padding: 7px 13px;
                margin: 4px 4px 1px 0;
            }}
            QTabBar#WorkflowTabBar::tab:hover {{
                color: {text};
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #242e3a, stop: 1 #171e27
                );
            }}
            QTabBar#WorkflowTabBar::tab:selected {{
                color: #17111a;
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #ff9bdd, stop: 0.48 {primary}, stop: 1 #d84ca8
                );
                border-top: 1px solid #ffc0e8;
                border-left: 1px solid #ffc0e8;
                border-right: 1px solid #a93c82;
                border-bottom: 1px solid #a93c82;
                font-weight: 700; margin: 1px 4px 4px 0;
            }}
            QTabBar#WorkflowTabBar::tab:selected:hover {{
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 #ffc1e9, stop: 0.48 {primary_hover}, stop: 1 #e55caf
                );
                border-top-color: #ffe0f4; border-left-color: #ffe0f4;
            }}
            QLineEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
                color: {text}; background: {panel}; border: 1px solid {line};
                border-radius: 6px; padding: 7px 8px;
                selection-background-color: transparent; selection-color: {text};
            }}
            QLineEdit, QTextEdit, QPlainTextEdit {{
                selection-background-color: {accent}; selection-color: {accent_text};
            }}
            QPlainTextEdit#LimitlessDecklist {{
                color: {text}; background: {panel}; border: 1px solid {line};
                border-radius: 6px; padding: 7px 8px;
            }}
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
                border: 1px solid {accent};
            }}
            QComboBox QAbstractItemView {{
                color: {text}; background: {panel};
                selection-background-color: transparent; selection-color: {text};
            }}
            QTableWidget {{
                background: {panel}; alternate-background-color: {soft};
                border: 1px solid {line}; border-radius: 7px; gridline-color: {line};
                selection-background-color: transparent; selection-color: {text};
            }}
            QPlainTextEdit#ConsoleLog {{
                color: {muted}; background: {canvas}; border: 1px solid {line};
                border-radius: 7px; padding: 5px;
                font-family: Consolas, "Cascadia Mono", monospace; font-size: 8pt;
            }}
            QListWidget {{
                background: {panel}; border: 1px solid {line}; border-radius: 7px;
                selection-background-color: transparent; selection-color: {text};
            }}
            QListWidget::item {{
                background: transparent; border: 1px solid transparent;
                border-radius: 8px; padding: 5px; margin: 3px;
            }}
            QListWidget::item:hover {{ background: {soft}; }}
            QListWidget::item:selected {{
                background: {surface}; border: 1px solid {accent};
            }}
            QHeaderView::section {{
                color: {muted}; background: {soft}; border: 0;
                border-bottom: 1px solid {line}; padding: 7px; font-weight: 700;
            }}
            QProgressBar {{
                background: {soft}; border: 0; border-radius: 5px;
                text-align: center; min-height: 10px;
            }}
            QProgressBar::chunk {{ background: {accent}; border-radius: 5px; }}
            QSlider::groove:horizontal {{
                background: {soft}; height: 6px; border-radius: 3px;
            }}
            QSlider#ExportTintSlider::groove:horizontal {{
                background: {canvas}; height: 6px; border-radius: 3px;
            }}
            QSlider#ExportTintSlider {{ background: transparent; }}
            QSlider::handle:horizontal {{
                background: {accent}; border: 0; width: 14px; margin: -5px 0;
                border-radius: 7px;
            }}
            QSplitter::handle {{ background: transparent; }}
            QSplitter::handle:horizontal {{ width: 14px; }}
            QSplitter::handle:vertical {{ height: 14px; }}
            QMenu {{
                color: {text}; background: {panel}; border: 1px solid {line};
                padding: 5px; border-radius: 7px;
            }}
            QMenu::item {{ padding: 7px 24px; border-radius: 4px; }}
            QMenu::item:selected {{
                color: {accent_text}; background: {accent};
            }}
            QScrollBar:vertical {{
                background: transparent; width: 10px; margin: 2px;
            }}
            QScrollBar::handle:vertical {{
                background: {line}; border-radius: 5px; min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
            """.format(**colors)
        )
        self._button_hover_animations = [
            ButtonHoverAnimation(button) for button in self.findChildren(QPushButton)
        ]
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(colors["background"]))
        palette.setColor(QPalette.ColorRole.Base, QColor(colors["panel"]))
        palette.setColor(QPalette.ColorRole.Button, QColor(colors["soft"]))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(colors["text"]))
        palette.setColor(QPalette.ColorRole.Text, QColor(colors["text"]))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(colors["text"]))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(0, 0, 0, 0))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor(colors["text"]))
        palette.setColor(QPalette.ColorGroup.Inactive, QPalette.ColorRole.Highlight, QColor(0, 0, 0, 0))
        palette.setColor(QPalette.ColorGroup.Inactive, QPalette.ColorRole.HighlightedText, QColor(colors["text"]))
        self.setPalette(palette)
        self.canvas.set_background(colors["canvas"])
        self.export_canvas.set_background(colors["canvas"])
