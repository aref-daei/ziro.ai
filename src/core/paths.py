import os
import platform
import shutil
import sys
from pathlib import Path

from .constants import PROJECT_NAME


def _legacy_data_dir() -> Path | None:
    """Where earlier versions kept their data on Windows/macOS (None on Linux,
    which already used ~/.ziro.ai)."""
    system = platform.system()
    if system == "Windows":
        appdata = os.getenv("APPDATA")
        return Path(appdata) / PROJECT_NAME if appdata else None
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / PROJECT_NAME
    return None


def _migrate_legacy_data(legacy: Path | None, new: Path) -> None:
    """Move data from the old location to the new one."""
    if legacy is None or not legacy.is_dir() or legacy == new:
        return

    try:
        new.mkdir(parents=True, exist_ok=True)
        for item in legacy.iterdir():
            target = new / item.name
            if not target.exists():
                shutil.move(str(item), str(target))
        legacy.rmdir()  # only succeeds if everything was moved
    except OSError:
        pass


def _get_app_paths():
    if getattr(sys, "frozen", False):
        # PyInstaller mode
        base_dir = Path(sys._MEIPASS)  # type: ignore
        app_data = Path.home() / f".{PROJECT_NAME.lower()}"
        output = Path.home() / "Videos" / PROJECT_NAME

        _migrate_legacy_data(_legacy_data_dir(), app_data)

    else:
        # Development mode
        base_dir = Path(__file__).parent.parent
        app_data = base_dir.parent / "Data"
        output = app_data / "output"

    paths = {
        "base": base_dir,
        "styles": base_dir / "assets" / "styles",
        "icons": base_dir / "assets" / "icons",
        "app_data": app_data,
        "config": app_data / "config",
        "models": app_data / "models",
        "logs": app_data / "logs",
        "temp": app_data / "temp",
        "output": output,
    }

    for key in ["config", "logs", "temp", "output"]:
        paths[key].mkdir(parents=True, exist_ok=True)

    return paths


PATHS = _get_app_paths()
