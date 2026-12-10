import yaml

from .paths import PATHS

# Default settings
DEBUG = False
MAX_TRANSLATION_LENGTH = 512
BATCH_SIZE = 8  # texts per offline-translation request
API_BATCH_SIZE = 25  # texts per online-translation request
MAX_WORKERS = 3
AUDIO_RATE = 16000
MAX_SUBTITLE_LENGTH = 42

_DEFAULTS = {
    "DEBUG": DEBUG,
    "MAX_TRANSLATION_LENGTH": MAX_TRANSLATION_LENGTH,
    "BATCH_SIZE": BATCH_SIZE,
    "API_BATCH_SIZE": API_BATCH_SIZE,
    "MAX_WORKERS": MAX_WORKERS,
    "AUDIO_RATE": AUDIO_RATE,
    "MAX_SUBTITLE_LENGTH": MAX_SUBTITLE_LENGTH,
}


def _valid(value, default) -> bool:
    """A value is accepted only if it has the same type as its default
    (and positive, for integers)."""
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool) and value > 0
    return isinstance(value, type(default))


def load_config(path) -> dict:
    """Read the YAML config, tolerating missing/empty/corrupt files and
    wrong value types. Always returns a complete settings dict."""
    config = dict(_DEFAULTS)

    if not path.exists():
        try:
            with open(path, "w", encoding="utf-8") as f:
                yaml.dump(_DEFAULTS, f)
        except OSError:
            pass
        return config

    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except (yaml.YAMLError, OSError):
        return config

    if not isinstance(data, dict):  # empty file -> None, or a list/scalar
        return config

    for key, default in _DEFAULTS.items():
        if key in data and _valid(data[key], default):
            config[key] = data[key]
    return config


_config = load_config(PATHS["config"] / "config.yml")

DEBUG = _config["DEBUG"]
MAX_TRANSLATION_LENGTH = _config["MAX_TRANSLATION_LENGTH"]
BATCH_SIZE = _config["BATCH_SIZE"]
API_BATCH_SIZE = _config["API_BATCH_SIZE"]
MAX_WORKERS = _config["MAX_WORKERS"]
AUDIO_RATE = _config["AUDIO_RATE"]
MAX_SUBTITLE_LENGTH = _config["MAX_SUBTITLE_LENGTH"]
