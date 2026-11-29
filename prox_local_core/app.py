import copy
import json
import queue
import threading
from collections import OrderedDict
from dataclasses import asdict

from .config import APP_NAME, APP_VERSION, DEFAULTS, Card
from .exporting import ExportMixin
from .library import CardLibraryMixin
from .preview import PreviewMixin
from .projects import ProjectMixin
from .theme import ThemeMixin
from .ui import UIMixin


class ProxLocalApp(UIMixin, ThemeMixin, CardLibraryMixin, ProjectMixin, PreviewMixin, ExportMixin):
    def __init__(self, root):
        self.root = root
        self.root.title("{} v{}".format(APP_NAME, APP_VERSION))
        self.root.geometry("1360x860")
        self.root.minsize(1040, 700)
        self.settings = copy.deepcopy(DEFAULTS)
        self.cards = []
        self.back_path = None
        self.page_index = 0
        self.project_path = None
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
        self._preview_poll_after_id = None
        self._preview_job_sequence = 0
        self._preview_current_key = None
        self._image_size_cache = OrderedDict()
        self._redraw_after_id = None
        self._building = True
        self._build_ui()
        self.root.bind("<Destroy>", self._stop_preview_worker, add="+")
        self.register_drop_targets()
        self._building = False
        self.apply_theme()
        self.redraw()
        self.root.bind("<Control-o>", lambda _e: self.import_files())
        self.root.bind("<Control-s>", lambda _e: self.save_project())
        self.root.bind("<Control-Shift-S>", lambda _e: self.save_project_as())
        self.root.bind("<Control-e>", lambda _e: self.export_pdf())
        self.root.bind("<Control-z>", lambda _e: self.undo())
        self.root.bind("<Control-y>", lambda _e: self.redo())
        self.root.bind("<Delete>", lambda _e: self.delete_selected())

    def snapshot(self):
        self.history.append(json.dumps({"cards": [asdict(card) for card in self.cards]}))
        if len(self.history) > 40:
            self.history.pop(0)
        self.redo_history.clear()

    def restore_snapshot(self, snapshot):
        data = json.loads(snapshot)
        self.cards = [Card(**item) for item in data["cards"]]
        self.refresh_cards()
        self.redraw()

    def undo(self):
        if not self.history:
            return
        self.redo_history.append(json.dumps({"cards": [asdict(card) for card in self.cards]}))
        self.restore_snapshot(self.history.pop())

    def redo(self):
        if not self.redo_history:
            return
        self.history.append(json.dumps({"cards": [asdict(card) for card in self.cards]}))
        self.restore_snapshot(self.redo_history.pop())
