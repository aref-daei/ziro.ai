from pathlib import Path

from core.languages import iso639_2, language_name
from core.settings import load_config, _DEFAULTS
from filesystem import FileHandler
from services.subtitle_generator import SubtitleGeneratorService


def test_srt_timestamps_are_exact():
    f = SubtitleGeneratorService()._format_timestamp
    assert f(1.2) == "00:00:01,200"      # used to be ...,199
    assert f(2.9) == "00:00:02,900"      # used to be ...,899
    assert f(0) == "00:00:00,000"
    assert f(3599.9996) == "01:00:00,000"  # rounds up across the boundary
    assert f(3661.5) == "01:01:01,500"
    assert f(-1) == "00:00:00,000"


def test_srt_skips_empty_cues_and_renumbers(tmp_path):
    out = SubtitleGeneratorService().generate_srt(
        [
            {"text": "a", "start": 0, "end": 1},
            {"text": "  ", "start": 1, "end": 2},
            {"text": "b", "start": 2, "end": 3},
        ],
        tmp_path / "x.srt",
    )
    text = out.read_text(encoding="utf-8")
    assert text.startswith("1\n") and "\n2\n" in text and "\n3\n" not in text


def test_srt_rtl_markers(tmp_path):
    out = SubtitleGeneratorService().generate_srt(
        [{"text": "سلام", "start": 0, "end": 1}], tmp_path / "f.srt", rtl=True
    )
    assert "\u202bسلام\u202c" in out.read_text(encoding="utf-8")


def test_config_empty_file_does_not_crash(tmp_path):
    p = tmp_path / "config.yml"
    p.write_text("")  # yaml.safe_load -> None used to crash at startup
    assert load_config(p) == _DEFAULTS


def test_config_garbage_and_wrong_types(tmp_path):
    p = tmp_path / "config.yml"
    p.write_text("- just\n- a list\n")
    assert load_config(p) == _DEFAULTS
    p.write_text("BATCH_SIZE: abc\nMAX_WORKERS: -3\nDEBUG: yes_please\nAUDIO_RATE: 8000\n")
    cfg = load_config(p)
    assert cfg["BATCH_SIZE"] == _DEFAULTS["BATCH_SIZE"]
    assert cfg["MAX_WORKERS"] == _DEFAULTS["MAX_WORKERS"]
    assert cfg["DEBUG"] is False
    assert cfg["AUDIO_RATE"] == 8000      # valid override is kept


def test_config_missing_file_is_created(tmp_path):
    p = tmp_path / "config.yml"
    assert load_config(p) == _DEFAULTS
    assert p.exists()


def test_languages():
    assert iso639_2("fa") == "per" and iso639_2("en") == "eng"
    assert iso639_2("xx") == "xx"
    assert language_name("fa") == "Persian" and language_name("xx") == "XX"


def test_unique_base(tmp_path):
    assert FileHandler.unique_base(tmp_path, "v", ["_en.srt", "_fa.srt"]) == "v"
    (tmp_path / "v_fa.srt").write_text("x")
    assert FileHandler.unique_base(tmp_path, "v", ["_en.srt", "_fa.srt"]) == "v (1)"
    (tmp_path / "v (1)_en.srt").write_text("x")
    assert FileHandler.unique_base(tmp_path, "v", ["_en.srt", "_fa.srt"]) == "v (2)"
