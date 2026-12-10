import os
import platform
import sys
from pathlib import Path

from .constants import PROJECT_NAME


def _get_app_paths():
    if getattr(sys, "frozen", False):
        # PyInstaller mode
        base_dir = Path(sys._MEIPASS)  # type: ignore
        app_data = Path.home() / f".{PROJECT_NAME.lower()}"
        output = Path.home() / "Videos" / PROJECT_NAME

        # Remove old app data directories and files if they exist
        if platform.system() == "Windows":
            legacy_data = Path(os.getenv("APPDATA")) / PROJECT_NAME  # type: ignore
            if legacy_data.exists():
                try:
                    legacy_data.rmdir()
                except OSError:
                    pass
        elif platform.system() == "Darwin":
            legacy_data = Path.home() / "Library" / "Application Support" / PROJECT_NAME
            if legacy_data.exists():
                try:
                    legacy_data.rmdir()
                except OSError:
                    pass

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
