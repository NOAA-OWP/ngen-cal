from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    import queue
    import threading


class Canceller:
    def __init__(self, done: threading.Event, errors: queue.Queue) -> None:
        self._done = done
        self._errs = errors

    def fail(self, e: BaseException) -> None:
        self._done.set()
        self._errs.put_nowait(e)

    def done(self) -> bool:
        return self._done.is_set()
