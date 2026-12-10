"""File/folder pickers that open where the user last was.

Order of the start directory: last used folder -> the system "Videos"
folder -> the home directory. (Passing an empty path makes the OS fall back
to the working directory, i.e. the install folder for an installed app.)
"""

from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths
from PySide6.QtWidgets import QFileDialog, QWidget

from core.media import VIDEO_FILE_FILTER
from core.paths import PATHS

_LAST_DIR_KEY = "dialogs/last_dir"


def _settings() -> QSettings:
    return QSettings(str(PATHS["config"] / "ui.ini"), QSettings.Format.IniFormat)


def start_directory() -> str:
    saved = _settings().value(_LAST_DIR_KEY, "", type=str)
    if isinstance(saved, str) and saved and Path(saved).is_dir():
        return saved

    for location in (
        QStandardPaths.StandardLocation.MoviesLocation,
        QStandardPaths.StandardLocation.HomeLocation,
    ):
        candidate = QStandardPaths.writableLocation(location)
        if candidate and Path(candidate).is_dir():
            return candidate
    return str(Path.home())


def remember_directory(path: str) -> None:
    """Remember `path` (or its parent, if it is a file) for the next dialog."""
    p = Path(path)
    directory = p if p.is_dir() else p.parent
    _settings().setValue(_LAST_DIR_KEY, str(directory))


def pick_video_files(parent: QWidget, title: str = "Select video files") -> list[str]:
    files, _ = QFileDialog.getOpenFileNames(
        parent, title, start_directory(), f"{VIDEO_FILE_FILTER};;All Files (*)"
    )
    if files:
        remember_directory(files[0])
    return files


def pick_folder(parent: QWidget, title: str = "Select a folder") -> str:
    folder = QFileDialog.getExistingDirectory(parent, title, start_directory())
    if folder:
        remember_directory(folder)
    return folder
