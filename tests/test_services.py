from core.paths import PATHS
from tests.helpers import make_video


def test_real_extract_and_mux_with_proper_language_tags(tmp_path, monkeypatch):
    import av

    from services.audio_extractor import AudioExtractorService
    from services.subtitle_generator import SubtitleGeneratorService
    from services.video_processor import VideoProcessorService

    monkeypatch.setitem(PATHS, "output", tmp_path)
    video = tmp_path / "in.mp4"
    make_video(video)

    wav = AudioExtractorService().extract(str(video), tmp_path)
    assert wav.startswith(str(tmp_path)) and wav.endswith(".wav")  # lands in job dir

    g = SubtitleGeneratorService()
    g.generate_srt([{"text": "Hi", "start": 0.0, "end": 1.2}], tmp_path / "en.srt")
    g.generate_srt(
        [{"text": "سلام", "start": 0.0, "end": 1.2}], tmp_path / "fa.srt", True
    )
    out = VideoProcessorService().add_subtitles(
        str(video),
        {"en": str(tmp_path / "en.srt"), "fa": str(tmp_path / "fa.srt")},
        "o.mkv",
    )

    with av.open(str(out)) as m:
        subs = [dict(s.metadata) for s in m.streams.subtitles]
    assert {"language": "per", "title": "Persian"}.items() <= subs[0].items()
    assert {"language": "eng", "title": "English"}.items() <= subs[1].items()
