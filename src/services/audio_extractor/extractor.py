from contextlib import ExitStack
from pathlib import Path

import av
from av.error import FFmpegError, InvalidDataError

from core.settings import AUDIO_FORMAT, AUDIO_RATE
from core.paths import PATHS


class AudioExtractorService:
    """Extract audio from video with PyAV"""

    def extract(self, video_path: str) -> str:
        """Extract audio from video"""
        audio_path = PATHS["temp"] / f"{Path(video_path).stem}_audio.{AUDIO_FORMAT}"
        audio_path = str(audio_path)

        try:
            with ExitStack() as stack:
                input_container = stack.enter_context(av.open(video_path))
                if not input_container.streams.audio:
                    raise RuntimeError("No audio stream found in the input file")
                input_stream = input_container.streams.audio[0]

                output_container = stack.enter_context(av.open(audio_path, mode="w"))
                output_stream = output_container.add_stream(
                    "pcm_s16le",
                    rate=AUDIO_RATE,
                    layout="mono",  # Convert to mono
                )
                # Narrow the type and verify at runtime
                if not isinstance(output_stream, av.AudioStream):
                    raise RuntimeError("Output stream is not an audio stream")

                # Resample to mono / s16 / AUDIO_RATE
                resampler = av.AudioResampler(
                    format="s16",
                    layout="mono",
                    rate=AUDIO_RATE,
                )

                def write(frames) -> None:
                    for resampled in frames:
                        output_container.mux(output_stream.encode(resampled))

                for packet in input_container.demux(input_stream):
                    try:
                        frames = packet.decode()
                    except InvalidDataError:
                        continue
                    for frame in frames:
                        if isinstance(frame, av.AudioFrame):
                            write(resampler.resample(frame))

                write(resampler.resample(None))
                output_container.mux(output_stream.encode(None))

            return audio_path

        except (FFmpegError, RuntimeError) as e:
            Path(audio_path).unlink(missing_ok=True)
            raise RuntimeError(f"Error extracting audio: {e}") from e
