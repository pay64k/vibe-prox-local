"""Compatibility entry point for the Prox Local desktop app."""

from tkinter import filedialog, messagebox, simpledialog
from tkinterdnd2 import DND_FILES, TkinterDnD

from prox_local_core.app import ProxLocalApp
from prox_local_core.config import (
    APP_NAME,
    APP_VERSION,
    CARD_PRESETS,
    DEFAULTS,
    IMAGE_TYPES,
    MAX_CARD_COPIES,
    MM_PER_INCH,
    PAPER_SIZES,
    PREVIEW_DPI,
    Card,
    layout_for,
    page_dimensions,
)
from prox_local_core.dialogs import CropDialog
from prox_local_core.rendering import (
    draw_card,
    extend_image_edges,
    font_at_size,
    load_card_image,
    render_page,
)


def main():
    root = TkinterDnD.Tk()
    ProxLocalApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
