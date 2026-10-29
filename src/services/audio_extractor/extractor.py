from pathlib import Path

import av

from core.settings import AUDIO_FORMAT, AUDIO_RATE
from core.paths import PATHS


class AudioExtractorService:
    """Extract audio from video with PyAV"""

    def extract(self, video_path: str) -> str:
        """Extract audio from video"""
        audio_path = PATHS["temp"] / f"{Path(video_path).stem}_audio.{AUDIO_FORMAT}"
        audio_path = str(audio_path)

        try:
            with av.open(video_path) as input_container:
                if not input_container.streams.audio:
                    raise RuntimeError("No audio stream found in the input file")
                input_stream = input_container.streams.audio[0]

                with av.open(audio_path, mode="w") as output_container:
                    output_stream = output_container.add_stream(
                        "pcm_s16le",
                        rate=AUDIO_RATE,
                        layout="mono",  # Convert to mono
                    )

                    # Resample to mono / s16 / AUDIO_RATE
                    resampler = av.AudioResampler(
                        format="s16",
                        layout="mono",
                        rate=AUDIO_RATE,
                    )

                    for frame in input_container.decode(input_stream):
                        for resampled in resampler.resample(frame):
                            for packet in output_stream.encode(resampled):
                                output_container.mux(packet)

                    # Flush resampler (needed for newer PyAV versions)
                    for resampled in resampler.resample(None):
                        for packet in output_stream.encode(resampled):
                            output_container.mux(packet)

                    # Flush encoder
                    for packet in output_stream.encode(None):
                        output_container.mux(packet)

            return audio_path

        except av.FFmpegError as e:
            raise RuntimeError(f"Error extracting audio: {e}")
