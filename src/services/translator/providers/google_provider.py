import asyncio

from googletrans import Translator
from httpx import TransportError

from ..interfaces import ApiTranslator, ErrorKind


class GoogleTranslator(ApiTranslator):
    """Text translation with Google Translate API (Unofficial).

    googletrans has no real multi-text endpoint: a "list" is just several
    parallel requests. What batching still buys here is ONE client (one TLS
    connection, reused) per batch instead of a new client + event loop for
    every subtitle line. Batches and in-batch concurrency are kept small to
    avoid tripping Google's rate limiting.
    """

    provider_name = "Google Translate"
    max_batch_size = 10
    _CONCURRENCY_PER_BATCH = 2

    def _request(self, texts: list[str], src_lang: str, tgt_lang: str) -> list[str]:
        return asyncio.run(self._request_async(texts, src_lang, tgt_lang))

    async def _request_async(self, texts, src_lang, tgt_lang) -> list[str]:
        async with Translator() as translator:
            semaphore = asyncio.Semaphore(self._CONCURRENCY_PER_BATCH)

            async def translate_one(text: str) -> str:
                async with semaphore:
                    result = await translator.translate(
                        text, src=src_lang, dest=tgt_lang
                    )
                    return result.text

            # return_exceptions: let every task finish before the client is
            # closed (otherwise pending tasks die with confusing errors).
            outcomes = await asyncio.gather(
                *(translate_one(t) for t in texts), return_exceptions=True
            )

        translated = []
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome
            translated.append(outcome)
        return translated

    def _classify_error(self, exc: Exception) -> ErrorKind:
        if isinstance(exc, TransportError):  # connect/read errors and timeouts
            return ErrorKind.NETWORK
        return ErrorKind.OTHER
