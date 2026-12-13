import copy
import json
import queue
import threading
from collections import OrderedDict
from dataclasses import asdict

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMainWindow

from .config import APP_NAME, APP_VERSION, DEFAULTS, Card
from .exporting import ExportMixin
from .library import CardLibraryMixin
from .library_workflow import LibraryWorkflowMixin
from .preview import PreviewMixin
from .projects import ProjectMixin
from .theme import ThemeMixin
from .tint_workflow import TintWorkflowMixin
from .ui import UIMixin
from .upscaler_workflow import UpscalerWorkflowMixin


class ProxLocalApp(
    QMainWindow,
    LibraryWorkflowMixin,
    UpscalerWorkflowMixin,
    TintWorkflowMixin,
    UIMixin,
    ThemeMixin,
    CardLibraryMixin,
    ProjectMixin,
    PreviewMixin,
    ExportMixin,
):
    def __init__(self):
        super().__init__()
        self.root = self
        self.setWindowTitle("{} v{}".format(APP_NAME, APP_VERSION))
        self.resize(1360, 860)
        self.setMinimumSize(1040, 700)
        self.settings = copy.deepcopy(DEFAULTS)
        self.cards = []
        self.page_index = 0
        self.project_path = None
        self._loading_project = False
        self.history = []
        self.redo_history = []
        self._preview_cache = OrderedDict()
        self._preview_page_cache = OrderedDict()
        self._preview_job_queue = queue.PriorityQueue()
        self._preview_result_queue = queue.Queue()
        self._preview_pending = set()
        self._preview_job_lock = threading.Lock()
        self._preview_stop_event = threading.Event()
        self._preview_worker_threads = []
        self._preview_poll_timer = None
        self._preview_job_sequence = 0
        self._preview_current_key = None
        self._preview_current_keys = {}
        self._image_size_cache = OrderedDict()
        self._redraw_timer = None
        self._initialize_library_workflow()
        self._initialize_upscaler_workflow()
        self._initialize_tint_workflow()
        self._building = True
        self._build_ui()
        self._building = False
        self.apply_theme()
        self._restore_ui_state()
        self.redraw()
        self._saved_project_data = copy.deepcopy(self.project_data())
        self._update_header_project_state()
        self._install_shortcuts()
        self.setAcceptDrops(True)

    def _install_shortcuts(self):
        shortcuts = (
            ("Ctrl+O", self.import_files),
            ("Ctrl+S", self.save_project),
            ("Ctrl+Shift+S", self.save_project_as),
            ("Ctrl+E", self.export_pdf),
            ("Ctrl+Z", self.undo),
            ("Ctrl+Y", self.redo),
            ("Delete", self.delete_selected),
        )
        self.shortcuts = []
        for sequence, callback in shortcuts:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

    def snapshot(self):
        self.history.append(json.dumps({
            "cards": [asdict(card) for card in self.cards],
            "card_positions": copy.deepcopy(self.settings.get("card_positions", {})),
        }))
        if len(self.history) > 40:
            self.history.pop(0)
        self.redo_history.clear()

    def restore_snapshot(self, snapshot):
        data = json.loads(snapshot)
        self.cards = [Card(**item) for item in data["cards"]]
        self.settings["card_positions"] = copy.deepcopy(data.get("card_positions", {}))
        self.refresh_cards()
        self.redraw()

    def undo(self):
        if not self.history:
            return
        self.redo_history.append(json.dumps({
            "cards": [asdict(card) for card in self.cards],
            "card_positions": copy.deepcopy(self.settings.get("card_positions", {})),
        }))
        self.restore_snapshot(self.history.pop())

    def redo(self):
        if not self.redo_history:
            return
        self.history.append(json.dumps({
            "cards": [asdict(card) for card in self.cards],
            "card_positions": copy.deepcopy(self.settings.get("card_positions", {})),
        }))
        self.restore_snapshot(self.redo_history.pop())

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self._is_library_drop_position(
            event.position().toPoint()
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        if not self._is_library_drop_position(event.position().toPoint()):
            event.ignore()
            return
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        self.add_library_images(paths)
        event.acceptProposedAction()

    def _is_library_drop_position(self, window_position):
        if self.workflow_tabs.currentIndex() != 0:
            return False
        library_page = self.workflow_tabs.widget(0)
        global_position = self.mapToGlobal(window_position)
        return library_page.rect().contains(
            library_page.mapFromGlobal(global_position)
        )

    def closeEvent(self, event):
        if not self.confirm_discard_or_save("exit Prox Local"):
            event.ignore()
            return
        self._save_ui_state()
        self._upscale_cancel.set()
        self._stop_library_workflow()
        self._stop_preview_worker()
        event.accept()
