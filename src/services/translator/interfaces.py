import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from enum import Enum

from core.exceptions import NetworkError, OperationCancelled, TranslationError
from core.settings import API_BATCH_SIZE, BATCH_SIZE, MAX_WORKERS

# on_progress(done, total); should_stop() -> True when the user pressed Stop
ProgressCallback = Callable[[int, int], None]
StopCallback = Callable[[], bool]


class Translator(ABC):

    def translate(
        self,
        texts: list[str],
        src_lang: str,
        tgt_lang: str,
        on_progress: ProgressCallback | None = None,
        should_stop: StopCallback | None = None,
    ) -> list[str]:
        translations = [""] * len(texts)

        non_empty_indices = [i for i, t in enumerate(texts) if t.strip()]
        if not non_empty_indices:
            return translations

        non_empty_texts = [texts[i] for i in non_empty_indices]
        translated = self._translate_impl(
            non_empty_texts, src_lang, tgt_lang, on_progress, should_stop
        )

        # restore original positions
        for idx, translation in zip(non_empty_indices, translated, strict=False):
            translations[idx] = translation

        return translations

    @abstractmethod
    def _translate_impl(
        self,
        texts: list[str],
        src_lang: str,
        tgt_lang: str,
        on_progress: ProgressCallback | None,
        should_stop: StopCallback | None,
    ) -> list[str]:
        pass


class LocalTranslator(Translator):

    def _translate_impl(
        self, texts, src_lang, tgt_lang, on_progress=None, should_stop=None
    ) -> list[str]:
        translations = []
        for i in range(0, len(texts), BATCH_SIZE):
            if should_stop and should_stop():
                raise OperationCancelled()
            batch = texts[i: i + BATCH_SIZE]
            translations.extend(self._translate_batch(batch, src_lang, tgt_lang))
            if on_progress:
                on_progress(len(translations), len(texts))
        return translations

    @abstractmethod
    def _translate_batch(
        self, texts: list[str], src_lang: str, tgt_lang: str
    ) -> list[str]:
        pass


class ErrorKind(Enum):
    FATAL = "fatal"      # retrying cannot help (bad key, quota, bad request)
    NETWORK = "network"  # connectivity problem: retry, then report as NetworkError
    OTHER = "other"      # anything else: retry, then report as TranslationError


class ApiTranslator(Translator):
    """Online translators. Texts are sent in batches: one request carries up
    to `max_batch_size` consecutive subtitle lines instead of one request per
    line. Batches run on a small thread pool, results keep their order, and
    Stop / progress are honoured between batches.

    Subclasses implement `_request` (a single attempt for one batch) and may
    override `_classify_error`; retries and error mapping live here.
    """

    provider_name = "Translation service"
    max_batch_size = 25     # hard per-request limit of the provider
    max_retries = 3
    retry_delay = 0.5       # seconds, multiplied by the attempt number

    def _translate_impl(
        self, texts, src_lang, tgt_lang, on_progress=None, should_stop=None
    ) -> list[str]:
        size = max(1, min(API_BATCH_SIZE, self.max_batch_size))
        chunks = [texts[i: i + size] for i in range(0, len(texts), size)]

        results: list[str] = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = [
                executor.submit(self._translate_chunk, chunk, src_lang, tgt_lang)
                for chunk in chunks
            ]
            try:
                # Results are collected in input order. Waiting with a short
                # timeout keeps Stop responsive.
                for future in futures:
                    while True:
                        # Check before waiting: with fast results the wait
                        # would never time out and Stop would be ignored.
                        if should_stop and should_stop():
                            raise OperationCancelled()
                        try:
                            results.extend(future.result(timeout=0.2))
                            break
                        except FutureTimeout:
                            continue
                    if on_progress:
                        on_progress(len(results), len(texts))
            except BaseException:
                for future in futures:
                    future.cancel()
                raise
        return results

    def _translate_chunk(self, chunk: list[str], src: str, tgt: str) -> list[str]:
        chunk = [text.strip() for text in chunk]
        translated = self._request_with_retries(chunk, src, tgt)

        if len(translated) != len(chunk):
            # Never mis-align subtitles: if the provider returned a different
            # number of items, redo this batch one line at a time.
            translated = []
            for text in chunk:
                single = self._request_with_retries([text], src, tgt)
                if len(single) != 1:
                    raise TranslationError(
                        f"{self.provider_name} returned an unexpected response."
                    )
                translated.append(single[0])
        return translated

    def _request_with_retries(self, texts: list[str], src: str, tgt: str) -> list[str]:
        for attempt in range(1, self.max_retries + 1):
            try:
                return list(self._request(texts, src, tgt))

            except (NetworkError, TranslationError):
                raise

            except Exception as e:
                kind = self._classify_error(e)

                if kind is ErrorKind.FATAL:
                    raise TranslationError(
                        f"{self.provider_name} rejected the request: {e}"
                    ) from e

                if attempt >= self.max_retries:
                    if kind is ErrorKind.NETWORK:
                        raise NetworkError(f"{e}") from e
                    raise TranslationError(
                        f"{self.provider_name} failed with error: {e}"
                    ) from e

            time.sleep(self.retry_delay * attempt)

        raise TranslationError(f"{self.provider_name} failed")  # pragma: no cover

    def _classify_error(self, exc: Exception) -> ErrorKind:
        return ErrorKind.OTHER

    @abstractmethod
    def _request(self, texts: list[str], src_lang: str, tgt_lang: str) -> list[str]:
        """One attempt: translate all `texts`, return the same number of
        translations in the same order. Let library errors propagate."""
