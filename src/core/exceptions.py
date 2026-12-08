class NetworkError(RuntimeError):
    pass


class TranscriptionError(RuntimeError):
    pass


class TranslationError(RuntimeError):
    pass


class RegistryError(RuntimeError):
    pass


class OperationCancelled(Exception):
    """Raised inside long-running steps when the user pressed Stop."""
