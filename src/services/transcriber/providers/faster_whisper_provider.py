from enum import Enum
from urllib.error import URLError

from faster_whisper import WhisperModel

from core.exceptions import ConnectionError, TranscriptionError
from core.paths import PATHS

from ..interfaces import Transcriber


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

        except URLError as e:
            raise ConnectionError(f"{e}") from e

        except Exception as e:
            raise TranscriptionError(
                f"Whisper model loading failed with error: {e}"
            ) from e

    def transcribe(self, audio_path: str, language: str | None) -> dict:
        try:
            segments, info = self._model.transcribe(
                audio=audio_path,
                task="translate",
                word_timestamps=False,
                language=language,
            )
            return {"segments": list(segments), "info": info}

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
