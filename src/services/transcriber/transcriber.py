from collections.abc import Callable

from .interfaces import Transcriber


class TranscriberService:
    def __init__(self, provider: Transcriber):
        self.provider = provider

    def transcribe(
        self,
        audio_path: str,
        language: str | None,
        on_progress: Callable[[float], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> dict:
        """Convert voice to text"""
        return self.provider.transcribe(audio_path, language, on_progress, should_stop)

    def get_segments(self, transcription_result: dict) -> list[dict]:
        """Extract segments with scheduling"""
        return self.provider.get_segments(transcription_result)
