from deepl import DeepLClient
from deepl.exceptions import (
    AuthorizationException,
    ConnectionException,
    DeepLException,
    QuotaExceededException,
)

from core.exceptions import TranslationError

from ..interfaces import ApiTranslator, ErrorKind


class DeepLTranslator(ApiTranslator):
    """Text translation with DeepL Translate API.

    DeepL accepts a list of texts in ONE request (up to 50), keeps their
    order, and sees neighbouring lines together - fewer requests, faster,
    and usually a more consistent translation than line-by-line calls.
    """

    provider_name = "DeepL"
    max_batch_size = 50

    def __init__(self, auth_key: str) -> None:
        # Fail fast (before any expensive work) on a missing/invalid key.
        try:
            self.deepl_client = DeepLClient(auth_key)
        except ValueError as e:
            raise TranslationError(f"Invalid DeepL authentication key: {e}") from e

    def _request(self, texts: list[str], src_lang: str, tgt_lang: str) -> list[str]:
        results = self.deepl_client.translate_text(
            texts, source_lang=src_lang.upper(), target_lang=tgt_lang.upper()
        )
        return [result.text for result in results]

    def _classify_error(self, exc: Exception) -> ErrorKind:
        if isinstance(exc, (AuthorizationException, QuotaExceededException)):
            return ErrorKind.FATAL
        if isinstance(exc, ConnectionException):
            return ErrorKind.NETWORK
        # A plain DeepLException saying "Bad request" is the server refusing
        # the parameters (e.g. a target language DeepL does not support).
        # Retrying the identical request cannot succeed.
        if type(exc) is DeepLException and "bad request" in str(exc).lower():
            return ErrorKind.FATAL
        return ErrorKind.OTHER
