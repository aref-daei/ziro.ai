class NetworkError(RuntimeError):
    """Raised when a network operation fails."""


class TranscriptionError(RuntimeError):
    """Raised when audio transcription fails."""


class TranslationError(RuntimeError):
    """Raised when text translation fails."""


class RegistryError(RuntimeError):
    """Raised when a service registry configuration is missing or invalid."""


class OperationCancelled(Exception):
    """Raised inside long-running steps when the user pressed Stop."""
