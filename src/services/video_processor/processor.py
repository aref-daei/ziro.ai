from contextlib import ExitStack
from pathlib import Path

import av
from av.error import FFmpegError

from core.languages import iso639_2, language_name
from core.paths import PATHS


class VideoProcessorService:
    """Add subtitles to video with PyAV"""

    def add_subtitles(
        self,
        video_path: str,
        subtitle_paths: dict,
        output_name: str | None = None,
    ) -> Path:
        """
        Add subtitles to video (soft-sub)

        Args:
            video_path: path to the original video
            subtitle_paths: dictionary {'en': 'path/to/en.srt', 'fa': 'path/to/fa.srt'}
                (two-letter language codes; they are written to the file as
                ISO 639-2 codes with a readable title)
            output_name: output file name

        Returns:
            video path with subtitles
        """
        if output_name is None:
            output_name = f"{Path(video_path).stem}_subtitled.mkv"

        output_path = PATHS["output"] / output_name
        output_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            with ExitStack() as stack:
                video_in = stack.enter_context(av.open(video_path))
                output = stack.enter_context(
                    av.open(str(output_path), mode="w", format="matroska")
                )

                # Copy video/audio streams without re-encoding
                stream_map = {}
                for stream in video_in.streams:
                    if stream.type in ("video", "audio"):
                        stream_map[stream.index] = output.add_stream_from_template(
                            stream
                        )

                # Add subtitle streams (all streams must be added before first mux)
                subtitle_items = []
                for lang, sub_path in reversed(list(subtitle_paths.items())):
                    sub_in = stack.enter_context(av.open(sub_path))
                    if not sub_in.streams.subtitles:
                        raise RuntimeError(f"No subtitle stream found in {sub_path}")

                    in_stream = sub_in.streams.subtitles[0]
                    out_stream = output.add_stream_from_template(in_stream)
                    out_stream.metadata["language"] = iso639_2(lang)
                    out_stream.metadata["title"] = language_name(lang)

                    subtitle_items.append((sub_in, in_stream, out_stream))

                # Mux subtitles first: they are tiny, and this prevents the
                # muxer from buffering the whole video while waiting for them
                for sub_in, in_stream, out_stream in subtitle_items:
                    for packet in sub_in.demux(in_stream):
                        if packet.dts is None:  # flush packet
                            continue
                        packet.stream = out_stream
                        output.mux(packet)

                # Mux video/audio packets (stream copy)
                for packet in video_in.demux(
                    *[video_in.streams[i] for i in stream_map]
                ):
                    if packet.dts is None:  # flush packet
                        continue
                    packet.stream = stream_map[packet.stream.index]
                    output.mux(packet)

            return output_path

        except FFmpegError as e:
            output_path.unlink(missing_ok=True)
            raise RuntimeError(f"Error adding subtitle: {e}") from e
