from pathlib import Path


class SubtitleGeneratorService:
    """Generating SRT files"""

    def generate_srt(
        self, segments: list[dict], output_path: Path, rtl: bool = False
    ) -> Path:
        """Generate SRT file"""
        rtl_s, rtl_e = "", ""
        if rtl:
            rtl_s = "\u202b"
            rtl_e = "\u202c"

        srt_content = []

        # Segments with no text would produce empty cues; skip them.
        segments = [s for s in segments if (s.get("text") or "").strip()]

        for i, segment in enumerate(segments, start=1):
            # Subtitle number
            srt_content.append(str(i))

            # Scheduling
            start_time = self._format_timestamp(segment["start"])
            end_time = self._format_timestamp(segment["end"])
            srt_content.append(f"{start_time} --> {end_time}")

            # Text
            srt_content.append(f"{rtl_s}{segment['text']}{rtl_e}")

            # Blank line between subtitles
            srt_content.append("")

        # Writing a file
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                f.write("\n".join(srt_content))

        except OSError as e:
            raise RuntimeError(f"Error creating subtitle file: {e}") from e

        return output_path

    def _format_timestamp(self, seconds: float) -> str:
        """Convert seconds to SRT format: 00:00:00,000

        Round once to whole milliseconds and split with integer maths;
        truncating the float fraction made 1.2 s come out as 00:00:01,199.
        """
        total_ms = max(0, round(seconds * 1000))
        hours, rest = divmod(total_ms, 3_600_000)
        minutes, rest = divmod(rest, 60_000)
        secs, millis = divmod(rest, 1000)

        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
