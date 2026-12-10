from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
)
from PySide6.QtNetwork import QNetworkInformation
from PySide6.QtWidgets import (
    QMainWindow,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.app_checker import AppChecker
from core.app_config import AppConfig
from core.constants import PROJECT_LATEST_RELEASE_URL, PROJECT_VERSION
from core.media import collect_videos, is_video_file
from core.paths import PATHS
from logger import Logger
from workers.processing_worker import ProcessingWorker

from .widgets import (
    BottomBar,
    DropOverlay,
    FramelessResizeMixin,
    InspectorPanel,
    PreviewPanel,
    QueuePanel,
    SidebarPanel,
    TitleBar,
)


class MainWindow(FramelessResizeMixin, QMainWindow):
    notification = Signal(str)
    process_started = Signal()
    process_finished = Signal()

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Ziro.ai")
        self.resize(1280, 720)
        self.setMinimumSize(1000, 600)
        self.logger = Logger()
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAcceptDrops(True)

        # =====================================================
        # Stage
        # =====================================================

        central = QWidget()
        self.setCentralWidget(central)
        self.drop_overlay = None  # created after the layout, so it sits on top

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # =====================================================
        # Title Bar
        # =====================================================

        self.title_bar = title_bar = TitleBar(self)
        root_layout.addWidget(title_bar)

        # =====================================================
        # Main Area
        # =====================================================

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(8, 8, 8, 8)
        content_layout.setSpacing(8)
        root_layout.addWidget(content)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # ---------- Left ----------
        self.sidebar = sidebar = SidebarPanel("Files", 300, 400)
        splitter.addWidget(sidebar)

        # ---------- Center ----------
        self.preview = preview = PreviewPanel("Preview")
        splitter.addWidget(preview)

        # ---------- Right ----------
        inspector = InspectorPanel(self, "Properties", 320, 420)
        splitter.addWidget(inspector)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)

        content_layout.addWidget(splitter)

        # =====================================================
        # Queue / Progress
        # =====================================================

        self.queue = QueuePanel("Queue / Progress")
        self.queue.setFixedHeight(160)

        content_layout.addWidget(self.queue)

        # =====================================================
        # Bottom Toolbar
        # =====================================================

        self.bottom = BottomBar(self)

        content_layout.addWidget(self.bottom)

        # =====================================================
        # Connects
        # =====================================================

        self.app_checker = AppChecker()
        self.drop_overlay = DropOverlay(central)

        title_bar.open_file_requested.connect(self._on_files_opened)
        title_bar.open_folder_requested.connect(self._on_folder_opened)

        title_bar.check_updates_requested.connect(self.app_checker.check_for_update)
        self.app_checker.update_checked.connect(self._on_update_checked)
        self.app_checker.update_check_failed.connect(self._on_update_check_failed)

        self.app_checker.internet_checked.connect(self._on_internet_checked)
        sidebar.file_selected.connect(preview.load_video)
        sidebar.file_removed.connect(self._on_file_removed)

        inspector.start_processing.connect(
            lambda app_config: self._on_start_processing(
                app_config, sidebar.selected_files()
            )
        )

        self.worker = None
        self.worker_thread = None
        self._errors: list[tuple[str, str, str]] = []
        self._closing = False
        self.bottom.stop_requested.connect(self._on_stop_requested)

        # Notification ========================================
        self._offline = False
        self._setup_connectivity()

        # =====================================================
        # Apply StyleCheat & Frameless Resize
        # =====================================================

        self._apply_theme()
        self.enable_frameless_resize()

    def _apply_theme(self, theme: str = "dark") -> None:
        theme_dir = PATHS["styles"] / theme
        if not theme_dir.exists():
            return

        style_sheets = []
        for stylesheet_path in sorted(theme_dir.glob("*.qss")):
            with open(stylesheet_path, encoding="utf-8") as f:
                style_sheets.append(f.read())

        if style_sheets:
            self.setStyleSheet("\n".join(style_sheets))

    def center_on_screen(self, screen_geometry) -> None:
        self.move(
            screen_geometry.center().x() - self.width() // 2,
            screen_geometry.center().y() - self.height() // 2,
        )

    # ------------------------------------------------------- connectivity

    def _setup_connectivity(self) -> None:
        """Track connectivity without polling a third-party site every second."""
        self._net_info = None
        self.timer = None
        if QNetworkInformation.loadDefaultBackend():
            self._net_info = QNetworkInformation.instance()
            self._net_info.reachabilityChanged.connect(self._on_reachability_changed)
            self._on_reachability_changed(self._net_info.reachability())
        else:
            # No OS backend available: fall back to a slow poll.
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.app_checker.check_for_internet)
            self.timer.start(30_000)

    def _on_reachability_changed(self, reachability) -> None:
        R = QNetworkInformation.Reachability
        self._on_internet_checked(reachability not in (R.Disconnected, R.Local))

    def _on_internet_checked(self, has_access: bool) -> None:
        self._offline = not has_access
        self.notification.emit("" if has_access else "No internet access")

    def _on_update_checked(self, has_update: bool) -> None:
        if not has_update:
            QMessageBox.information(
                self,
                "No Update Available",
                f"You are using the latest version ({PROJECT_VERSION}).",
            )
            return

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Update Available")
        box.setText(
            f"Version {self.app_checker.latest_version} is available "
            f"(you have {PROJECT_VERSION})."
        )
        download = box.addButton("Download", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is download:
            QDesktopServices.openUrl(QUrl(PROJECT_LATEST_RELEASE_URL))

    def _on_update_check_failed(self) -> None:
        # A failed check must not look like "you are up to date".
        QMessageBox.warning(
            self,
            "Update check failed",
            "Could not check for updates. Check your internet connection "
            "and try again.",
        )

    # ------------------------------------------------------- adding files

    def _on_file_removed(self, path: str) -> None:
        # Only reset the preview if the removed file is the one being shown
        if self.preview.current_file == path:
            self.preview.clear_preview()

    def _on_files_opened(self, paths: list[str]) -> None:
        self.sidebar.add_files(paths)

    def _on_folder_opened(self, folder: str) -> None:
        self.sidebar.add_files(collect_videos([folder]))

    @staticmethod
    def _local_paths(mime) -> list[str]:
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        # Accept only drags that contain a video or a folder, so the cursor
        # shows "not allowed" for anything else.
        if event.mimeData().hasUrls() and any(
            Path(p).is_dir() or is_video_file(p)
            for p in self._local_paths(event.mimeData())
        ):
            event.acceptProposedAction()
            self.drop_overlay.show_overlay()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.drop_overlay.hide_overlay()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        self.drop_overlay.hide_overlay()
        self.sidebar.add_files(collect_videos(self._local_paths(event.mimeData())))
        event.acceptProposedAction()

    # ------------------------------------------------------------ processing

    def _is_processing(self) -> bool:
        return self.worker_thread is not None

    def _on_stop_requested(self) -> None:
        # request_stop() only sets a threading.Event - safe to call directly
        # from the main thread, no queued-connection timing issues here.
        if self.worker is not None:
            self.worker.request_stop()

    def _validate_config(self, config: AppConfig) -> str | None:
        """Return a message if processing cannot start, else None. Checks
        everything we can know up-front, before any expensive work."""
        needs_translation = config.target_language[0] != "en"
        if needs_translation:
            if self._offline:
                return (
                    "Translation needs an internet connection, "
                    "but you appear to be offline."
                )
            if config.translator[0] == "deepl" and not config.translator[1].strip():
                return (
                    "Enter your DeepL authentication key, "
                    "or choose another translation model."
                )
        return None

    def _on_start_processing(
        self, config: AppConfig, selected_files: list[str]
    ) -> None:
        if self._is_processing() or not selected_files:
            return

        problem = self._validate_config(config)
        if problem:
            QMessageBox.information(self, "There is a Problem!", problem)
            return

        self._errors.clear()
        self.worker_thread = QThread()
        self.worker = ProcessingWorker(config, selected_files)
        self.worker.moveToThread(self.worker_thread)

        self.queue.start_queue(selected_files)

        # NOTE: connect to bound methods / signals, never to lambdas.
        # A lambda has no receiver object, so Qt runs it in the *emitting*
        # (worker) thread - touching widgets from there is undefined behaviour.
        self.worker_thread.started.connect(self.worker.run)

        self.worker.process_started.connect(self.process_started)
        self.worker.status.connect(self.queue.set_status)
        self.worker.progress.connect(self.queue.set_progress)
        self.worker.error.connect(self._on_worker_error)
        self.worker.process_finished.connect(self._on_process_finished)

        self.worker.process_finished.connect(self.worker_thread.quit)
        self.worker.process_finished.connect(self.worker.deleteLater)

        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.finished.connect(self._on_worker_finished)

        self.worker_thread.start()

    def _on_worker_error(self, video_path: str, title: str, message: str) -> None:
        self.queue.set_error(video_path, f"{title}\n{message}")
        self._errors.append((Path(video_path).name, title, message))

    def _on_process_finished(self) -> None:
        self.process_finished.emit()
        if self._errors and not self._closing:
            shown = self._errors[:3]
            lines = [f"{name}: {title}" for name, title, _ in shown]
            if len(self._errors) > len(shown):
                lines.append(f"... and {len(self._errors) - len(shown)} more")
            first = self._errors[0]
            QMessageBox.warning(
                self,
                "Some files failed",
                "\n".join(lines) + f"\n\n{first[2]}\n\n"
                "Hover over a failed item in the queue for details.",
            )
        self._errors.clear()

    def _on_worker_finished(self) -> None:
        self.worker = None
        self.worker_thread = None

    # ----------------------------------------------------------- window events

    def closeEvent(self, event: QCloseEvent) -> None:
        """Never destroy a running QThread: ask, stop the worker, and wait."""
        if self._is_processing():
            answer = QMessageBox.question(
                self,
                "Processing in progress",
                "Subtitles are still being generated. Stop and quit?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

            self._closing = True
            if self.worker is not None:
                self.worker.request_stop()
            thread = self.worker_thread
            if thread is not None and not thread.wait(15_000):
                # Last resort, e.g. stuck while loading/muxing (not cancellable).
                self.logger.error("Worker did not stop in time; terminating it.")
                thread.terminate()
                thread.wait()

        event.accept()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            # Keep the maximize/restore icon right when the state is changed
            # by Win+Up, snapping, double-click, etc.
            self.title_bar.sync_maximize_icon()
