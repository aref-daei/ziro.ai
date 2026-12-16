"""Batch translation: request counts, order, retries, cancellation and the
real DeepL/Google provider classes with their network layer faked."""

import threading
import time
from types import SimpleNamespace

import httpx
import pytest

import services.translator.interfaces as ifaces
from core.exceptions import NetworkError, OperationCancelled, TranslationError
from services.translator.interfaces import ApiTranslator, ErrorKind


class FakeApi(ApiTranslator):
    """Counts requests; `behaviour` can inject delays/failures."""

    provider_name = "Fake"
    max_batch_size = 50
    retry_delay = 0

    def __init__(self, behaviour=None):
        self.calls = []  # one entry per request (list of texts)
        self.behaviour = behaviour or (
            lambda texts, attempt: [t.upper() for t in texts]
        )
        self.attempts = 0
        self._lock = threading.Lock()

    def _request(self, texts, src, tgt):
        with self._lock:
            self.calls.append(list(texts))
            self.attempts += 1
            n = self.attempts
        return self.behaviour(texts, n)


@pytest.fixture(autouse=True)
def batch_size(monkeypatch):
    monkeypatch.setattr(ifaces, "API_BATCH_SIZE", 25)


def lines(n):
    return [f"line {i}" for i in range(n)]


# ------------------------------------------------------------------ batching


def test_one_request_per_batch_instead_of_one_per_line():
    api = FakeApi()
    out = api.translate(lines(100), "en", "fa")
    assert out == [t.upper() for t in lines(100)]  # order preserved
    assert len(api.calls) == 4  # was 100 requests
    assert all(len(c) == 25 for c in api.calls)


def test_batch_size_is_capped_by_the_provider_limit(monkeypatch):
    monkeypatch.setattr(ifaces, "API_BATCH_SIZE", 500)
    api = FakeApi()
    api.max_batch_size = 10
    api.translate(lines(35), "en", "fa")
    assert sorted(len(c) for c in api.calls) == [5, 10, 10, 10]


def test_blank_lines_are_not_sent_and_keep_their_position():
    api = FakeApi()
    out = api.translate(["a", "  ", "b", "", "c"], "en", "fa")
    assert out == ["A", "", "B", "", "C"]
    assert sum(len(c) for c in api.calls) == 3


def test_texts_are_stripped_and_progress_counts_lines():
    api = FakeApi()
    seen = []
    api.translate(
        ["  a  "] + lines(29), "en", "fa", on_progress=lambda d, t: seen.append((d, t))
    )
    assert api.calls[0][0] == "a"
    assert seen[-1] == (30, 30) and [d for d, _ in seen] == sorted(d for d, _ in seen)


def test_results_stay_in_order_even_if_a_later_batch_finishes_first():
    def behaviour(texts, n):
        if texts[0] == "line 0":
            time.sleep(0.3)  # first batch is the slowest
        return [t.upper() for t in texts]

    out = FakeApi(behaviour).translate(lines(60), "en", "fa")
    assert out == [t.upper() for t in lines(60)]


# --------------------------------------------------------- robustness


def test_wrong_item_count_falls_back_to_line_by_line_never_misaligning():
    def behaviour(texts, n):
        return [t.upper() for t in texts][:-1] if len(texts) > 1 else [texts[0].upper()]

    api = FakeApi(behaviour)
    out = api.translate(lines(5), "en", "fa")
    assert out == [t.upper() for t in lines(5)]
    assert [len(c) for c in api.calls] == [5, 1, 1, 1, 1, 1]


def test_transient_failure_is_retried_then_succeeds():
    def behaviour(texts, n):
        if n < 3:
            raise RuntimeError("temporary glitch")
        return [t.upper() for t in texts]

    api = FakeApi(behaviour)
    assert api.translate(["a"], "en", "fa") == ["A"]
    assert api.attempts == 3


def test_persistent_failure_maps_to_translation_error_after_max_retries():
    api = FakeApi(lambda t, n: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(TranslationError, match="boom"):
        api.translate(["a"], "en", "fa")
    assert api.attempts == api.max_retries


def test_network_failure_maps_to_network_error():
    class Net(FakeApi):
        def _classify_error(self, exc):
            return ErrorKind.NETWORK

    api = Net(lambda t, n: (_ for _ in ()).throw(OSError("unreachable")))
    with pytest.raises(NetworkError):
        api.translate(["a"], "en", "fa")
    assert api.attempts == api.max_retries


def test_fatal_error_is_not_retried():
    class Fatal(FakeApi):
        def _classify_error(self, exc):
            return ErrorKind.FATAL

    api = Fatal(lambda t, n: (_ for _ in ()).throw(RuntimeError("bad key")))
    with pytest.raises(TranslationError, match="rejected"):
        api.translate(["a"], "en", "fa")
    assert api.attempts == 1


def test_cancel_is_quick_even_with_slow_batches():
    def behaviour(texts, n):
        time.sleep(0.3)
        return [t.upper() for t in texts]

    api = FakeApi(behaviour)
    api.max_batch_size = 2
    t0 = time.time()
    with pytest.raises(OperationCancelled):
        api.translate(
            lines(200), "en", "fa", should_stop=lambda: time.time() - t0 > 0.3
        )
    assert time.time() - t0 < 3


# ----------------------------------------------------- real provider classes


def test_deepl_sends_one_list_request_per_batch(monkeypatch):
    import services.translator.providers.deepl_provider as m

    sent = []

    class FakeClient:
        def __init__(self, key):
            pass

        def translate_text(self, texts, source_lang, target_lang):
            sent.append((list(texts), source_lang, target_lang))
            assert isinstance(texts, list)
            return [SimpleNamespace(text=f"[{target_lang}] {t}") for t in texts]

    monkeypatch.setattr(m, "DeepLClient", FakeClient)
    tr = m.DeepLTranslator("key:fx")
    tr.retry_delay = 0
    out = tr.translate(lines(120), "en", "fr")
    assert out[0] == "[FR] line 0" and out[-1] == "[FR] line 119"
    assert len(sent) == 5  # ceil(120/25) requests instead of 120
    assert sum(len(texts) for texts, *_ in sent) == 120
    assert sent[0][1:] == ("EN", "FR")


def test_deepl_error_classification():
    from deepl.exceptions import (
        AuthorizationException,
        ConnectionException,
        DeepLException,
        QuotaExceededException,
        TooManyRequestsException,
    )

    import services.translator.providers.deepl_provider as m

    tr = m.DeepLTranslator.__new__(m.DeepLTranslator)
    c = tr._classify_error
    assert c(AuthorizationException("x")) is ErrorKind.FATAL
    assert c(QuotaExceededException("x")) is ErrorKind.FATAL
    assert (
        c(DeepLException("Bad request, message: target_lang not supported"))
        is ErrorKind.FATAL
    )
    assert c(ConnectionException("x")) is ErrorKind.NETWORK
    assert c(TooManyRequestsException("x")) is ErrorKind.OTHER
    assert c(DeepLException("Internal server error")) is ErrorKind.OTHER


def test_deepl_empty_key_is_reported_up_front():
    import services.translator.providers.deepl_provider as m

    with pytest.raises(TranslationError, match="Invalid DeepL"):
        m.DeepLTranslator("")


def test_google_uses_one_client_per_batch_and_keeps_order(monkeypatch):
    import services.translator.providers.google_provider as m

    clients = []

    class FakeTranslator:
        def __init__(self):
            clients.append(self)
            self.n = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def translate(self, text, src, dest):
            import asyncio

            await asyncio.sleep(
                0.01 if text.endswith("0") else 0
            )  # finish out of order
            self.n += 1
            return SimpleNamespace(text=f"<{dest}>{text}")

    monkeypatch.setattr(m, "Translator", FakeTranslator)
    tr = m.GoogleTranslator()
    tr.retry_delay = 0
    out = tr.translate(lines(35), "en", "fa")
    assert out == [f"<fa>line {i}" for i in range(35)]
    assert len(clients) == 4  # 10+10+10+5 -> 4 clients, not 35
    assert sum(c.n for c in clients) == 35


def test_google_batch_failure_is_reported_and_classified(monkeypatch):
    import services.translator.providers.google_provider as m

    class Broken:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def translate(self, *a, **k):
            raise httpx.ConnectError("no route")

    monkeypatch.setattr(m, "Translator", Broken)
    tr = m.GoogleTranslator()
    tr.retry_delay = 0
    with pytest.raises(NetworkError):
        tr.translate(["a", "b"], "en", "fa")
