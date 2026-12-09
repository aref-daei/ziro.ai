import asyncio
import time

from googletrans import Translator
from httpx import TransportError

from core.exceptions import NetworkError, TranslationError

from ..interfaces import ApiTranslator

MAX_RETRIES = 3
RETRY_DELAY = 0.5  # seconds, multiplied by the attempt number


class GoogleTranslator(ApiTranslator):
    """Text translation with Google Translate API (Unofficial)"""

    def _translate_text(self, text: str, src_lang: str, tgt_lang: str) -> str:
        text = text.strip()
        if not text:
            return text

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return asyncio.run(self._translate_text_async(text, src_lang, tgt_lang))

            except TransportError as e:  # connect/read errors and timeouts
                if attempt >= MAX_RETRIES:
                    raise NetworkError(f"{e}") from e

            except Exception as e:
                if attempt >= MAX_RETRIES:
                    raise TranslationError(
                        f"Google Translate failed with error: {e}"
                    ) from e

            time.sleep(RETRY_DELAY * attempt)

        raise TranslationError("Google Translate failed")  # pragma: no cover

    async def _translate_text_async(self, text, src_lang, tgt_lang):
        # new client per call: each thread has its own event loop
        async with Translator() as translator:
            result = await translator.translate(text, src=src_lang, dest=tgt_lang)
            return result.text
