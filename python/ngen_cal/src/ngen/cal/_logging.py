from __future__ import annotations

import atexit
import logging
import logging.config
import logging.handlers
import typing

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
                "class": "logging.handlers.QueueHandler",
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

    def setup_queue_handler() -> None:
        queue_handler = logging.getHandlerByName(QUEUE_HANDLER)
        assert isinstance(queue_handler, logging.handlers.QueueHandler), (
            "dictConfig should attach a QueueHandler"
        )
        queue_listener = queue_handler.listener
        assert queue_listener is not None, "dictConfig should attach a listener"
        # start background thread that handles logging.
        queue_listener.start()

        # the logging module's shutdown() mechanics will NOT handle closing the
        # listener's thread. shut it down on exit.
        atexit.register(queue_listener.stop)

    setup_queue_handler()


def get_handler(handler: str | logging.Handler) -> logging.Handler:
    if isinstance(handler, str):
        if (instance := logging.getHandlerByName(handler)) is not None:
            return instance
        raise ValueError(f"Unable to add handler {handler!r}")
    return handler


def get_level(level: int | str) -> int:
    if isinstance(level, int):
        return level
    code = logging.getLevelNamesMapping().get(level.upper())
    if not isinstance(code, int):
        raise TypeError(f"Unknown log level: {level!r}")
    return code
