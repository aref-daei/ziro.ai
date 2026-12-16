import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication, QFileDialog

import assets.assets_rc  # noqa: F401
from core.media import collect_videos, is_video_file
from core.paths import PATHS

# ------------------------------------------------------------ collect_videos


def make_tree(tmp_path):
    (tmp_path / "B.MP4").write_bytes(b"x")
    (tmp_path / "a.mkv").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "deep.mp4").write_bytes(b"x")  # not recursive
    return tmp_path


def test_collect_videos_folder_file_dedupe_and_order(tmp_path):
    root = make_tree(tmp_path)
    got = collect_videos(
        [root, root / "a.mkv", root / "notes.txt", root / "missing.mp4"]
    )
    assert [Path(p).name for p in got] == ["a.mkv", "B.MP4"]  # sorted, no dupes, no txt
    assert is_video_file("X.MOV") and not is_video_file("x.txt")


# ----------------------------------------------------------- dialog directory


@pytest.fixture
def dialog_env(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    monkeypatch.setitem(PATHS, "config", cfg)
    calls = {}

    def fake_open(parent, title, directory, filt):
        calls["dir"] = directory
        return (calls.get("result", []), "")

    def fake_dir(parent, title, directory):
        calls["dir"] = directory
        return calls.get("folder", "")

    monkeypatch.setattr(QFileDialog, "getOpenFileNames", staticmethod(fake_open))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(fake_dir))
    return calls


def test_first_run_never_starts_in_the_install_dir(dialog_env):
    from gui import file_dialogs as fd

    fd.pick_video_files(None)
    start = dialog_env["dir"]
    assert start and Path(start).is_dir()
    assert Path(start) != Path.cwd() or Path(start) == Path.home()
    assert Path(start) == Path(fd.start_directory())


def test_dialog_remembers_last_folder_and_falls_back_when_deleted(dialog_env, tmp_path):
    from gui import file_dialogs as fd

    movies = tmp_path / "movies"
    movies.mkdir()
    video = movies / "x.mp4"
    video.write_bytes(b"x")

    dialog_env["result"] = [str(video)]
    fd.pick_video_files(None)  # user picks a file
    fd.pick_video_files(None)  # next time: same folder
    assert Path(dialog_env["dir"]) == movies

    dialog_env["folder"] = str(tmp_path)  # folder picker also remembers
    fd.pick_folder(None)
    fd.pick_folder(None)
    assert Path(dialog_env["dir"]) == tmp_path

    import shutil

    shutil.rmtree(tmp_path / "movies")
    fd.remember_directory(str(movies / "x.mp4"))  # now points to a deleted folder
    assert Path(fd.start_directory()).is_dir()  # falls back instead of failing


# ---------------------------------------------------------------- drag & drop


def _mime(*paths):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return m


def _drop(widget, mime):
    pos = QPointF(10, 10)
    enter = QDragEnterEvent(
        pos.toPoint(),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, enter)
    drop = QDropEvent(
        pos,
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, drop)
    return enter.isAccepted()


def test_drop_files_and_folder_adds_only_videos(window, tmp_path):
    root = make_tree(tmp_path)
    other = tmp_path / "c.mov"
    other.write_bytes(b"x")
    accepted = _drop(window, _mime(root, other, root / "notes.txt"))
    assert accepted
    names = sorted(Path(p).name for p in window.sidebar.all_files())
    assert names == ["B.MP4", "a.mkv", "c.mov"]
    assert not window.drop_overlay.isVisible()  # hidden again after drop


def test_drop_on_a_child_widget_bubbles_up_to_the_window(window, tmp_path):
    root = make_tree(tmp_path)
    assert _drop(window.sidebar, _mime(root / "a.mkv"))
    assert [Path(p).name for p in window.sidebar.all_files()] == ["a.mkv"]


def test_drag_of_unrelated_files_is_rejected_and_same_video_not_duplicated(
    window, tmp_path
):
    root = make_tree(tmp_path)
    assert not _drop(window, _mime(root / "notes.txt"))
    assert window.sidebar.all_files() == []
    _drop(window, _mime(root / "a.mkv"))
    _drop(window, _mime(root / "a.mkv"))
    # same path via the dialog style ("/" separators) must not add a second row
    window.sidebar.add_file(str(root / "a.mkv").replace("\\", "/"))
    assert len(window.sidebar.all_files()) == 1


def test_overlay_shows_on_drag_enter_and_hides_on_leave(window, tmp_path):
    root = make_tree(tmp_path)
    mime = _mime(root / "a.mkv")  # keep alive: QDragEnterEvent does not own it
    enter = QDragEnterEvent(
        QPointF(5, 5).toPoint(),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(window, enter)
    assert window.drop_overlay.isVisible()
    assert window.drop_overlay.geometry() == window.centralWidget().rect()
    from PySide6.QtGui import QDragLeaveEvent

    QApplication.sendEvent(window, QDragLeaveEvent())
    assert not window.drop_overlay.isVisible()


def test_preview_hides_video_surface_until_a_real_frame_exists(app, tmp_path):
    from gui.widgets.preview import PreviewPanel
    from tests.helpers import make_video

    video = tmp_path / "v.mp4"
    make_video(video)
    panel = PreviewPanel("Preview")
    panel.resize(500, 400)
    panel.show()
    assert panel.stage.currentWidget() is panel.empty_label  # nothing picked yet

    seen_valid_at_switch = []

    def on_switch(_i):
        if panel.stage.currentWidget() is panel.video_widget:
            seen_valid_at_switch.append(
                panel.video_widget.video_sink.videoFrame().isValid()
            )

    panel.stage.currentChanged.connect(on_switch)

    panel.load_video(str(video))
    # The garbage bug: the surface was shown right here, before any frame.
    assert panel.stage.currentWidget() is panel.empty_label
    assert not panel.video_widget.isVisible()

    t0 = time.time()
    while (
        time.time() - t0 < 10
        and panel.stage.currentWidget() is panel.empty_label
        and panel.player.error() == QMediaPlayer.Error.NoError
    ):
        app.processEvents()
        time.sleep(0.01)

    if panel.player.error() != QMediaPlayer.Error.NoError:
        pytest.skip(
            "no usable Qt media backend in this environment: "
            f"{panel.player.errorString()}"
        )

    assert panel.stage.currentWidget() is panel.video_widget  # frame arrived
    assert seen_valid_at_switch == [True]  # ...and only then
    assert (
        panel.player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    )  # no autoplay

    # loading another file goes straight back to the placeholder
    panel.load_video(str(video))
    assert panel.stage.currentWidget() is panel.empty_label
    panel.player.stop()
    panel.close()
