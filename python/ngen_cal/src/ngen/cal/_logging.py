from __future__ import annotations

import logging
import logging.config
import logging.handlers
import queue
import weakref

import typing_extensions as typing

_LOG_NAME: typing.Final = "ngen_cal"
log = logging.getLogger(_LOG_NAME)
"""
Application wide logger instance.
Import and log using this.
"""


def configure_logging(level: str | int = logging.INFO) -> None:
    """
    Setup ngen.cal application logging.
    Logs are handled on separate thread.
    """
    ## logging strategy:
    # 2 handlers: stderr and file (ngen_cal.log)
    #
    # log:
    # - non-ngen.cal warnings or higher in all handlers
    # - ngen.cal {level} or higher in stderr
    # - ngen.cal min(INFO, {level}) or higher in file
    ROOT_HANDLER_LEVEL = logging.WARNING
    STDERR_LOG_LEVEL = get_level(level)
    NGEN_CAL_LOGGER_LEVEL = min(logging.INFO, STDERR_LOG_LEVEL)

    # NOTE: THE LEADING '~' IS INTENTIONAL!
    # handlers are initialized in sorted order.
    # we want to initialize the queue handler last.
    # '~' is the last printable character in the ascii table.
    QUEUE_HANDLER: typing.Final = "~queue_handler"

    logging_config: typing.Final = {
        "version": 1,
        "disable_existing_loggers": False,
        "incremental": False,
        "formatters": {
            "default": {
                "format": "[%(levelname)s|%(name)s|%(asctime)s]: %(message)s",
                "datefmt": "%Y-%m-%dT%H:%M:%S%z",
            },
            "verbose": {
                "format": "[%(levelname)s|%(name)s|%(asctime)s|%(module)s.%(funcName)s:%(lineno)d]: %(message)s",
                "datefmt": "%Y-%m-%dT%H:%M:%S%z",
            },
        },
        "handlers": {
            "ngen_cal_stderr": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stderr",
                "formatter": "default",
                "level": STDERR_LOG_LEVEL,
            },
            "ngen_cal_file": {
                "class": "logging.handlers.RotatingFileHandler",
                "level": NGEN_CAL_LOGGER_LEVEL,
                "formatter": "verbose",
                "filename": "ngen_cal.log",
                "maxBytes": (1 << 20) * 16,  # 16MiB
                "backupCount": 3,
            },
            QUEUE_HANDLER: {
                "()": BackportQueueHandler,
                "handlers": ["ngen_cal_stderr", "ngen_cal_file"],
                "respect_handler_level": True,
            },
        },
        "loggers": {
            _LOG_NAME: {
                "handlers": [QUEUE_HANDLER],
                "level": NGEN_CAL_LOGGER_LEVEL,
                # prevent double handling; don't propagate to root handler
                "propagate": False,
            },
        },
        "root": {
            "handlers": [QUEUE_HANDLER],
            "level": ROOT_HANDLER_LEVEL,
        },
    }
    logging.config.dictConfig(logging_config)

    queue_handler = get_handler(QUEUE_HANDLER)
    queue_handler = typing.cast(BackportQueueHandler, queue_handler)
    # start background thread that handles logging.
    # the logging module's shutdown() mechanics will handle closing the thread.
    queue_handler.start()


# TODO: (python>=3.12) drop for logging.handlers.QueueHandler
class BackportQueueHandler(logging.handlers.QueueHandler):
    """
    Backport of python>=3.12's logging.handlers.QueueHandler.
    Must call `start()` method to start background thread.
    You can call manually `stop()` the thread.
    However, prefer the logging module's shutdown logic which calls `close()`.
    """

    def __init__(
        self,
        handlers: list[str | logging.Handler],
        respect_handler_level: bool = False,
    ) -> None:
        super().__init__(queue.Queue(-1))
        # initialize first b.c. setting up the listener may fail leading to an
        # exception when trying to lookup the instance method.
        self._thread_finalizer: weakref.finalize | None = None

        self.listener = logging.handlers.QueueListener(
            self.queue,
            *[get_handler(h) for h in handlers],
            respect_handler_level=respect_handler_level,
        )

    def start(self) -> None:
        if self._thread_finalizer is not None and self._thread_finalizer.alive:
            # already alive
            return
        # start background thread
        self.listener.start()
        # MUST NOT reference `self`, or the handler could never be collected.
        self._thread_finalizer = weakref.finalize(self, self.listener.stop)

    def stop(self) -> None:
        if self._thread_finalizer is not None:
            # stop background thread; fine if called multiple times.
            self._thread_finalizer()

    @typing.override
    def close(self) -> None:
        self.stop()
        super().close()


def get_handler(handler: str | logging.Handler) -> logging.Handler:
    if isinstance(handler, str):
        if (instance := get_handler_by_name(handler)) is not None:
            return instance
        raise ValueError(f"Unable to add handler {handler!r}")
    return handler


def get_handler_by_name(name: str) -> logging.Handler | None:
    try:
        # TODO: (python>=3.12) replace with:
        return logging.getHandlerByName(name)  # ty: ignore[missing-attribute]
    except AttributeError:
        return logging._handlers.get(name)  # ty: ignore[missing-attribute]


def get_level(level: int | str) -> int:
    if isinstance(level, int):
        return level
    code = logging.getLevelName(level.upper())
    if not isinstance(code, int):
        raise TypeError(f"Unknown log level: {level!r}")
    return code
