class ThemeMixin:
    def apply_theme(self):
        dark = bool(self.settings.get("dark_mode"))
        colors = {
            "background": "#11151b" if dark else "#f2f4f8",
            "header": "#191f28" if dark else "#ffffff",
            "surface": "#1b222c" if dark else "#ffffff",
            "panel": "#202833" if dark else "#f9fafc",
            "soft": "#293341" if dark else "#edf0f5",
            "line": "#354151" if dark else "#dce2eb",
            "text": "#e9edf4" if dark else "#202938",
            "muted": "#9aa7b8" if dark else "#718096",
            "accent": "#8b83ff",
            "accent_hover": "#a39dff",
            "accent_text": "#10131b",
            "primary": "#ef65c2",
            "primary_hover": "#ff83d2",
            "canvas": "#12171e" if dark else "#dfe5ec",
        }
        self.colors = colors
        self.setStyleSheet(
            """
            QWidget {{
                color: {text};
                background: {background};
                font-family: "Segoe UI";
                font-size: 9pt;
            }}
            QMainWindow {{ background: {background}; }}
            QFrame#Header {{ background: {header}; border-bottom: 1px solid {line}; }}
            QFrame#Sidebar, QFrame#PreviewPanel {{
                background: {surface};
                border: 1px solid {line};
                border-radius: 12px;
            }}
            QFrame#Panel {{ background: {panel}; border-radius: 9px; }}
            QLabel#BrandMark {{
                color: {accent_text}; background: {accent};
                border-radius: 9px; font-size: 12pt; font-weight: 800;
                padding: 9px 11px;
            }}
            QLabel#Brand {{ font-size: 13pt; font-weight: 750; }}
            QLabel#Eyebrow {{
                color: {muted}; font-size: 8pt; font-weight: 700;
                letter-spacing: 1px;
            }}
            QLabel#SectionTitle {{ font-size: 14pt; font-weight: 700; }}
            QLabel#Status {{
                color: {muted}; background: {soft}; border-radius: 8px;
                padding: 8px 11px; font-size: 8pt; font-weight: 700;
            }}
            QLabel#PageBadge {{
                color: {accent}; background: {soft}; border-radius: 8px;
                padding: 7px 10px; font-size: 9pt; font-weight: 700;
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
                border: 1px solid {line}; border-radius: 8px; top: -1px;
                background: {panel};
            }}
            QTabBar::tab {{
                color: {muted}; background: {soft}; border: 0;
                padding: 9px 15px; margin-right: 4px;
                border-top-left-radius: 7px; border-top-right-radius: 7px;
            }}
            QTabBar::tab:selected {{
                color: {accent}; background: {panel}; font-weight: 700;
            }}
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
                color: {text}; background: {panel}; border: 1px solid {line};
                border-radius: 6px; padding: 7px 8px; selection-background-color: {accent};
            }}
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
                border: 1px solid {accent};
            }}
            QComboBox QAbstractItemView {{
                color: {text}; background: {panel}; selection-background-color: {accent};
            }}
            QTableWidget {{
                background: {panel}; alternate-background-color: {soft};
                border: 1px solid {line}; border-radius: 7px; gridline-color: {line};
                selection-background-color: {accent}; selection-color: {accent_text};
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
            QSplitter::handle {{ background: {line}; width: 5px; }}
            QMenu {{
                color: {text}; background: {panel}; border: 1px solid {line};
                padding: 5px; border-radius: 7px;
            }}
            QMenu::item {{ padding: 7px 24px; border-radius: 4px; }}
            QMenu::item:selected {{ color: {accent_text}; background: {accent}; }}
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
        self.canvas.set_background(colors["canvas"])
