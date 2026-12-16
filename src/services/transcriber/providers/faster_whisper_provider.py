from collections.abc import Callable
from enum import Enum

from faster_whisper import WhisperModel

from core.exceptions import NetworkError, OperationCancelled, TranscriptionError
from core.paths import PATHS

from ..interfaces import Transcriber


def _is_network_error(exc: BaseException) -> bool:
    """huggingface_hub raises different exception types depending on its
    version (requests/httpx/own errors), so match by class name."""
    markers = (
        "ConnectionError",
        "ConnectError",
        "Timeout",
        "LocalEntryNotFound",
        "TransportError",
        "OfflineModeIsEnabled",
    )
    while exc is not None:
        if any(m in c.__name__ for c in type(exc).__mro__ for m in markers):
            return True
        next_exc = exc.__cause__ or exc.__context__
        if next_exc is None:
            break
        exc = next_exc
    return False


class FasterWhisperTranscriber(Transcriber):
    """Speech to text conversion with Faster Whisper"""

    class Variant(Enum):
        TINY = "tiny"
        BASE = "base"
        SMALL = "small"
        MEDIUM = "medium"
        LARGE = "large"
        TURBO = "turbo"

    def __init__(self, variant: Variant, device: str = "auto") -> None:
        model_dir = PATHS["models"] / "whisper"
        model_dir.mkdir(parents=True, exist_ok=True)
        compute_type = {"cpu": "int8", "cuda": "float16", "auto": "float32"}

        try:
            self._model = WhisperModel(
                variant.value,
                device=device,
                download_root=str(model_dir),
                compute_type=compute_type.get(device, "float32"),
            )

        except Exception as e:
            if _is_network_error(e):
                raise NetworkError(f"Could not download the Whisper model: {e}") from e
            raise TranscriptionError(
                f"Whisper model loading failed with error: {e}"
            ) from e

    def transcribe(
        self,
        audio_path: str,
        language: str | None,
        on_progress: Callable[[float], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> dict:
        try:
            segments_iter, info = self._model.transcribe(
                audio=audio_path,
                task="translate",
                word_timestamps=False,
                language=language,
                # Skip silence/music: far fewer hallucinated subtitles
                vad_filter=True,
                condition_on_previous_text=False,
            )

            # faster-whisper decodes lazily: iterating here (instead of
            # list(...)) lets us report progress and honour Stop.
            segments = []
            duration = info.duration or 0.0
            for segment in segments_iter:
                if should_stop and should_stop():
                    raise OperationCancelled()
                segments.append(segment)
                if on_progress and duration > 0:
                    on_progress(min(segment.end / duration, 1.0))

            if on_progress:
                on_progress(1.0)
            return {"segments": segments, "info": info}

        except OperationCancelled:
            raise

        except Exception as e:
            raise TranscriptionError(f"Transcription failed with error: {e}") from e

    def get_segments(self, transcription_result: dict) -> list[dict]:
        segments = []

        for segment in transcription_result["segments"]:
            segments.append(
                {
                    "text": segment.text.strip(),
                    "start": segment.start,
                    "end": segment.end,
                }
            )

        return segments
