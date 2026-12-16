"""Which files count as videos, and how to gather them from files/folders."""

from collections.abc import Iterable
from pathlib import Path

VIDEO_EXTENSIONS = (
    ".mp4",
    ".mkv",
    ".mov",
    ".avi",
    ".webm",
    ".flv",
    ".wmv",
    ".m4v",
    ".mpg",
    ".mpeg",
    ".3gp",
)
VIDEO_FILE_FILTER = "Video Files (" + " ".join(f"*{e}" for e in VIDEO_EXTENSIONS) + ")"


def is_video_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def collect_videos(paths: Iterable[str | Path]) -> list[str]:
    """Expand files and folders (one level, name-sorted) into a de-duplicated
    list of video paths. Unreadable entries are skipped silently."""
    result: list[str] = []
    seen: set[str] = set()

    for raw in paths:
        path = Path(raw)
        try:
            if path.is_dir():
                candidates = sorted(
                    (c for c in path.iterdir() if c.is_file()),
                    key=lambda c: c.name.lower(),
                )
            elif path.is_file():
                candidates = [path]
            else:
                continue
        except OSError:  # permission denied, vanished network share, ...
            continue

        for candidate in candidates:
            key = str(candidate)
            if is_video_file(candidate) and key not in seen:
                seen.add(key)
                result.append(key)
    return result
