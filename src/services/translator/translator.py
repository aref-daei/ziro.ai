from .interfaces import ProgressCallback, StopCallback, Translator


class TranslatorService:
    def __init__(self, provider: Translator):
        self.provider = provider

    def translate(
        self,
        texts: list[str],
        src_lang: str,
        tgt_lang: str,
        on_progress: ProgressCallback | None = None,
        should_stop: StopCallback | None = None,
    ) -> list[str]:
        """Batch translation of texts"""
        return self.provider.translate(
            texts, src_lang, tgt_lang, on_progress, should_stop
        )
