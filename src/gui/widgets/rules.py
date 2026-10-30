from typing import Any, Protocol


class ProcessingWindow(Protocol):
    process_started: Any
    process_finished: Any
