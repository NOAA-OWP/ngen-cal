from __future__ import annotations

import concurrent.futures
import threading
import typing

if typing.TYPE_CHECKING:
    import datetime

    import hypy
    import pandas as pd
    import pluggy

    from ngen.cal import meta
    from ngen.cal import ngen as mod_ngen

    _R = typing.TypeVar("_R")
    _P = typing.ParamSpec("_P")


class ModelPluginDispatcher:
    def __init__(
        self, intialize_plugins_fn: typing.Callable[[], pluggy.PluginManager]
    ) -> None:
        # TODO: This means exceptions in the main thread must be caught and handled in order to signal threads to exit gracefully.
        #       For this reason, it is recommended that ThreadPoolExecutor not be used for long-running tasks.
        # link: https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.ThreadPoolExecutor

        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="model_plugin_dispatcher",
        )
        self._thread = self._executor.submit(threading.current_thread).result()
        self._plugin_manager: pluggy.PluginManager = self._submit(intialize_plugins_fn)

    def _submit(
        self,
        hook: typing.Callable[_P, _R],
        *args: _P.args,
        **kwargs: _P.kwargs,
    ) -> _R:
        # Re-entrant call from inside a plugin: run inline, or we'd deadlock.
        if threading.current_thread() is self._thread:
            return hook(*args, **kwargs)
        # Blocks the caller; plugin exceptions re-raise in the calling thread.
        return self._executor.submit(hook, *args, **kwargs).result()

    # TODO: don't love this
    def log_loaded(self) -> None:
        from ngen.cal._plugin_system import log_loaded_plugins

        log_loaded_plugins("model", self._plugin_manager)

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        self._executor.shutdown(wait, cancel_futures=cancel_futures)

    def register(self, plugin: object, name: str | None = None) -> str | None:
        return self._submit(self._plugin_manager.register, plugin, name=name)

    def ngen_cal_model_configure(self, config: mod_ngen.ModelExec) -> None:
        return self._submit(
            self._plugin_manager.hook.ngen_cal_model_configure, config=config
        )

    def ngen_cal_model_observations(
        self,
        nexus: hypy.Nexus,
        start_time: datetime.datetime,
        end_time: datetime.datetime,
        simulation_interval: pd.Timedelta,
    ) -> pd.Series:
        return self._submit(
            self._plugin_manager.hook.ngen_cal_model_observations,
            nexus=nexus,
            start_time=start_time,
            end_time=end_time,
            simulation_interval=simulation_interval,
        )

    def ngen_cal_model_output(self, nexus: hypy.Nexus) -> pd.Series:
        return self._submit(
            self._plugin_manager.hook.ngen_cal_model_output,
            nexus=nexus,
        )

    def ngen_cal_model_iteration_finish(
        self, iteration: int, info: meta.JobMeta
    ) -> None:
        return self._submit(
            self._plugin_manager.hook.ngen_cal_model_iteration_finish,
            iteration=iteration,
            info=info,
        )

    # NOTE: this would be after solve returns
    def ngen_cal_model_validation_cmd(self, binary: str, args: str) -> tuple[str, str]:
        return self._submit(
            self._plugin_manager.hook.ngen_cal_model_validation_cmd,
            binary=binary,
            args=args,
        )
