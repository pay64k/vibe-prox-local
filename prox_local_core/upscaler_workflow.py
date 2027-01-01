import os
import queue
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .splitters import RoundedSplitter
from .upscaler.cpu_runtime import (
    AIEngineError,
    AIInstallError,
    AIInferenceSession,
    OperationCancelled,
    install_runtime,
    is_runtime_installed,
    runtime_directory,
)
from .upscaler.vulkan_runtime import (
    VulkanInferenceSession,
    install_runtime as install_vulkan_runtime,
    is_runtime_installed as is_vulkan_runtime_installed,
    runtime_directory as vulkan_runtime_directory,
)
from .upscaler.card_library import (
    UnsupportedUpscaleEngineError,
    load_default_upscale_engine,
    save_default_upscale_engine,
)
from .upscaler.image_engine import (
    AI_MODELS,
    DEFAULT_UPSCALE_ENGINE,
    SPANDREL_MODELS,
    VULKAN_MODELS,
    Engine,
    output_variant_for_engine,
    scale_factor_for_engine,
    upscale_file,
)


class UpscalerWorkflowMixin:
    def _initialize_upscaler_workflow(self):
        try:
            self.default_upscale_engine = load_default_upscale_engine()
        except UnsupportedUpscaleEngineError as error:
            self.default_upscale_engine = DEFAULT_UPSCALE_ENGINE
            message = (
                f"The saved default engine {error.value!r} is no longer supported. "
                f"Using {DEFAULT_UPSCALE_ENGINE.display_name} instead."
            )
            try:
                save_default_upscale_engine(DEFAULT_UPSCALE_ENGINE)
            except OSError as save_error:
                message += f"\n\nCould not save this replacement: {save_error}"
            QMessageBox.warning(self, "Default upscale engine reset", message)
        except OSError as error:
            QMessageBox.critical(
                self, "Default upscale engine could not be loaded", str(error)
            )
            raise
        self._upscale_queue_paths = []
        self._upscale_states = {}
        self._upscale_events = queue.Queue()
        self._upscale_cancel = threading.Event()
        self._upscale_worker = None
        self._upscale_timer = None
        self._upscale_installing = False
        self._upscale_install_backend = None

    def _build_upscaler_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        workspace = RoundedSplitter(Qt.Orientation.Horizontal, page)
        self.upscaler_splitter = workspace
        layout.addWidget(workspace, 1)

        queue_panel = QFrame(objectName="PreviewPanel")
        queue_layout = QVBoxLayout(queue_panel)
        queue_layout.setContentsMargins(15, 14, 15, 12)
        queue_layout.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(QLabel("Upscale queue", objectName="SectionTitle"))
        header.addStretch(1)
        self.upscale_count = QLabel("0 images", objectName="Eyebrow")
        header.addWidget(self.upscale_count)
        queue_layout.addLayout(header)
        self.upscale_table = QTableWidget(0, 4)
        self.upscale_table.setHorizontalHeaderLabels(("Original image", "Status", "Progress", "Time"))
        self.upscale_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.upscale_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.upscale_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.upscale_table.verticalHeader().hide()
        self.upscale_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.upscale_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.upscale_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.upscale_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        queue_layout.addWidget(self.upscale_table, 1)
        workspace.addWidget(queue_panel)

        controls_panel = QFrame(objectName="Sidebar")
        controls_layout = QVBoxLayout(controls_panel)
        controls_layout.setContentsMargins(14, 14, 14, 14)
        controls_layout.setSpacing(10)
        controls_layout.addWidget(QLabel("UPSCALE ENGINE", objectName="Eyebrow"))
        self.upscale_engine_selector = QComboBox()
        for engine in Engine:
            self.upscale_engine_selector.addItem(engine.display_name, engine.value)
        index = self.upscale_engine_selector.findData(self.default_upscale_engine.value)
        self.upscale_engine_selector.setCurrentIndex(max(0, index))
        self.upscale_engine_selector.currentIndexChanged.connect(self._upscale_engine_changed)
        controls_layout.addWidget(self.upscale_engine_selector)
        controls_layout.addWidget(QLabel("QUEUE PROGRESS", objectName="Eyebrow"))
        self.upscale_overall_progress = QProgressBar()
        self.upscale_overall_progress.setRange(0, 100)
        self.upscale_overall_progress.setValue(0)
        controls_layout.addWidget(self.upscale_overall_progress)

        self.upscale_clear_button = QPushButton("Clear queue")
        self.upscale_clear_button.clicked.connect(self.clear_upscale_queue)
        controls_layout.addWidget(self.upscale_clear_button)
        buttons = QHBoxLayout()
        self.upscale_cancel_button = QPushButton("Cancel")
        self.upscale_cancel_button.setEnabled(False)
        self.upscale_cancel_button.clicked.connect(self.cancel_upscale)
        buttons.addWidget(self.upscale_cancel_button)
        self.upscale_start_button = QPushButton("Upscale queued images")
        self.upscale_start_button.setObjectName("AccentButton")
        self.upscale_start_button.clicked.connect(self.start_upscale_queue)
        buttons.addWidget(self.upscale_start_button)
        controls_layout.addLayout(buttons)
        self.upscale_status = self._status_label(
            "", "Upscale", display=False
        )
        controls_layout.addStretch(1)
        workspace.addWidget(controls_panel)
        workspace.setStretchFactor(0, 1)
        workspace.setStretchFactor(1, 0)
        workspace.setSizes([820, 360])

        self._refresh_upscale_queue()
        return page

    def queue_upscale_paths(self, paths):
        added = 0
        for path in paths:
            path = Path(path)
            if not path.is_file() or path.suffix.lower() not in {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}:
                continue
            key = os.path.normcase(os.path.abspath(path))
            if key in self._upscale_states:
                continue
            self._upscale_queue_paths.append(path)
            self._upscale_states[key] = {
                "status": "Queued",
                "progress": 0,
                "elapsed": None,
                "started": None,
                "error": None,
            }
            added += 1
        self._refresh_upscale_queue()
        if added:
            self.upscale_status.setText("{} image(s) added to the upscaling queue.".format(added))
        elif paths:
            self.upscale_status.setText("The selected images are already in the queue.")

    def _refresh_upscale_queue(self):
        if not hasattr(self, "upscale_table"):
            return
        self.upscale_table.setRowCount(0)
        for row, path in enumerate(self._upscale_queue_paths):
            key = os.path.normcase(os.path.abspath(path))
            state = self._upscale_states[key]
            self.upscale_table.insertRow(row)
            self.upscale_table.setItem(row, 0, QTableWidgetItem(path.name))
            self.upscale_table.item(row, 0).setToolTip(str(path))
            self.upscale_table.setItem(row, 1, QTableWidgetItem(state["status"]))
            progress = QProgressBar()
            progress.setRange(0, 100)
            progress.setValue(state["progress"])
            self.upscale_table.setCellWidget(row, 2, progress)
            elapsed = self._elapsed_for_state(state)
            self.upscale_table.setItem(row, 3, QTableWidgetItem(elapsed))
        count = len(self._upscale_queue_paths)
        self.upscale_count.setText("{} image{}".format(count, "" if count == 1 else "s"))
        self.upscale_start_button.setEnabled(
            bool(count) and not self._upscale_worker_is_running()
        )
        self.upscale_clear_button.setEnabled(not self._upscale_worker_is_running())
        self._update_ai_install_status()

    @staticmethod
    def _elapsed_for_state(state):
        started = state.get("started")
        if started is not None:
            seconds = time.monotonic() - started
        else:
            seconds = state.get("elapsed")
        if seconds is None:
            return "—"
        total_seconds = int(seconds)
        return "{}m{:02d}s".format(total_seconds // 60, total_seconds % 60)

    def _upscale_worker_is_running(self):
        return bool(self._upscale_worker and self._upscale_worker.is_alive())

    def clear_upscale_queue(self):
        if self._upscale_worker_is_running():
            return
        self._upscale_queue_paths.clear()
        self._upscale_states.clear()
        self.upscale_overall_progress.setValue(0)
        self._refresh_upscale_queue()
        self.upscale_status.setText("Upscaling queue cleared.")

    def start_upscale_queue(self):
        if self._upscale_worker_is_running():
            return
        if self._ai_engine_missing():
            self.show_settings()
            self._begin_ai_installation(confirm=False)
            return
        engine = Engine(self.upscale_engine_selector.currentData())
        scale_factor = scale_factor_for_engine(engine)
        variant = output_variant_for_engine(engine)
        pending = []
        for path in self._upscale_queue_paths:
            state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
            if state["status"] in ("Queued", "Failed", "Cancelled") or (
                state["status"] in ("Done", "Already upscaled")
                and not self.card_library.contains_upscaled(
                    path, scale_factor, variant
                )
            ):
                pending.append(path)
        if not pending:
            self.upscale_status.setText("There are no queued images to process.")
            return

        self._upscale_cancel.clear()
        for path in pending:
            state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
            state.update(status="Queued", progress=0, elapsed=None, started=None, error=None)
        self.upscale_overall_progress.setRange(0, len(pending))
        self.upscale_overall_progress.setValue(0)
        self.upscale_cancel_button.setEnabled(True)
        self.upscale_status.setText("Preparing images…")
        self._refresh_upscale_queue()
        self._upscale_timer = QTimer(self)
        self._upscale_timer.timeout.connect(self._poll_upscale_events)
        self._upscale_timer.start(100)
        self._upscale_worker = threading.Thread(
            target=self._process_upscale_queue,
            args=(tuple(pending), engine, self.card_library),
            daemon=True,
        )
        self._upscale_worker.start()
        self._refresh_upscale_queue()

    def _process_upscale_queue(self, paths, engine, library):
        succeeded = 0
        failed = 0
        completed = 0
        cancelled = False
        ai_session = None
        if engine in AI_MODELS or engine in SPANDREL_MODELS or engine in VULKAN_MODELS:
            is_vulkan = engine in VULKAN_MODELS
            self._upscale_events.put(
                ("status", "Loading Vulkan GPU model…" if is_vulkan else "Loading CPU AI model…")
            )
            try:
                if is_vulkan:
                    ai_session = VulkanInferenceSession(
                        VULKAN_MODELS[engine],
                        cancel_event=self._upscale_cancel,
                    )
                else:
                    model_name = AI_MODELS.get(engine) or SPANDREL_MODELS[engine]
                    ai_session = AIInferenceSession(
                        model_name,
                        cancel_event=self._upscale_cancel,
                    )
            except OperationCancelled:
                self._upscale_events.put(("finished", (0, 0, True)))
                return
            except AIEngineError as error:
                self._upscale_events.put(("batch_error", str(error)))
                self._upscale_events.put(("finished", (0, len(paths), False)))
                return

        try:
            for index, path in enumerate(paths):
                if self._upscale_cancel.is_set():
                    cancelled = True
                    break
                key = os.path.normcase(os.path.abspath(path))
                started = time.monotonic()
                self._upscale_events.put(("item_start", (path, index, len(paths), started)))
                try:
                    scale_factor = scale_factor_for_engine(engine)
                    variant = output_variant_for_engine(engine)
                    if library.contains_upscaled(path, scale_factor, variant):
                        output_path = library.output_path_for(path, scale_factor, variant)
                        outcome = ("skipped", output_path)
                    else:
                        output_path = library.output_path_for(path, scale_factor, variant)
                        output_path.parent.mkdir(parents=True, exist_ok=True)
                        original_size = upscale_file(
                            path,
                            output_path,
                            engine,
                            cancel_event=self._upscale_cancel,
                            ai_session=ai_session,
                        )
                        output_size = (
                            original_size[0] * scale_factor,
                            original_size[1] * scale_factor,
                        )
                        outcome = ("done", output_path, output_size)
                except OperationCancelled:
                    self._upscale_events.put(("item_cancelled", (path, time.monotonic() - started)))
                    cancelled = True
                    break
                except (OSError, ValueError, AIEngineError) as error:
                    self._upscale_events.put(
                        ("item_failed", (path, time.monotonic() - started, str(error)))
                    )
                    failed += 1
                else:
                    self._upscale_events.put(
                        ("item_done", (path, time.monotonic() - started, outcome))
                    )
                    if outcome[0] == "done":
                        succeeded += 1
                completed += 1
                self._upscale_events.put(("overall", completed))
        finally:
            if ai_session is not None:
                ai_session.close()
        cancelled = cancelled or self._upscale_cancel.is_set()
        self._upscale_events.put(("finished", (succeeded, failed, cancelled)))

    def _poll_upscale_events(self):
        while True:
            try:
                event, value = self._upscale_events.get_nowait()
            except queue.Empty:
                break
            if event == "status":
                self.upscale_status.setText(value)
            elif event == "item_start":
                path, index, total, started = value
                state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
                state.update(status="Upscaling", progress=5, started=started, elapsed=None)
                self.upscale_status.setText(
                    "Upscaling image {} of {}: {}".format(index + 1, total, path.name)
                )
                self._refresh_upscale_queue()
            elif event == "item_done":
                path, elapsed, outcome = value
                state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
                state["started"] = None
                state["elapsed"] = elapsed
                state["progress"] = 100
                if outcome[0] == "skipped":
                    state["status"] = "Already upscaled"
                else:
                    state["status"] = "Done"
                    self.upscale_status.setText(
                        "Saved {} · {} × {}".format(
                            outcome[1].name, outcome[2][0], outcome[2][1]
                        )
                    )
                self._refresh_arranged_upscale_options(path)
                self._refresh_upscale_queue()
                self._refresh_library_grid(self._current_library_path())
            elif event == "item_failed":
                path, elapsed, error = value
                state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
                state.update(status="Failed", progress=0, elapsed=elapsed, started=None, error=error)
                self.upscale_status.setText("Could not upscale {}: {}".format(path.name, error))
                self._refresh_upscale_queue()
            elif event == "item_cancelled":
                path, elapsed = value
                state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
                state.update(status="Cancelled", progress=0, elapsed=elapsed, started=None)
                self._refresh_upscale_queue()
            elif event == "overall":
                self.upscale_overall_progress.setValue(value)
            elif event == "batch_error":
                for path in self._upscale_queue_paths:
                    state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
                    if state["status"] == "Queued":
                        state.update(status="Failed", error=value)
                self._refresh_upscale_queue()
                engine = Engine(self.upscale_engine_selector.currentData())
                title = "Vulkan GPU AI failed to start" if engine in VULKAN_MODELS else "CPU AI failed to start"
                QMessageBox.critical(self, title, value)
            elif event == "install_progress":
                backend, progress = value
                self.upscale_overall_progress.setRange(0, 100)
                self.upscale_overall_progress.setValue(progress)
                is_vulkan = backend == "vulkan"
                progress_widget = self.settings_vulkan_progress if is_vulkan else self.settings_ai_progress
                status_widget = self.settings_vulkan_status if is_vulkan else self.settings_ai_status
                progress_widget.setValue(progress)
                label = "Vulkan GPU AI" if is_vulkan else "CPU AI"
                self.upscale_status.setText("Installing {} runtime… {}%".format(label, progress))
                status_widget.setText("Downloading and installing {}… {}%".format(label, progress))
                self._update_ai_install_status()
            elif event == "install_done":
                backend, result = value
                self._finish_ai_install(backend, result)
            elif event == "finished":
                self._finish_upscale_queue(value)
                return
        self._refresh_upscale_elapsed()

    def _refresh_arranged_upscale_options(self, source_path):
        normalized = os.path.normcase(os.path.abspath(source_path))
        card = next(
            (
                card
                for card in self.cards
                if os.path.normcase(os.path.abspath(card.path)) == normalized
            ),
            None,
        )
        if card is not None:
            if card.upscaled_path is None:
                upscaled_path = self.default_upscaled_path_for(source_path)
                if upscaled_path is not None:
                    self.snapshot()
                    card.upscaled_path = upscaled_path
            self.refresh_cards()

    def _refresh_upscale_elapsed(self):
        for row, path in enumerate(self._upscale_queue_paths):
            key = os.path.normcase(os.path.abspath(path))
            item = self.upscale_table.item(row, 3)
            if item:
                item.setText(self._elapsed_for_state(self._upscale_states[key]))

    def _finish_upscale_queue(self, result):
        succeeded, failed, cancelled = result
        if self._upscale_timer:
            self._upscale_timer.stop()
        self.upscale_cancel_button.setEnabled(False)
        self._upscale_worker = None
        self._refresh_upscale_queue()
        if cancelled:
            self.upscale_status.setText(
                "Cancelled · {} saved · {} failed.".format(succeeded, failed)
            )
        elif failed:
            self.upscale_status.setText(
                "Finished · {} saved · {} failed.".format(succeeded, failed)
            )
            QMessageBox.warning(
                self,
                "Some images could not be upscaled",
                "{} image(s) failed. See the queue for details.".format(failed),
            )
        else:
            self.upscale_status.setText(
                "Complete · {} image(s) saved; existing upscales were skipped.".format(succeeded)
            )

    def cancel_upscale(self):
        if self._upscale_worker_is_running():
            self._upscale_cancel.set()
            self.upscale_cancel_button.setEnabled(False)
            self.upscale_status.setText("Cancelling after the current image…")

    def _update_upscale_engine_hint(self, index):
        descriptions = {
            Engine.AI_GENERAL.value: "Real-ESRGAN general model; AI may alter fine text and details.",
            Engine.AI_ANIME.value: "Anime-tuned Real-ESRGAN model; inspect output before printing.",
            Engine.AI_ULTRASHARP.value: (
                "UltraSharp 4× model; tuned for detail and JPEG-artifact removal."
            ),
            Engine.AI_SPAN.value: (
                "NomosUni SPAN 4× model; a fast general-purpose model trained on varied "
                "resizing and JPEG degradation."
            ),
            Engine.AI_SPAN_HFA2K_2X.value: (
                "HFA2k LUDVAE SPAN 2× model; anime-focused with realistic image degradations."
            ),
            Engine.AI_VULKAN_GENERAL.value: (
                "Vulkan GPU RealESRGAN General x4 v3 model for general-purpose image upscaling."
            ),
            Engine.AI_VULKAN_ANIME.value: (
                "Vulkan GPU AnimeVideo v3 4× model for digital art and anime images."
            ),
            Engine.AI_VULKAN_NOMOS.value: (
                "Vulkan GPU Nomos8kSC 4× model for realistic images and JPEG restoration."
            ),
            Engine.AI_VULKAN_HFA2K.value: (
                "Vulkan GPU HFA2k 4× model tuned for anime artwork and high-frequency details."
            ),
        }
        value = self.upscale_engine.itemData(index)
        self.upscale_engine_hint.setText(descriptions.get(value, "Choose an image engine."))

    def _upscale_engine_changed(self, index):
        engine = Engine(self.upscale_engine_selector.itemData(index))
        scale_factor = scale_factor_for_engine(engine)
        variant = output_variant_for_engine(engine)
        for path in self._upscale_queue_paths:
            state = self._upscale_states[os.path.normcase(os.path.abspath(path))]
            if (
                state["status"] in ("Done", "Already upscaled")
                and not self.card_library.contains_upscaled(
                    path, scale_factor, variant
                )
            ):
                state.update(
                    status="Queued",
                    progress=0,
                    elapsed=None,
                    started=None,
                    error=None,
                )
        self._refresh_upscale_queue()
        self._update_ai_install_status()
        self._update_upscale_engine_hint(index)

    def _ai_engine_missing(self, installed=None):
        engine = Engine(self.upscale_engine_selector.currentData())
        if engine in VULKAN_MODELS:
            return not (
                is_vulkan_runtime_installed() if installed is None else installed
            )
        if engine not in AI_MODELS and engine not in SPANDREL_MODELS:
            return False
        return not (is_runtime_installed() if installed is None else installed)

    def _update_ai_install_status(self):
        cpu_installed = is_runtime_installed()
        vulkan_installed = is_vulkan_runtime_installed()
        if hasattr(self, "upscale_start_button"):
            if self._upscale_installing:
                label = "Vulkan GPU AI" if self._upscale_install_backend == "vulkan" else "CPU AI"
                self.upscale_start_button.setText("Installing {}…".format(label))
                self.upscale_start_button.setEnabled(False)
            elif self._ai_engine_missing():
                self.upscale_start_button.setText(
                    "AI engine missing — click to install"
                )
                self.upscale_start_button.setEnabled(
                    not self._upscale_worker_is_running()
                )
            else:
                self.upscale_start_button.setText("Upscale queued images")
                self.upscale_start_button.setEnabled(
                    bool(self._upscale_queue_paths)
                    and not self._upscale_worker_is_running()
                )
        if hasattr(self, "install_ai_button"):
            if self._upscale_installing and self._upscale_install_backend == "cpu":
                self.install_ai_button.setText("Installing CPU AI…")
            else:
                self.install_ai_button.setText(
                    "CPU AI installed" if cpu_installed else "Install CPU AI (~345 MB)"
                )
            self.install_ai_button.setEnabled(
                not cpu_installed
                and not self._upscale_worker_is_running()
                and not self._upscale_installing
            )
        if hasattr(self, "install_vulkan_ai_button"):
            if self._upscale_installing and self._upscale_install_backend == "vulkan":
                self.install_vulkan_ai_button.setText("Installing Vulkan GPU AI…")
            else:
                self.install_vulkan_ai_button.setText(
                    "Vulkan GPU AI installed"
                    if vulkan_installed
                    else "Install Vulkan GPU AI (~70 MB)"
                )
            self.install_vulkan_ai_button.setEnabled(
                not vulkan_installed
                and not self._upscale_worker_is_running()
                and not self._upscale_installing
            )
        if hasattr(self, "settings_ai_status") and cpu_installed:
            self.settings_ai_status.setText("CPU AI runtime and models are installed.")
        elif hasattr(self, "settings_ai_status") and not self._upscale_installing:
            self.settings_ai_status.setText(
                "Install local CPU AI models to enable AI upscaling."
            )
        if hasattr(self, "settings_vulkan_status") and vulkan_installed:
            self.settings_vulkan_status.setText(
                "Vulkan GPU runtime and models are installed."
            )
        elif hasattr(self, "settings_vulkan_status") and not self._upscale_installing:
            self.settings_vulkan_status.setText(
                "Install Vulkan GPU models to upscale with a compatible GPU."
            )

    def install_upscale_ai(self):
        self._begin_ai_installation(confirm=True, backend="cpu")

    def install_vulkan_upscale_ai(self):
        self._begin_ai_installation(confirm=True, backend="vulkan")

    def _begin_ai_installation(self, confirm=True, backend=None):
        engine = Engine(self.upscale_engine_selector.currentData())
        backend = backend or ("vulkan" if engine in VULKAN_MODELS else "cpu")
        installed = is_vulkan_runtime_installed() if backend == "vulkan" else is_runtime_installed()
        if self._upscale_worker_is_running() or self._upscale_installing or installed:
            self._update_ai_install_status()
            return
        if confirm:
            is_vulkan = backend == "vulkan"
            title = "Install Vulkan GPU AI engine" if is_vulkan else "Install CPU AI engine"
            message = (
                "Download the Vulkan GPU runtime and four model packs (about 70 MB)? "
                "Files stay local; inference uses a Vulkan-compatible GPU."
                if is_vulkan
                else "Install local CPU runtimes and download the Real-ESRGAN, UltraSharp, "
                "and SPAN models (about 345 MB)? Files stay local; inference uses your CPU."
            )
            if QMessageBox.question(
                self,
                title,
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
        self._upscale_cancel.clear()
        self._upscale_installing = True
        self._upscale_install_backend = backend
        self.upscale_cancel_button.setEnabled(True)
        progress_widget = self.settings_vulkan_progress if backend == "vulkan" else self.settings_ai_progress
        status_widget = self.settings_vulkan_status if backend == "vulkan" else self.settings_ai_status
        button = self.install_vulkan_ai_button if backend == "vulkan" else self.install_ai_button
        button.setEnabled(False)
        button.setText("Installing Vulkan GPU AI…" if backend == "vulkan" else "Installing CPU AI…")
        status_widget.setText(
            "Preparing Vulkan GPU AI installation…"
            if backend == "vulkan"
            else "Preparing CPU AI installation…"
        )
        progress_widget.setValue(0)
        self.upscale_overall_progress.setRange(0, 100)
        self.upscale_overall_progress.setValue(0)
        self._upscale_timer = QTimer(self)
        self._upscale_timer.timeout.connect(self._poll_upscale_events)
        self._upscale_timer.start(100)

        def install():
            try:
                installer = install_vulkan_runtime if backend == "vulkan" else install_runtime
                destination = installer(
                    progress=lambda value: self._upscale_events.put(
                        ("install_progress", (backend, value))
                    ),
                    cancel_event=self._upscale_cancel,
                )
            except OperationCancelled:
                result = (False, "Installation cancelled.")
            except (AIInstallError, OSError) as error:
                result = (False, str(error))
            else:
                result = (True, str(destination))
            self._upscale_events.put(("install_done", (backend, result)))

        self._upscale_worker = threading.Thread(target=install, daemon=True)
        self._upscale_worker.start()
        self._refresh_upscale_queue()

    def _finish_ai_install(self, backend, result):
        succeeded, message = result
        self._upscale_installing = False
        self._upscale_install_backend = None
        self._upscale_worker = None
        if self._upscale_timer:
            self._upscale_timer.stop()
        self.upscale_cancel_button.setEnabled(False)
        self._update_ai_install_status()
        self._refresh_upscale_queue()
        is_vulkan = backend == "vulkan"
        label = "Vulkan GPU AI" if is_vulkan else "CPU AI"
        status_widget = self.settings_vulkan_status if is_vulkan else self.settings_ai_status
        progress_widget = self.settings_vulkan_progress if is_vulkan else self.settings_ai_progress
        install_path = vulkan_runtime_directory() if is_vulkan else runtime_directory()
        if succeeded:
            self.upscale_status.setText("{} engine installed and ready.".format(label))
            self.upscale_overall_progress.setValue(100)
            progress_widget.setValue(100)
            status_widget.setText("{} runtime and models are installed.".format(label))
        elif message == "Installation cancelled.":
            self.upscale_status.setText(message)
            status_widget.setText(message)
        else:
            self.upscale_status.setText("{} installation failed.".format(label))
            status_widget.setText("{} installation failed.".format(label))
            QMessageBox.critical(
                self,
                "{} installation failed".format(label),
                "{}\n\nInstall location: {}".format(message, install_path),
            )

