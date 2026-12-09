from abc import ABC, abstractmethod
from collections.abc import Callable


class Transcriber(ABC):

    @abstractmethod
    def transcribe(
        self,
        audio_path: str,
        language: str | None,
        on_progress: Callable[[float], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> dict:
        """`on_progress` receives a fraction in [0, 1]; `should_stop()` is
        polled between segments and must make the call raise
        OperationCancelled when it returns True."""

    @abstractmethod
    def get_segments(self, transcription_result: dict) -> list[dict]:
        pass
