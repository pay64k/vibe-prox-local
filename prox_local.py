"""Compatibility entry point for the Prox Local desktop app."""

import os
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


def project_path_from_argv(arguments):
    """Return the first existing ``.proxlocal.json`` path in *arguments*, if any."""
    for argument in arguments:
        if argument.lower().endswith(".proxlocal.json") and os.path.isfile(argument):
            return argument
    return None


def install_ai_engines():
    """Download and install the CPU AI upscale engines without opening the UI."""
    from prox_local_core.upscaler.cpu_runtime import AIInstallError, install_runtime

    class _Progress:
        def __call__(self, value):
            print(f"CPU AI install progress: {value}%", flush=True)

    try:
        destination = install_runtime(progress=_Progress())
    except AIInstallError as error:
        print(f"CPU AI installation failed: {error}", flush=True)
        return 1
    print(f"CPU AI engine installed at: {destination}", flush=True)
    return 0


def main():
    arguments = sys.argv[1:]
    if "--install-ai" in arguments:
        return install_ai_engines()
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName(APP_NAME)
    window = ProxLocalApp()
    window.show()
    project_path = project_path_from_argv(arguments)
    if project_path:
        QTimer.singleShot(0, lambda: window._open_project_from(project_path))
    else:
        QTimer.singleShot(0, window.show_welcome_if_first_run)
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
