"""Single source of truth for the languages the UI offers."""

# {"Display name": ("code", is_rtl)}
LANGUAGES = {
    "Persian": ("fa", True),
    "English": ("en", False),
    "French": ("fr", False),
    "Chinese": ("zh", False),
    "Hindi": ("hi", False),
    "Spanish": ("es", False),
    "Arabic": ("ar", True),
    "Bengali": ("bn", False),
    "Portuguese": ("pt", False),
    "Russian": ("ru", False),
    "Japanese": ("ja", False),
}

# Matroska expects ISO 639-2 three-letter codes. FFmpeg writes the
# bibliographic (B) variants, so we use those too.
ISO639_2 = {
    "fa": "per",
    "en": "eng",
    "fr": "fre",
    "zh": "chi",
    "hi": "hin",
    "es": "spa",
    "ar": "ara",
    "bn": "ben",
    "pt": "por",
    "ru": "rus",
    "ja": "jpn",
}

_NAME_BY_CODE = {code: name for name, (code, _rtl) in LANGUAGES.items()}


def iso639_2(code: str) -> str:
    """'fa' -> 'per'. Unknown codes are returned unchanged."""
    return ISO639_2.get(code, code)


def language_name(code: str) -> str:
    """'fa' -> 'Persian'. Unknown codes fall back to the upper-cased code."""
    return _NAME_BY_CODE.get(code, code.upper())
