"""ProcessingWorker tests with fake services (no model, no network).

run() is called synchronously on the test thread; signals are recorded by a
QObject with bound-method slots.
"""
import pytest
from PySide6.QtCore import QCoreApplication, QObject, Slot

import workers.processing_worker as pw
from core.app_config import AppConfig
from core.exceptions import NetworkError, OperationCancelled
from core.paths import PATHS
from core.queue_status import QueueStatus


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture(autouse=True)
def tmp_dirs(tmp_path, monkeypatch):
    for key in ("temp", "output"):
        d = tmp_path / key
        d.mkdir()
        monkeypatch.setitem(PATHS, key, d)
    return tmp_path


class Recorder(QObject):
    def __init__(self):
        super().__init__()
        self.status, self.progress, self.errors = [], [], []
        self.started = self.finished = 0

    @Slot(str, QueueStatus)
    def on_status(self, p, s): self.status.append((p, s))
    @Slot(str, int)
    def on_progress(self, p, v): self.progress.append((p, v))
    @Slot(str, str, str)
    def on_error(self, p, t, m): self.errors.append((p, t, m))
    @Slot()
    def on_started(self): self.started += 1
    @Slot()
    def on_finished(self): self.finished += 1

    def final(self, path):
        return [s for p, s in self.status if p == path][-1]


class FakeExtractor:
    def __init__(self, fail_for=()):
        self.fail_for = fail_for
    def extract(self, video_path, out_dir=None):
        if any(f in video_path for f in self.fail_for):
            raise RuntimeError("No audio stream found in the input file")
        p = out_dir / "a.wav"; p.write_bytes(b"x"); return str(p)


class FakeTranscriber:
    loads = 0
    def __init__(self, stop_cb=None):
        FakeTranscriber.loads += 1
    def transcribe(self, audio, language, on_progress=None, should_stop=None):
        for i in range(1, 5):
            if should_stop and should_stop():
                raise OperationCancelled()
            if on_progress: on_progress(i / 4)
        return {}
    def get_segments(self, _):
        return [{"text": "hello", "start": 0.0, "end": 1.2},
                {"text": "world", "start": 1.5, "end": 2.9}]


class FakeTranslator:
    def __init__(self, error=None): self.error = error
    def translate(self, texts, src, tgt, on_progress=None, should_stop=None):
        if self.error: raise self.error
        out = []
        for i, t in enumerate(texts, 1):
            out.append(f"[{tgt}] {t}")
            if on_progress: on_progress(i, len(texts))
        return out


class FakeVideo:
    calls = []
    def add_subtitles(self, video, subs, name):
        FakeVideo.calls.append((video, dict(subs), name))
        p = PATHS["output"] / name; p.write_bytes(b"mkv"); return p


def make_registry(extractor=None, translator=None, transcriber_cls=FakeTranscriber,
                  translator_error=None):
    class Reg:
        def __init__(self, cfg): pass
        def audio_extractor(self): return extractor or FakeExtractor()
        def transcriber(self): return transcriber_cls()
        def subtitle_generator(self):
            from services.subtitle_generator import SubtitleGeneratorService
            return SubtitleGeneratorService()
        def translate(self):
            if translator_error: raise translator_error
            return translator or FakeTranslator()
        def video_processor(self): return FakeVideo()
    return Reg


def config(target="fa", subtitle_toggle=True):
    return AppConfig(("", False), (target, target == "fa"), ("whisper", "base"),
                     ("google", ""), "cpu", subtitle_toggle)


def run(files, cfg=None, registry=None, monkeypatch=None, stop_after_progress=None):
    w = pw.ProcessingWorker(cfg or config(), files)
    r = Recorder()
    w.process_started.connect(r.on_started)
    w.status.connect(r.on_status)
    w.progress.connect(r.on_progress)
    w.error.connect(r.on_error)
    w.process_finished.connect(r.on_finished)
    return w, r


def test_happy_path_translate_and_mux(monkeypatch):
    FakeTranscriber.loads = 0; FakeVideo.calls.clear()
    monkeypatch.setattr(pw, "ServiceRegistry", make_registry())
    w, r = run(["/v/a.mp4", "/v/b.mp4"])
    w.run()
    assert r.started == 1 and r.finished == 1
    assert r.final("/v/a.mp4") == r.final("/v/b.mp4") == QueueStatus.DONE
    assert FakeTranscriber.loads == 1, "model must be loaded once, not per call/file"
    # two tracks, target language after English, correct names
    video, subs, name = FakeVideo.calls[0]
    assert list(subs) == ["en", "fa"] and name == "a_subtitled.mkv"
    # progress is monotonic per file and ends at 100
    for f in ("/v/a.mp4", "/v/b.mp4"):
        vals = [v for p, v in r.progress if p == f]
        assert vals == sorted(vals) and vals[-1] == 100
        assert any(10 < v < 40 for v in vals), "real transcription progress expected"
    # nothing left behind in temp
    assert list(PATHS["temp"].iterdir()) == []


def test_srt_output_without_mux_and_no_overwrite(monkeypatch):
    monkeypatch.setattr(pw, "ServiceRegistry", make_registry())
    for _ in range(2):
        w, r = run(["/v/a.mp4"], config(subtitle_toggle=False)); w.run()
    names = sorted(p.name for p in PATHS["output"].iterdir())
    assert names == ["a (1)_en.srt", "a (1)_fa.srt", "a_en.srt", "a_fa.srt"]


def test_one_bad_file_does_not_abort_the_queue(monkeypatch):
    monkeypatch.setattr(pw, "ServiceRegistry",
                        make_registry(extractor=FakeExtractor(fail_for=("bad",))))
    w, r = run(["/v/bad.mp4", "/v/good.mp4"]); w.run()
    assert r.final("/v/bad.mp4") == QueueStatus.FAILED
    assert r.final("/v/good.mp4") == QueueStatus.DONE
    assert len(r.errors) == 1 and r.errors[0][0] == "/v/bad.mp4"
    assert "No audio stream" in r.errors[0][2]   # reason reaches the UI
    assert r.finished == 1


def test_fatal_error_marks_remaining_as_cancelled(monkeypatch):
    monkeypatch.setattr(pw, "ServiceRegistry",
                        make_registry(translator=FakeTranslator(NetworkError("down"))))
    w, r = run(["/v/1.mp4", "/v/2.mp4", "/v/3.mp4"]); w.run()
    assert r.final("/v/1.mp4") == QueueStatus.FAILED
    assert r.final("/v/2.mp4") == r.final("/v/3.mp4") == QueueStatus.CANCELLED
    assert r.errors[0][1] == "Connection failed"
    assert r.finished == 1


def test_translator_config_error_fails_fast_before_any_work(monkeypatch):
    FakeTranscriber.loads = 0
    from core.exceptions import TranslationError
    monkeypatch.setattr(pw, "ServiceRegistry",
                        make_registry(translator_error=TranslationError("Invalid DeepL key")))
    w, r = run(["/v/1.mp4", "/v/2.mp4"]); w.run()
    assert FakeTranscriber.loads == 0, "no model/audio work before config validation"
    assert r.final("/v/1.mp4") == QueueStatus.FAILED
    assert r.final("/v/2.mp4") == QueueStatus.CANCELLED
    assert r.finished == 1


def test_stop_during_transcription(monkeypatch):
    class StoppingTranscriber(FakeTranscriber):
        def transcribe(self, audio, language, on_progress=None, should_stop=None):
            worker.request_stop()                     # user presses Stop mid-way
            return super().transcribe(audio, language, on_progress, should_stop)
    monkeypatch.setattr(pw, "ServiceRegistry",
                        make_registry(transcriber_cls=StoppingTranscriber))
    worker, r = run(["/v/1.mp4", "/v/2.mp4"]); worker.run()
    assert r.final("/v/1.mp4") == r.final("/v/2.mp4") == QueueStatus.CANCELLED
    assert r.finished == 1 and not r.errors


def test_unexpected_crash_still_emits_finished(monkeypatch):
    class Boom:
        def __init__(self, cfg): raise ValueError("boom")
    monkeypatch.setattr(pw, "ServiceRegistry", Boom)
    w, r = run(["/v/1.mp4"]); w.run()
    assert r.started == 1 and r.finished == 1     # UI can never get stuck "busy"


def test_model_load_failure_is_fatal(monkeypatch):
    from core.exceptions import TranscriptionError
    class BadLoad:
        def __init__(self): raise TranscriptionError("cuda missing")
    monkeypatch.setattr(pw, "ServiceRegistry", make_registry(transcriber_cls=BadLoad))
    w, r = run(["/v/1.mp4", "/v/2.mp4"]); w.run()
    assert r.final("/v/1.mp4") == QueueStatus.FAILED
    assert r.final("/v/2.mp4") == QueueStatus.CANCELLED
    assert r.errors[0][1] == "Transcription failed"
