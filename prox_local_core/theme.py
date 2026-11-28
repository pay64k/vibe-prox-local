import tkinter as tk
from tkinter import ttk


class ThemeMixin:
    def apply_theme(self):
        dark = bool(self.settings.get("dark_mode"))
        palette = {
            "background": "#15191F" if dark else "#F1F3F7",
            "header": "#1D242C" if dark else "#FFFFFF",
            "surface": "#1E262F" if dark else "#FFFFFF",
            "panel": "#202830" if dark else "#FAFBFD",
            "soft": "#28323D" if dark else "#EFF2F7",
            "line": "#35414D" if dark else "#DEE3EA",
            "text": "#E2E8F0" if dark else "#273142",
            "muted": "#9AA8B8" if dark else "#738197",
            "accent": "#7B7CFF",
            "accent_hover": "#8D8EFF",
            "accent_text": "#111827",
            "primary": "#F248C9",
            "primary_hover": "#FF61D3",
            "primary_text": "#211021",
            "canvas": "#151A20" if dark else "#27313B",
            "status": "#28323D" if dark else "#E9EDF3",
        }
        self.palette = palette
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=("Segoe UI", 9), foreground=palette["text"], background=palette["background"])
        style.configure("TFrame", background=palette["background"])
        style.configure("Header.TFrame", background=palette["header"])
        style.configure("Sidebar.TFrame", background=palette["surface"])
        style.configure("Panel.TFrame", background=palette["panel"])
        style.configure("Preview.TFrame", background=palette["background"])
        style.configure("Workspace.TPanedwindow", background=palette["background"], sashwidth=5)
        style.configure(
            "BrandMark.TLabel",
            background=palette["accent"],
            foreground=palette["accent_text"],
            font=("Segoe UI", 11, "bold"),
            padding=(10, 8),
        )
        style.configure(
            "Brand.TLabel",
            background=palette["header"],
            foreground=palette["text"],
            font=("Segoe UI", 13, "bold"),
        )
        style.configure(
            "HeaderEyebrow.TLabel",
            background=palette["header"],
            foreground=palette["muted"],
            font=("Segoe UI", 8, "bold"),
        )
        style.configure(
            "Eyebrow.TLabel",
            background=palette["surface"],
            foreground=palette["muted"],
            font=("Segoe UI", 8, "bold"),
        )
        style.configure(
            "SectionTitle.TLabel",
            background=palette["surface"],
            foreground=palette["text"],
            font=("Segoe UI", 14, "bold"),
        )
        style.configure("Body.TLabel", background=palette["panel"], foreground=palette["text"])
        style.configure("Muted.TLabel", background=palette["surface"], foreground=palette["muted"])
        style.configure("PanelMuted.TLabel", background=palette["panel"], foreground=palette["muted"])
        style.configure("PreviewMuted.TLabel", background=palette["background"], foreground=palette["muted"])
        style.configure(
            "PreviewTitle.TLabel",
            background=palette["background"],
            foreground=palette["text"],
            font=("Segoe UI", 14, "bold"),
        )
        style.configure("Help.TLabel", background=palette["panel"], foreground=palette["muted"], font=("Segoe UI", 8))
        style.configure(
            "Status.TLabel",
            background=palette["status"],
            foreground=palette["muted"],
            font=("Segoe UI", 8, "bold"),
            padding=(9, 6),
        )
        style.configure(
            "PageBadge.TLabel",
            background=palette["soft"],
            foreground=palette["accent"],
            font=("Segoe UI", 9, "bold"),
            padding=(10, 6),
        )
        style.configure(
            "Section.TLabelframe",
            background=palette["panel"],
            foreground=palette["muted"],
            bordercolor=palette["line"],
            relief="solid",
            padding=8,
        )
        style.configure(
            "Section.TLabelframe.Label",
            background=palette["panel"],
            foreground=palette["muted"],
            font=("Segoe UI", 8, "bold"),
        )
        style.configure(
            "Workspace.TNotebook",
            background=palette["surface"],
            borderwidth=0,
            bordercolor=palette["surface"],
            lightcolor=palette["surface"],
            darkcolor=palette["surface"],
            tabmargins=(0, 8, 0, 0),
        )
        style.configure(
            "Workspace.TNotebook.Tab",
            background=palette["soft"],
            foreground=palette["muted"],
            borderwidth=0,
            lightcolor=palette["soft"],
            darkcolor=palette["soft"],
            bordercolor=palette["surface"],
            padding=(14, 9),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Workspace.TNotebook.Tab",
            background=[("selected", palette["panel"]), ("active", palette["line"])],
            foreground=[("selected", palette["accent"]), ("active", palette["text"])],
        )
        style.configure(
            "TButton",
            background=palette["accent"],
            foreground=palette["accent_text"],
            bordercolor=palette["accent"],
            lightcolor=palette["accent"],
            darkcolor=palette["accent"],
            borderwidth=0,
            focusthickness=0,
            relief="flat",
            padding=(11, 8),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "TButton",
            background=[("pressed", palette["accent_hover"]), ("active", palette["accent_hover"])],
            foreground=[("disabled", palette["muted"])],
        )
        style.configure(
            "Accent.TButton",
            background=palette["primary"],
            foreground=palette["primary_text"],
            bordercolor=palette["primary"],
            lightcolor=palette["primary"],
            darkcolor=palette["primary"],
            borderwidth=0,
            relief="flat",
            padding=(13, 8),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("pressed", palette["primary_hover"]), ("active", palette["primary_hover"])],
            foreground=[("disabled", palette["muted"])],
        )
        style.configure("Tool.TButton", padding=(8, 6), font=("Segoe UI", 8, "bold"))
        style.configure("TEntry", fieldbackground=palette["panel"], foreground=palette["text"], padding=(7, 5))
        style.map("TEntry", bordercolor=[("focus", palette["accent"])])
        style.configure(
            "TCombobox",
            fieldbackground=palette["panel"],
            background=palette["soft"],
            foreground=palette["text"],
            arrowcolor=palette["muted"],
            padding=(5, 4),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", palette["panel"])],
            foreground=[("readonly", palette["text"])],
            selectbackground=[("readonly", palette["panel"])],
            selectforeground=[("readonly", palette["text"])],
        )
        style.configure(
            "TSpinbox",
            fieldbackground=palette["panel"],
            foreground=palette["text"],
            arrowcolor=palette["muted"],
            padding=(5, 4),
        )
        style.configure(
            "Option.TCheckbutton",
            background=palette["panel"],
            foreground=palette["text"],
            font=("Segoe UI", 9),
        )
        style.map(
            "Option.TCheckbutton",
            background=[("active", palette["panel"])],
            foreground=[("disabled", palette["muted"])],
        )
        style.configure("TSeparator", background=palette["line"])
        style.configure(
            "Cards.Treeview",
            background=palette["panel"],
            fieldbackground=palette["panel"],
            foreground=palette["text"],
            borderwidth=0,
            bordercolor=palette["panel"],
            lightcolor=palette["panel"],
            darkcolor=palette["panel"],
            rowheight=32,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Cards.Treeview.Heading",
            background=palette["soft"],
            foreground=palette["muted"],
            relief="flat",
            font=("Segoe UI", 8, "bold"),
            padding=(6, 8),
        )
        style.map(
            "Cards.Treeview",
            background=[("selected", palette["accent"])],
            foreground=[("selected", palette["accent_text"])],
        )
        style.map("Cards.Treeview.Heading", background=[("active", palette["line"])])
        for scrollbar_style in ("TScrollbar", "Vertical.TScrollbar", "Horizontal.TScrollbar"):
            style.configure(
                scrollbar_style,
                background=palette["soft"],
                troughcolor=palette["panel"],
                bordercolor=palette["panel"],
                lightcolor=palette["panel"],
                darkcolor=palette["panel"],
                arrowcolor=palette["muted"],
                relief="flat",
            )
        self.root.configure(background=palette["background"])
        self.canvas.configure(background=palette["canvas"])
        self.card_menu.configure(
            background=palette["panel"],
            foreground=palette["text"],
            activebackground=palette["accent"],
            activeforeground=palette["accent_text"],
            borderwidth=0,
            relief="flat",
        )

