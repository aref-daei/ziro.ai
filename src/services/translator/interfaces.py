from abc import ABC, abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from core.exceptions import OperationCancelled
from core.settings import BATCH_SIZE, MAX_WORKERS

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


class ApiTranslator(Translator):

    def _translate_impl(
        self, texts, src_lang, tgt_lang, on_progress=None, should_stop=None
    ) -> list[str]:
        def call(text: str) -> str:
            return self._translate_text(text, src_lang, tgt_lang)

        results: list[str] = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = [executor.submit(call, t) for t in texts]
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
                            results.append(future.result(timeout=0.2))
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

    @abstractmethod
    def _translate_text(self, text: str, src_lang: str, tgt_lang: str) -> str:
        pass
