import math
import tkinter as tk
from tkinter import messagebox, ttk

from .config import APP_VERSION, CARD_PRESETS, DEFAULTS, MAX_CARD_COPIES, PAPER_SIZES, layout_for


class UIMixin:
    def _build_ui(self):
        self.vars = {}
        header = ttk.Frame(self.root, style="Header.TFrame", padding=(20, 12))
        header.pack(fill="x")
        brand = ttk.Frame(header, style="Header.TFrame")
        brand.pack(side="left")
        self.brand_badge = ttk.Label(brand, text="PX", style="BrandMark.TLabel")
        self.brand_badge.pack(side="left", padx=(0, 11))
        brand_text = ttk.Frame(brand, style="Header.TFrame")
        brand_text.pack(side="left")
        ttk.Label(brand_text, text="PROX LOCAL v{}".format(APP_VERSION), style="Brand.TLabel").pack(anchor="w")
        ttk.Label(brand_text, text="CARD PRINT STUDIO", style="HeaderEyebrow.TLabel").pack(
            anchor="w", pady=(1, 0)
        )

        self.status = tk.StringVar(value="READY")
        ttk.Label(header, textvariable=self.status, style="Status.TLabel").pack(side="right", padx=(14, 0))
        toolbar = ttk.Frame(header, style="Header.TFrame")
        toolbar.pack(side="right")
        for text, command, style_name in (
            ("Add cards", self.import_files, "TButton"),
            ("Add folder", self.import_folder, "TButton"),
            ("Open project", self.open_project, "TButton"),
            ("Save project", self.save_project, "TButton"),
            ("Export PDF", self.export_pdf, "Accent.TButton"),
        ):
            ttk.Button(toolbar, text=text, command=command, style=style_name).pack(side="left", padx=(0, 6))
        ttk.Separator(self.root, orient="horizontal").pack(fill="x")

        body = ttk.Panedwindow(self.root, orient="horizontal", style="Workspace.TPanedwindow")
        body.pack(fill="both", expand=True, padx=14, pady=14)
        left = ttk.Frame(body, style="Sidebar.TFrame", padding=12)
        right = ttk.Frame(body, style="Preview.TFrame", padding=10)
        body.add(left, weight=0)
        body.add(right, weight=1)
        left.configure(width=370)

        sidebar_heading = ttk.Frame(left, style="Sidebar.TFrame", padding=(4, 4, 4, 12))
        sidebar_heading.pack(fill="x")
        heading_row = ttk.Frame(sidebar_heading, style="Sidebar.TFrame")
        heading_row.pack(fill="x", pady=(4, 0))
        ttk.Label(heading_row, text="Card library", style="SectionTitle.TLabel").pack(side="left")
        self.library_summary = tk.StringVar(value="0 designs")
        ttk.Label(heading_row, textvariable=self.library_summary, style="Muted.TLabel").pack(side="right")

        notebook = ttk.Notebook(left, style="Workspace.TNotebook")
        notebook.pack(fill="both", expand=True)
        cards_tab = ttk.Frame(notebook, style="Panel.TFrame", padding=10)
        layout_tab = ttk.Frame(notebook, style="Panel.TFrame", padding=10)
        finish_tab = ttk.Frame(notebook, style="Panel.TFrame", padding=10)
        notebook.add(cards_tab, text="Cards")
        notebook.add(layout_tab, text="Sheet")
        notebook.add(finish_tab, text="Finish")

        ttk.Label(cards_tab, text="IMAGE FILES", style="Eyebrow.TLabel").pack(anchor="w")
        ttk.Label(
            cards_tab,
            text="Drop images or folders here. Right-click a card or row to set quantity.",
            style="Help.TLabel",
        ).pack(anchor="w", pady=(3, 8))
        tree_frame = ttk.Frame(cards_tab, style="Panel.TFrame")
        tree_frame.pack(fill="both", expand=True)
        self.card_tree = ttk.Treeview(
            tree_frame,
            columns=("copies", "size"),
            show="tree headings",
            height=12,
            style="Cards.Treeview",
        )
        self.card_tree.heading("#0", text="Image")
        self.card_tree.heading("copies", text="Qty")
        self.card_tree.heading("size", text="Pixels")
        self.card_tree.column("#0", width=155, minwidth=95, stretch=True)
        self.card_tree.column("copies", width=42, minwidth=38, anchor="center", stretch=False)
        self.card_tree.column("size", width=74, minwidth=60, anchor="center", stretch=False)
        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.card_tree.yview)
        self.card_tree.configure(yscrollcommand=scrollbar.set)
        self.card_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.card_tree.bind("<<TreeviewSelect>>", lambda _e: self.update_card_actions())
        self.card_tree.bind("<Button-3>", self.show_card_context_menu)
        self.card_menu = tk.Menu(self.root, tearoff=False)
        for amount in range(1, 5):
            self.card_menu.add_command(
                label=str(amount),
                command=lambda value=amount: self.set_selected_count(value),
            )
        self.card_menu.add_command(label="Other", command=self.prompt_card_amount)

        actions = ttk.Frame(cards_tab, style="Panel.TFrame")
        actions.pack(fill="x", pady=(10, 4))
        for column in range(2):
            actions.columnconfigure(column, weight=1)
        for index, (text, command) in enumerate(
            (
                ("Crop", self.crop_selected),
                ("Rotate", self.rotate_selected),
                ("Duplicate", self.duplicate_selected),
                ("Remove", self.delete_selected),
            )
        ):
            ttk.Button(actions, text=text, command=command, style="Tool.TButton").grid(
                row=index // 2, column=index % 2, sticky="ew", padx=3, pady=3
            )
        ttk.Button(
            actions,
            text="Clear all cards",
            command=self.clear_all_cards,
            style="Tool.TButton",
        ).grid(row=2, column=0, columnspan=2, sticky="ew", padx=3, pady=3)
        count_row = ttk.Frame(cards_tab, style="Panel.TFrame", padding=(3, 8, 3, 2))
        count_row.pack(fill="x")
        ttk.Label(count_row, text="Copies in print run", style="Body.TLabel").pack(side="left")
        self.count_var = tk.StringVar(value="1")
        self.count_entry = ttk.Spinbox(
            count_row,
            from_=1,
            to=MAX_CARD_COPIES,
            width=5,
            textvariable=self.count_var,
            command=self.set_count,
            style="TSpinbox",
        )
        self.count_entry.pack(side="right")
        self.count_entry.bind("<Return>", lambda _e: self.set_count())
        self.count_entry.bind("<FocusOut>", lambda _e: self.set_count())

        card_group = ttk.LabelFrame(layout_tab, text="CARD FORMAT", padding=8, style="Section.TLabelframe")
        card_group.pack(fill="x", pady=(0, 10))
        self._combo_row(
            card_group,
            "Preset",
            "card_preset",
            tuple(CARD_PRESETS),
            "Poker / Standard (63 x 88 mm)",
        )
        self.vars["card_preset"].trace_add("write", self.preset_changed)
        self._entry_row(card_group, "Width (mm)", "card_width", self.settings["card_width"])
        self._entry_row(card_group, "Height (mm)", "card_height", self.settings["card_height"])
        paper_group = ttk.LabelFrame(layout_tab, text="PAPER & PLACEMENT", padding=8, style="Section.TLabelframe")
        paper_group.pack(fill="x")
        self._combo_row(paper_group, "Paper", "paper", tuple(PAPER_SIZES), self.settings["paper"])
        self._combo_row(
            paper_group,
            "Orientation",
            "orientation",
            ("Portrait", "Landscape"),
            self.settings["orientation"],
        )
        self._entry_row(paper_group, "Margin (mm)", "margin", self.settings["margin"])
        self._entry_row(paper_group, "Card gap (mm)", "gap", self.settings["gap"])
        ttk.Button(
            paper_group,
            text="Adjust row/column offsets...",
            command=self.adjust_row_column_offsets,
            style="Tool.TButton",
        ).pack(fill="x", pady=(6, 2))
        ttk.Label(
            paper_group,
            text="Offsets move whole rows/columns in mm on every page.",
            style="PanelMuted.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        image_group = ttk.LabelFrame(finish_tab, text="IMAGE TREATMENT", padding=8, style="Section.TLabelframe")
        image_group.pack(fill="x", pady=(0, 10))
        self._entry_row(image_group, "Bleed (mm)", "bleed", self.settings["bleed"])
        self._combo_row(
            image_group,
            "Image fit",
            "fit_mode",
            ("Fill (crop)", "Fit (contain)"),
            self.settings["fit_mode"],
        )
        self._check_row(image_group, "Rounded corners", "rounded", self.settings["rounded"])
        self._entry_row(image_group, "Corner radius (mm)", "round_radius", self.settings["round_radius"])
        print_group = ttk.LabelFrame(finish_tab, text="PRINT OPTIONS", padding=8, style="Section.TLabelframe")
        print_group.pack(fill="x", pady=(0, 10))
        self._entry_row(print_group, "Export DPI", "dpi", self.settings["dpi"])
        self._check_row(print_group, "Trim marks", "trim_marks", self.settings["trim_marks"])
        self._entry_row(
            print_group,
            "Cut line width (px)",
            "trim_mark_width",
            self.settings["trim_mark_width"],
        )
        self._check_row(print_group, "Print name labels", "show_labels", self.settings["show_labels"])
        self._check_row(print_group, "Sort by name", "sort_by_name", self.settings["sort_by_name"])
        self._check_row(finish_tab, "Dark mode", "dark_mode", self.settings["dark_mode"])
        back_row = ttk.Frame(finish_tab, style="Panel.TFrame", padding=(0, 8, 0, 0))
        back_row.pack(fill="x")
        ttk.Button(back_row, text="Set card back…", command=self.set_back, style="Tool.TButton").pack(
            side="left"
        )
        self.back_label = ttk.Label(back_row, text="None", style="PanelMuted.TLabel", width=20)
        self.back_label.pack(side="right", padx=(6, 0))

        for key in (
            "card_width",
            "card_height",
            "margin",
            "gap",
            "bleed",
            "dpi",
            "round_radius",
            "trim_mark_width",
        ):
            self.vars[key].trace_add("write", self.settings_changed)
        for key in (
            "paper",
            "orientation",
            "fit_mode",
            "rounded",
            "trim_marks",
            "show_labels",
            "sort_by_name",
            "dark_mode",
        ):
            self.vars[key].trace_add("write", self.settings_changed)

        self.page_info = tk.StringVar(value="")
        self.layout_summary = tk.StringVar(value="")
        preview_header = ttk.Frame(right, style="Preview.TFrame", padding=(6, 4, 6, 12))
        preview_header.pack(fill="x")
        preview_titles = ttk.Frame(preview_header, style="Preview.TFrame")
        preview_titles.pack(side="left")
        ttk.Label(preview_titles, text="Print preview", style="PreviewTitle.TLabel").pack(
            anchor="w", pady=(3, 0)
        )
        preview_details = ttk.Frame(preview_header, style="Preview.TFrame")
        preview_details.pack(side="right")
        ttk.Label(preview_details, textvariable=self.layout_summary, style="PreviewMuted.TLabel").pack(
            side="top", anchor="e", pady=(0, 5)
        )
        ttk.Label(preview_details, textvariable=self.page_info, style="PageBadge.TLabel").pack(
            side="right"
        )
        ttk.Separator(right, orient="horizontal").pack(fill="x", padx=6)

        self.canvas = tk.Canvas(right, background="#172122", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.schedule_redraw)
        self.canvas.bind("<ButtonPress-1>", self.drag_start)
        self.canvas.bind("<ButtonRelease-1>", self.drag_end)
        self.canvas.bind("<Button-3>", self.show_preview_context_menu)
        self.canvas.bind("<MouseWheel>", self.preview_mousewheel)
        self.canvas.bind("<Button-4>", self.preview_mousewheel)
        self.canvas.bind("<Button-5>", self.preview_mousewheel)
        self._drag_item = None
        self._drag_start_index = None
        footer = ttk.Frame(right, style="Preview.TFrame", padding=(6, 10, 6, 2))
        footer.pack(fill="x")
        ttk.Label(footer, text="DRAG CARDS TO REORDER", style="Eyebrow.TLabel").pack(side="left")
        page_controls = ttk.Frame(footer, style="Preview.TFrame")
        page_controls.pack(side="right")
        ttk.Button(
            page_controls,
            text="←  Previous",
            command=lambda: self.change_page(-1),
            style="Tool.TButton",
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            page_controls,
            text="Next  →",
            command=lambda: self.change_page(1),
            style="Tool.TButton",
        ).pack(side="left")

    def _combo_row(self, parent, title, key, values, initial):
        frame = ttk.Frame(parent, style="Panel.TFrame")
        frame.pack(fill="x", pady=2)
        ttk.Label(frame, text=title, width=14, style="Body.TLabel").pack(side="left")
        var = tk.StringVar(value=initial)
        ttk.Combobox(
            frame,
            textvariable=var,
            values=values,
            state="readonly",
            width=20,
            style="TCombobox",
        ).pack(side="right", fill="x", expand=True)
        self.vars[key] = var

    def _entry_row(self, parent, title, key, initial):
        frame = ttk.Frame(parent, style="Panel.TFrame")
        frame.pack(fill="x", pady=2)
        ttk.Label(frame, text=title, width=14, style="Body.TLabel").pack(side="left")
        var = tk.StringVar(value=str(initial))
        entry = ttk.Entry(frame, textvariable=var, width=10, style="TEntry")
        entry.pack(side="right", fill="x", expand=True)
        entry.bind("<FocusOut>", lambda _e: self.commit_entry(key))
        entry.bind("<Return>", lambda _e: self.commit_entry(key))
        self.vars[key] = var

    def commit_entry(self, key):
        if key in ("card_width", "card_height") and not self._building:
            self.vars["card_preset"].set("Custom")
        self.settings_changed()

    def _check_row(self, parent, title, key, initial):
        var = tk.BooleanVar(value=initial)
        ttk.Checkbutton(
            parent,
            text=title,
            variable=var,
            style="Option.TCheckbutton",
        ).pack(anchor="w", pady=2)
        self.vars[key] = var

    def read_settings(self):
        settings = {
            "column_offsets": list(self.settings.get("column_offsets", [])),
            "row_offsets": list(self.settings.get("row_offsets", [])),
        }
        for key, var in self.vars.items():
            if key == "card_preset":
                continue
            value = var.get()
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
        except (ValueError, tk.TclError) as error:
            messagebox.showerror("Invalid layout", str(error))
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Row and column offsets")
        dialog.transient(self.root)
        dialog.geometry("390x470")
        dialog.minsize(330, 300)
        content = ttk.Frame(dialog, padding=12, style="Panel.TFrame")
        content.pack(fill="both", expand=True)
        ttk.Label(
            content,
            text=(
                "Offsets move whole rows or columns from their normal positions. "
                "Positive moves right/down; negative moves left/up. "
                "Offsets apply by row/column number on every page."
            ),
            style="Help.TLabel",
            wraplength=350,
            justify="left",
        ).pack(anchor="w", pady=(0, 8))
        notebook = ttk.Notebook(content, style="Workspace.TNotebook")
        notebook.pack(fill="both", expand=True)

        column_vars = self._offset_editor_tab(
            notebook,
            "Columns",
            "Column",
            layout["columns"],
            settings["column_offsets"],
        )
        row_vars = self._offset_editor_tab(
            notebook,
            "Rows",
            "Row",
            layout["rows"],
            settings["row_offsets"],
        )

        buttons = ttk.Frame(content, style="Panel.TFrame")
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(
            buttons,
            text="Cancel",
            command=dialog.destroy,
            style="Tool.TButton",
        ).pack(side="right")

        def save_offsets():
            candidate = dict(settings)
            for key, variables in (
                ("column_offsets", column_vars),
                ("row_offsets", row_vars),
            ):
                values = list(candidate[key])
                if len(values) < len(variables):
                    values.extend([0.0] * (len(variables) - len(values)))
                axis = "Column" if key == "column_offsets" else "Row"
                for index, variable in enumerate(variables):
                    try:
                        value = float(variable.get())
                    except ValueError:
                        messagebox.showerror(
                            "Invalid offset",
                            "{} {} offset must be a number in millimeters.".format(
                                axis, index + 1
                            ),
                            parent=dialog,
                        )
                        return
                    if not math.isfinite(value):
                        messagebox.showerror(
                            "Invalid offset",
                            "{} {} offset must be a finite number.".format(
                                axis, index + 1
                            ),
                            parent=dialog,
                        )
                        return
                    values[index] = value
                candidate[key] = values

            try:
                layout_for(candidate, 1)
            except ValueError as error:
                messagebox.showerror("Invalid offsets", str(error), parent=dialog)
                return

            self.settings = candidate
            dialog.grab_release()
            dialog.destroy()
            self.schedule_redraw()

        ttk.Button(
            buttons,
            text="Apply",
            command=save_offsets,
            style="Accent.TButton",
        ).pack(side="right", padx=(0, 6))
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.grab_set()

    def _offset_editor_tab(self, notebook, title, axis, count, current_values):
        tab = ttk.Frame(notebook, style="Panel.TFrame")
        notebook.add(tab, text=title)
        canvas = tk.Canvas(
            tab,
            background=self.palette["panel"],
            highlightthickness=0,
        )
        scrollbar = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        entries = ttk.Frame(canvas, style="Panel.TFrame")
        window_id = canvas.create_window((0, 0), window=entries, anchor="nw")
        entries.bind(
            "<Configure>",
            lambda _event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(window_id, width=event.width),
        )

        variables = []
        for index in range(count):
            row = ttk.Frame(entries, style="Panel.TFrame")
            row.pack(fill="x", pady=2)
            ttk.Label(
                row,
                text="{} {} offset (mm)".format(axis, index + 1),
                width=20,
                style="Body.TLabel",
            ).pack(side="left")
            value = current_values[index] if index < len(current_values) else 0
            variable = tk.StringVar(value=str(value))
            ttk.Entry(row, textvariable=variable, width=12, style="TEntry").pack(
                side="right",
                fill="x",
                expand=True,
            )
            variables.append(variable)
        return variables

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
        except (ValueError, tk.TclError):
            self.status.set("Check the layout values")

    def schedule_redraw(self, *_args):
        if self._redraw_after_id is not None:
            self.root.after_cancel(self._redraw_after_id)
        self._redraw_after_id = self.root.after(70, self._run_scheduled_redraw)

    def _run_scheduled_redraw(self):
        self._redraw_after_id = None
        self.redraw()

    def preset_changed(self, *_args):
        if self._building:
            return
        preset = self.vars["card_preset"].get()
        if preset in CARD_PRESETS and preset != "Custom":
            width, height = CARD_PRESETS[preset]
            self.vars["card_width"].set(str(width))
            self.vars["card_height"].set(str(height))
        self.settings_changed()
