import shutil
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from core.app_config import AppConfig
from core.exceptions import (
    NetworkError,
    OperationCancelled,
    TranscriptionError,
    TranslationError,
)
from core.paths import PATHS
from core.queue_status import QueueStatus
from core.settings import DEBUG
from filesystem import FileHandler
from logger import Logger
from services import ServiceRegistry

# Progress budget of one file (percent)
_AUDIO_END = 10
_TRANSCRIBE_END = 40
_TRANSLATE_END = 80


class _ModelLoadError(Exception):
    """Loading the speech model failed. Every following file would fail the
    same way, so this aborts the whole batch."""


def _describe(exc: BaseException) -> tuple[str, str]:
    """(title, hint) shown to the user for an error."""
    if isinstance(exc, NetworkError):
        return (
            "Connection failed",
            "Check the network cables, modem and router, or reconnect to Wi-Fi.",
        )
    if isinstance(exc, TranscriptionError):
        return (
            "Transcription failed",
            "Check the network and internet, start processing again, "
            "or inform us of the problem.",
        )
    if isinstance(exc, TranslationError):
        return (
            "Translation failed",
            "Check your translation settings (e.g. the DeepL key), the network "
            "and internet, then start processing again.",
        )
    if isinstance(exc, RuntimeError):
        return (
            "Processing failed",
            "Check the video format, start processing again, "
            "or inform us of the problem.",
        )
    return (
        "Unexpected error",
        "Start processing again or inform us of the problem.",
    )


class ProcessingWorker(QObject):
    process_started = Signal()
    status = Signal(str, QueueStatus)
    progress = Signal(str, int)
    # (video_path, title, hint) - a human readable reason for a failure
    error = Signal(str, str, str)
    process_finished = Signal()

    def __init__(self, config: AppConfig, selected_files: list[str]):
        super().__init__()
        self.config = config
        self.selected_files = selected_files

        self.logger = Logger()
        self._stop_event = threading.Event()

    def request_stop(self) -> None:
        """Call this directly from the main thread (not via a queued Qt
        signal - the worker thread is busy inside run() and would not
        process it until the whole batch is done)."""
        self._stop_event.set()

    def is_stop_requested(self) -> bool:
        return self._stop_event.is_set()

    # ------------------------------------------------------------------ run

    @Slot()
    def run(self) -> None:
        self.process_started.emit()
        try:
            self._run()
        except Exception:
            # Anything unexpected must not leave the UI stuck in "busy".
            self.logger.exception("Unexpected error in the processing worker")
        finally:
            self.process_finished.emit()

    def _run(self) -> None:
        files = list(self.selected_files)
        if not files:
            return

        registry = ServiceRegistry(self.config)
        translator = None

        # Create the translator before any expensive work, so a bad
        # configuration (e.g. empty DeepL key) fails immediately.
        if self.config.target_language[0] != "en":
            try:
                translator = registry.translate()
            except Exception as e:
                self.logger.exception("Could not create the translator")
                self._fail(files[0], e)
                self._cancel_remaining(files[1:])
                return

        self._transcriber = None  # loaded once, reused for every file

        for index, video_path in enumerate(files):
            if self.is_stop_requested():
                self._cancel_remaining(files[index:])
                break

            if not self._process_one(registry, translator, video_path):
                self._cancel_remaining(files[index + 1 :])
                break

        self._transcriber = None  # free the model (and GPU memory)

    # ------------------------------------------------------------ one file

    def _process_one(self, registry, translator, video_path: str) -> bool:
        """Process one video. Returns False when the whole batch must stop."""
        self.status.emit(video_path, QueueStatus.PROCESSING)
        self.progress.emit(video_path, 0)

        # Private temp folder per job: no name collisions, and cleanup is
        # one rmtree even when something fails half-way.
        job_dir = Path(tempfile.mkdtemp(prefix="job_", dir=PATHS["temp"]))

        try:
            self._pipeline(registry, translator, video_path, job_dir)
            self.progress.emit(video_path, 100)
            self.status.emit(video_path, QueueStatus.DONE)
            return True

        except OperationCancelled:
            self.status.emit(video_path, QueueStatus.CANCELLED)
            self.logger.info(f"Processing stopped by user during: {video_path}")
            return False

        except _ModelLoadError as e:
            self.logger.exception("Could not load the speech model")
            self._fail(video_path, e.__cause__ or e)
            return False

        except (NetworkError, TranslationError) as e:
            # The same problem would hit every other file as well.
            self.logger.exception(f"{type(e).__name__} while processing {video_path}")
            self._fail(video_path, e)
            return False

        except Exception as e:
            # Specific to this file (bad video, no audio track, ...):
            # report it and carry on with the rest of the queue.
            self.logger.exception(f"Failed to process {video_path}")
            self._fail(video_path, e)
            return True

        finally:
            if not DEBUG:
                shutil.rmtree(job_dir, ignore_errors=True)

    def _pipeline(self, registry, translator, video_path: str, job_dir: Path) -> None:
        config = self.config
        video_name = Path(video_path).stem

        # 1. Sound extraction (0-10%)
        audio_path = registry.audio_extractor().extract(video_path, job_dir)
        self.progress.emit(video_path, _AUDIO_END)
        self._check_stop()

        # 2. Transcription (10-40%) - real progress, cancellable
        transcriber = self._get_transcriber(registry)
        transcription = transcriber.transcribe(
            audio_path,
            config.source_language[0] or None,
            on_progress=self._fraction_reporter(
                video_path, _AUDIO_END, _TRANSCRIBE_END
            ),
            should_stop=self.is_stop_requested,
        )
        self._check_stop()
        segments_en = transcriber.get_segments(transcription)
        self._check_stop()
        self.progress.emit(video_path, _TRANSCRIBE_END)

        # 3. English subtitles
        srt_en = job_dir / f"{video_name}_en.srt"
        generator = registry.subtitle_generator()
        generator.generate_srt(segments_en, srt_en)
        tracks = {"en": srt_en}
        self._check_stop()

        # 4. Translation (40-80%) - real progress, cancellable
        if translator is not None:
            target_code, target_rtl = config.target_language
            report = self._fraction_reporter(
                video_path, _TRANSCRIBE_END, _TRANSLATE_END
            )
            texts = translator.translate(
                [seg["text"] for seg in segments_en],
                "en",
                target_code,
                on_progress=lambda done, total: report(done / total if total else 1),
                should_stop=self.is_stop_requested,
            )
            self.progress.emit(video_path, _TRANSLATE_END)

            # 5. Target-language subtitles (same timing as the English ones)
            segments_tgt = [
                {"text": text, "start": seg["start"], "end": seg["end"]}
                for seg, text in zip(segments_en, texts, strict=True)
            ]
            srt_tgt = job_dir / f"{video_name}_{target_code}.srt"
            generator.generate_srt(segments_tgt, srt_tgt, target_rtl)
            tracks[target_code] = srt_tgt
            self._check_stop()

        # 6. Deliver (80-100%). Existing files are never overwritten.
        output_dir = PATHS["output"]
        if config.subtitle_toggle:
            base = FileHandler.unique_base(output_dir, video_name, ["_subtitled.mkv"])
            registry.video_processor().add_subtitles(
                video_path,
                {c: str(p) for c, p in tracks.items()},
                f"{base}_subtitled.mkv",
            )
        else:
            base = FileHandler.unique_base(
                output_dir, video_name, [f"_{code}.srt" for code in tracks]
            )
            for code, path in tracks.items():
                shutil.copy(path, output_dir / f"{base}_{code}.srt")

    # ------------------------------------------------------------- helpers

    def _get_transcriber(self, registry):
        if self._transcriber is None:
            try:
                self._transcriber = registry.transcriber()
            except Exception as e:
                raise _ModelLoadError() from e
        return self._transcriber

    def _check_stop(self) -> None:
        if self.is_stop_requested():
            raise OperationCancelled()

    def _fraction_reporter(self, video_path: str, start: int, end: int):
        """Return f(fraction 0..1) that emits progress in [start, end],
        only when the integer percentage actually changes."""
        last = -1

        def report(fraction: float) -> None:
            nonlocal last
            percent = start + int((end - start) * max(0.0, min(1.0, fraction)))
            if percent != last:
                last = percent
                self.progress.emit(video_path, percent)

        return report

    def _fail(self, video_path: str, exc: BaseException) -> None:
        title, hint = _describe(exc)
        self.status.emit(video_path, QueueStatus.FAILED)
        self.error.emit(video_path, title, f"{hint}\n\nDetails: {exc}")

    def _cancel_remaining(self, paths: list[str]) -> None:
        """Files that were never started must not stay 'Queued' forever."""
        for path in paths:
            self.status.emit(path, QueueStatus.CANCELLED)
