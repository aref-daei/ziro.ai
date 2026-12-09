import time

from deepl import DeepLClient
from deepl.exceptions import (
    AuthorizationException,
    ConnectionException,
    QuotaExceededException,
)

from core.exceptions import NetworkError, TranslationError

from ..interfaces import ApiTranslator

MAX_RETRIES = 3
RETRY_DELAY = 0.5  # seconds, multiplied by the attempt number


class DeepLTranslator(ApiTranslator):
    """Text translation with DeepL Translate API"""

    def __init__(self, auth_key: str) -> None:
        # Fail fast (before any expensive work) on a missing/invalid key.
        try:
            self.deepl_client = DeepLClient(auth_key)
        except ValueError as e:
            raise TranslationError(f"Invalid DeepL authentication key: {e}") from e

    def _translate_text(self, text: str, src_lang: str, tgt_lang: str) -> str:
        text = text.strip()
        if not text:
            return text

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return self.deepl_client.translate_text(
                    text, source_lang=src_lang.upper(), target_lang=tgt_lang.upper()
                ).text

            except (AuthorizationException, QuotaExceededException) as e:
                # Retrying cannot help here.
                raise TranslationError(f"DeepL rejected the request: {e}") from e

            except ConnectionException as e:
                if attempt >= MAX_RETRIES:
                    raise NetworkError(f"{e}") from e

            except Exception as e:
                if attempt >= MAX_RETRIES:
                    raise TranslationError(
                        f"DeepL failed with error: {e}"
                    ) from e

            time.sleep(RETRY_DELAY * attempt)

        raise TranslationError("DeepL failed")  # pragma: no cover
