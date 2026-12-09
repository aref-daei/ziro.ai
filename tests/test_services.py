import time

import numpy as np
import pytest

from core.exceptions import OperationCancelled
from core.paths import PATHS
from services.translator.interfaces import ApiTranslator


class SlowTranslator(ApiTranslator):
    def _translate_text(self, text, src, tgt):
        time.sleep(0.15)
        return text.upper()


def test_api_translator_order_progress_and_blank_handling():
    seen = []
    out = SlowTranslator().translate(["a", " ", "b", "c"], "en", "fa",
                                     on_progress=lambda d, t: seen.append((d, t)))
    assert out == ["A", "", "B", "C"]
    assert seen[-1] == (3, 3)


def test_api_translator_can_be_cancelled_quickly():
    t0 = time.time()
    with pytest.raises(OperationCancelled):
        SlowTranslator().translate([str(i) for i in range(200)], "en", "fa",
                                   should_stop=lambda: time.time() - t0 > 0.3)
    assert time.time() - t0 < 3          # 200 x 0.15s would be ~10s


def _make_video(path):
    import av
    c = av.open(str(path), "w")
    v = c.add_stream("mpeg4", rate=24); v.width, v.height, v.pix_fmt = 160, 120, "yuv420p"
    a = c.add_stream("aac", rate=44100); a.layout = "stereo"
    for i in range(48):
        f = av.VideoFrame.from_ndarray(np.full((120, 160, 3), i * 4 % 255, np.uint8), format="rgb24")
        for p in v.encode(f.reformat(format="yuv420p")): c.mux(p)
    sig = (np.sin(np.arange(44100 * 2) / 20) * 9000).astype(np.int16)
    for k in range(0, 44100 * 2, 1024):
        ch = np.ascontiguousarray(np.vstack([sig[k:k+1024]] * 2).T.reshape(1, -1))
        fr = av.AudioFrame.from_ndarray(ch, format="s16", layout="stereo")
        fr.sample_rate = 44100; fr.pts = k
        for p in a.encode(fr): c.mux(p)
    for p in v.encode(None): c.mux(p)
    for p in a.encode(None): c.mux(p)
    c.close()


def test_real_extract_and_mux_with_proper_language_tags(tmp_path, monkeypatch):
    import av

    from services.audio_extractor import AudioExtractorService
    from services.subtitle_generator import SubtitleGeneratorService
    from services.video_processor import VideoProcessorService

    monkeypatch.setitem(PATHS, "output", tmp_path)
    video = tmp_path / "in.mp4"; _make_video(video)

    wav = AudioExtractorService().extract(str(video), tmp_path)
    assert wav.startswith(str(tmp_path)) and wav.endswith(".wav")   # lands in job dir

    g = SubtitleGeneratorService()
    g.generate_srt([{"text": "Hi", "start": 0.0, "end": 1.2}], tmp_path / "en.srt")
    g.generate_srt([{"text": "سلام", "start": 0.0, "end": 1.2}], tmp_path / "fa.srt", True)
    out = VideoProcessorService().add_subtitles(
        str(video), {"en": str(tmp_path / "en.srt"), "fa": str(tmp_path / "fa.srt")}, "o.mkv")

    with av.open(str(out)) as m:
        subs = [dict(s.metadata) for s in m.streams.subtitles]
    assert {"language": "per", "title": "Persian"}.items() <= subs[0].items()
    assert {"language": "eng", "title": "English"}.items() <= subs[1].items()
