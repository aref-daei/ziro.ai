from core.app_config import AppConfig
from core.exceptions import RegistryError

from .audio_extractor import AudioExtractorService
from .subtitle_generator import SubtitleGeneratorService
from .transcriber import TranscriberService
from .transcriber.providers import FasterWhisperTranscriber
from .translator import TranslatorService
from .translator.providers import DeepLTranslator, GoogleTranslator
from .video_processor import VideoProcessorService


class ServiceRegistry:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def audio_extractor(self) -> AudioExtractorService:
        return AudioExtractorService()

    def transcriber(self) -> TranscriberService:
        if self.config.transcriber[0] == "whisper":
            try:
                variant = FasterWhisperTranscriber.Variant[
                    self.config.transcriber[1].upper()
                ]
            except KeyError:
                raise RegistryError(
                    f"Unknown Whisper model: {self.config.transcriber[1]!r}"
                ) from None
            provider = FasterWhisperTranscriber(variant, self.config.device)
            return TranscriberService(provider)

        else:
            raise RegistryError("Transcriber config value has not been set")

    def subtitle_generator(self):
        return SubtitleGeneratorService()

    def translate(self) -> TranslatorService:
        if self.config.translator[0] == "google":
            provider = GoogleTranslator()
            return TranslatorService(provider)

        elif self.config.translator[0] == "deepl":
            provider = DeepLTranslator(self.config.translator[1])
            return TranslatorService(provider)

        else:
            raise RegistryError("Translator config value has not been set")

    def video_processor(self):
        return VideoProcessorService()
