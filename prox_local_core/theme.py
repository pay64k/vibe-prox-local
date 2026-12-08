from PySide6.QtGui import QColor, QPalette


PRIMARY_COLOR = "#ef65c2"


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
                color: {accent_text}; background: {accent};
                border-radius: 9px; font-size: 12pt; font-weight: 800;
                padding: 9px 11px;
            }}
            QLabel#Brand {{ background: transparent; font-size: 13pt; font-weight: 750; }}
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
                color: {text}; background: {soft}; border: 1px solid {line};
                border-radius: 7px; padding: 8px 12px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {line}; }}
            QPushButton:pressed {{ background: {accent}; color: {accent_text}; }}
            QPushButton#PrimaryButton {{
                color: #17111a; background: {primary}; border: 0;
                padding: 9px 14px; font-weight: 750;
            }}
            QPushButton#PrimaryButton:hover {{ background: {primary_hover}; }}
            QPushButton#AccentButton {{
                color: {accent_text}; background: {accent}; border: 0;
            }}
            QPushButton#AccentButton:hover {{ background: {accent_hover}; }}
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
            QTabBar#WorkflowTabBar {{ background: transparent; }}
            QTabBar#WorkflowTabBar::tab {{
                color: {text}; background: #3b2b3a; border: 1px solid #60435a;
                border-radius: 7px; padding: 6px 10px; margin: 0 3px 0 0;
            }}
            QTabBar#WorkflowTabBar::tab:hover {{ background: #53374e; }}
            QTabBar#WorkflowTabBar::tab:selected {{
                color: #17111a; background: {primary}; border-color: {primary};
                font-weight: 700;
            }}
            QTabBar#WorkflowTabBar::tab:selected:hover {{
                background: {primary_hover}; border-color: {primary_hover};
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
            QMenu::item:selected {{ color: {text}; background: {panel}; }}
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
