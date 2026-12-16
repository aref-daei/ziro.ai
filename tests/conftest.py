import os

# Qt must not need a display in tests
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture(scope="session")
def app():
    """ONE QApplication for the whole run.

    A QCoreApplication created earlier (e.g. by a non-GUI test) would make
    every later widget test fail, so no test may create its own application:
    they all use this fixture, whatever the execution order.
    """
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def shown(app):
    """Texts of message boxes that would have been displayed."""
    return []


@pytest.fixture
def window(app, tmp_path, monkeypatch, shown):
    from PySide6.QtWidgets import QMessageBox

    import assets.assets_rc  # noqa: F401
    from core.paths import PATHS

    for key in ("temp", "output"):
        (tmp_path / key).mkdir()
        monkeypatch.setitem(PATHS, key, tmp_path / key)
    # never block on modal dialogs in tests
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))

    from gui.main_window import MainWindow

    w = MainWindow()
    w.show()
    yield w
    w._closing = True
    w.close()
