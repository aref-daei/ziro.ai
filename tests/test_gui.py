import time

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

import assets.assets_rc  # noqa: F401
import workers.processing_worker as pw
from core.app_config import AppConfig
from core.queue_status import QueueStatus
from tests.test_worker import FakeExtractor, make_registry  # reuse fakes


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    from core.paths import PATHS
    for key in ("temp", "output"):
        (tmp_path / key).mkdir()
        monkeypatch.setitem(PATHS, key, tmp_path / key)
    # never block on modal dialogs in tests
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    from gui.main_window import MainWindow
    w = MainWindow(); w.show()
    yield w
    w._closing = True
    w.close()


shown: list = []


def cfg(target="fa", key="", translator="google"):
    return AppConfig(("", False), (target, True), ("whisper", "base"),
                     (translator, key), "cpu", True)


def wait(app, cond, timeout=10):
    t0 = time.time()
    while not cond() and time.time() - t0 < timeout:
        app.processEvents(); time.sleep(0.01)
    assert cond(), "timed out"


def test_window_builds_and_stylesheets_load_in_stable_order(window):
    assert window.minimumWidth() == 1000
    assert "QueueRow" in window.styleSheet() and "FileRow" in window.styleSheet()
    # sorted -> bottombar.qss comes first, window.qss last
    assert window.styleSheet().index("#Stop") < window.styleSheet().index("QMainWindow")


def test_empty_deepl_key_is_rejected_before_starting(window):
    shown.clear()
    window._on_start_processing(cfg(translator="deepl", key=" "), ["/x/a.mp4"])
    assert window.worker_thread is None and "DeepL" in shown[0]


def test_offline_blocks_only_when_translation_is_needed(window):
    shown.clear()
    window._on_internet_checked(False)
    assert window._validate_config(cfg("fa")) is not None
    assert window._validate_config(cfg("en")) is None   # English target works offline


def test_queue_updates_happen_on_gui_thread_and_errors_are_shown(app, window, monkeypatch):
    shown.clear()
    import threading

    import gui.widgets.queue as queue_module

    # Observe the thread the *real* queue code runs in, without replacing the
    # connected slot (replacing a slot after class creation changes how Qt
    # resolves the receiver and would invalidate the test). Icon creation is
    # exactly the kind of GUI work that must never happen off the GUI thread.
    on_gui_thread = []
    real_icon = queue_module.qta.icon
    def spy_icon(*a, **k):
        on_gui_thread.append(threading.current_thread() is threading.main_thread())
        return real_icon(*a, **k)
    monkeypatch.setattr(queue_module.qta, "icon", spy_icon)

    monkeypatch.setattr(pw, "ServiceRegistry",
                        make_registry(extractor=FakeExtractor(fail_for=("bad",))))
    window._on_start_processing(cfg(), ["/v/bad.mp4", "/v/good.mp4"])
    wait(app, lambda: window.worker_thread is None and bool(shown))

    assert len(on_gui_thread) > 4 and all(on_gui_thread), \
        "queue must only be touched from the GUI thread"
    rows = window.queue._rows
    assert rows["/v/bad.mp4"]._status == QueueStatus.FAILED
    assert "No audio stream" in rows["/v/bad.mp4"].status_text.toolTip()
    assert rows["/v/good.mp4"]._status == QueueStatus.DONE
    assert window.bottom.stop_btn.isEnabled() is False


def test_second_start_while_running_is_ignored(app, window, monkeypatch):
    import threading
    gate = threading.Event()
    class Slow(FakeExtractor):
        def extract(self, v, out_dir=None):
            gate.wait(5); return super().extract(v, out_dir)
    monkeypatch.setattr(pw, "ServiceRegistry", make_registry(extractor=Slow()))
    window._on_start_processing(cfg("en"), ["/v/a.mp4"])
    first = window.worker_thread
    window._on_start_processing(cfg("en"), ["/v/a.mp4"])
    assert window.worker_thread is first            # no second worker
    gate.set()
    wait(app, lambda: window.worker_thread is None)


def test_close_while_processing_stops_the_worker_cleanly(app, window, monkeypatch):
    import threading
    gate = threading.Event()
    class Slow(FakeExtractor):
        def extract(self, v, out_dir=None):
            gate.wait(5); return super().extract(v, out_dir)
    monkeypatch.setattr(pw, "ServiceRegistry", make_registry(extractor=Slow()))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    window._on_start_processing(cfg("en"), ["/v/a.mp4", "/v/b.mp4"])
    wait(app, lambda: window.worker is not None)
    threading.Timer(0.3, gate.set).start()
    assert window.close() is True                    # waited for the thread, no crash
    assert window.worker_thread is None or not window.worker_thread.isRunning()
