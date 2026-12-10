"""Compatibility entry point for the Prox Local desktop app."""

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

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
from prox_local_core.rendering import (
    draw_card,
    extend_image_edges,
    font_at_size,
    load_card_image,
    render_page,
)


def main():
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName(APP_NAME)
    window = ProxLocalApp()
    window.show()
    QTimer.singleShot(0, window.show_welcome_if_first_run)
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
