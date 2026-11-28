import tkinter as tk
from tkinter import ttk, messagebox

from PIL import Image, ImageOps, ImageTk

from .config import Card


class CropDialog(tk.Toplevel):
    def __init__(self, parent, card):
        super().__init__(parent)
        self.title("Crop card image")
        self.transient(parent)
        self.grab_set()
        self.card = card
        self.result = card.crop
        with Image.open(card.path) as source:
            self.original = ImageOps.exif_transpose(source).convert("RGB")
        self.preview = self.original.copy()
        self.preview.thumbnail((700, 600), Image.Resampling.LANCZOS)
        self.scale_x = self.original.width / self.preview.width
        self.scale_y = self.original.height / self.preview.height
        self.photo = ImageTk.PhotoImage(self.preview)
        self.canvas = tk.Canvas(self, width=self.preview.width, height=self.preview.height, cursor="cross")
        self.canvas.pack(padx=10, pady=10)
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self.rect = None
        self.start = None
        self.canvas.bind("<ButtonPress-1>", self.begin)
        self.canvas.bind("<B1-Motion>", self.drag)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(buttons, text="Reset crop", command=self.reset).pack(side="left")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Apply crop", command=self.apply).pack(side="right", padx=6)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def begin(self, event):
        self.start = (event.x, event.y)
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(event.x, event.y, event.x, event.y, outline="#ff4444", width=2)

    def drag(self, event):
        if self.start and self.rect:
            self.canvas.coords(self.rect, self.start[0], self.start[1], event.x, event.y)

    def reset(self):
        self.result = None
        self.destroy()

    def apply(self):
        if self.start and self.rect:
            x1, y1, x2, y2 = self.canvas.coords(self.rect)
            left, right = sorted((x1, x2))
            top, bottom = sorted((y1, y2))
            if right - left < 5 or bottom - top < 5:
                messagebox.showwarning("Crop area too small", "Drag a larger crop area.", parent=self)
                return
            self.result = (
                min(1, max(0, left * self.scale_x / self.original.width)),
                min(1, max(0, top * self.scale_y / self.original.height)),
                min(1, max(0, right * self.scale_x / self.original.width)),
                min(1, max(0, bottom * self.scale_y / self.original.height)),
            )
        self.destroy()

