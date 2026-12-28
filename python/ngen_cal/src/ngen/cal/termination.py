from __future__ import annotations

import queue
import threading

import mealpy
import typing_extensions as ty

from ngen.cal import canceller as mod_canceller


def setup_termination() -> tuple[
    mod_canceller.Canceller,
    mealpy.Termination,
    queue.Queue,
]:
    done = threading.Event()
    errors = queue.Queue()

    return mod_canceller.Canceller(done, errors), EventTermination(done), errors


def drain_errs(q: queue.Queue[BaseException]) -> list[BaseException]:
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            break
    return out


class EventTermination(mealpy.Termination):
    def __init__(
        self,
        done: threading.Event,
        max_epoch: int | None = None,
        max_fe: int | None = None,
        max_time: float | None = None,
        max_early_stop: int | None = None,
        **kwargs,
    ) -> None:
        super().__init__(
            log_to=None,
            max_epoch=max_epoch or 10_000_000,
            max_fe=max_fe,
            max_time=max_time,
            max_early_stop=max_early_stop,
            **kwargs,
        )
        self._done = done

    @ty.override
    def should_terminate(
        self,
        current_epoch: int,
        current_fe: int,
        current_time: float,
        current_threshold: int,
    ) -> bool:
        if self._done.is_set():
            self.message = "Stopping signal received."
            return True
        return super().should_terminate(
            current_epoch, current_fe, current_time, current_threshold
        )
