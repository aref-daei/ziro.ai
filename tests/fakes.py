"""Shared fakes: no model, no network."""

from core.exceptions import OperationCancelled
from core.paths import PATHS


class FakeExtractor:
    def __init__(self, fail_for=()):
        self.fail_for = fail_for

    def extract(self, video_path, out_dir=None):
        if any(f in video_path for f in self.fail_for):
            raise RuntimeError("No audio stream found in the input file")
        p = out_dir / "a.wav"
        p.write_bytes(b"x")
        return str(p)


class FakeTranscriber:
    loads = 0

    def __init__(self, stop_cb=None):
        FakeTranscriber.loads += 1

    def transcribe(self, audio, language, on_progress=None, should_stop=None):
        for i in range(1, 5):
            if should_stop and should_stop():
                raise OperationCancelled()
            if on_progress:
                on_progress(i / 4)
        return {}

    def get_segments(self, _):
        return [
            {"text": "hello", "start": 0.0, "end": 1.2},
            {"text": "world", "start": 1.5, "end": 2.9},
        ]


class FakeTranslator:
    def __init__(self, error=None):
        self.error = error

    def translate(self, texts, src, tgt, on_progress=None, should_stop=None):
        if self.error:
            raise self.error
        out = []
        for i, t in enumerate(texts, 1):
            out.append(f"[{tgt}] {t}")
            if on_progress:
                on_progress(i, len(texts))
        return out


class FakeVideo:
    calls = []

    def add_subtitles(self, video, subs, name):
        FakeVideo.calls.append((video, dict(subs), name))
        p = PATHS["output"] / name
        p.write_bytes(b"mkv")
        return p


def make_registry(
    extractor=None,
    translator=None,
    transcriber_cls=FakeTranscriber,
    translator_error=None,
):
    class Reg:
        def __init__(self, cfg):
            pass

        def audio_extractor(self):
            return extractor or FakeExtractor()

        def transcriber(self):
            return transcriber_cls()

        def subtitle_generator(self):
            from services.subtitle_generator import SubtitleGeneratorService

            return SubtitleGeneratorService()

        def translate(self):
            if translator_error:
                raise translator_error
            return translator or FakeTranslator()

        def video_processor(self):
            return FakeVideo()

    return Reg
