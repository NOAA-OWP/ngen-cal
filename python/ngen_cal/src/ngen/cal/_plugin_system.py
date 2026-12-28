from __future__ import annotations

import pathlib
import typing
from collections.abc import Callable
from types import ModuleType

import pluggy
from pluggy import PluginManager
from typing_extensions import assert_never

# see `_hookspec` module for available hooks
from ngen.cal import PROJECT_SLUG, _hookspec
from ngen.cal import _plugin_dispatch as plugin_dispatch
from ngen.cal._logging import log


def setup_plugin_manager(plugins: list[Callable | ModuleType]) -> PluginManager:
    pm = pluggy.PluginManager(PROJECT_SLUG)
    pm.add_hookspecs(_hookspec)

    for plugin in plugins:
        if isinstance(plugin, Callable):
            pm.register(plugin())
        elif isinstance(plugin, ModuleType):
            pm.register(plugin)
        else:
            assert_never(plugin)

    return pm


def setup_scoped_plugin_manager(spec: type, plugins: list[Callable]) -> PluginManager:
    pm = pluggy.PluginManager(PROJECT_SLUG)
    pm.add_hookspecs(spec)

    for plugin in plugins:
        assert not isinstance(plugin, ModuleType), "function plugins"
        if isinstance(plugin, Callable):
            pm.register(plugin())
        else:
            assert_never(plugin)

    return pm


def setup_model_plugins(
    plugins: list[typing.Callable],
) -> plugin_dispatch.ModelPluginDispatcher:
    from ngen.cal import _hookspec as hookspec

    plugin_manager = plugin_dispatch.ModelPluginDispatcher(
        lambda: setup_scoped_plugin_manager(
            hookspec.ModelHooks,
            plugins,
        )
    )
    return plugin_manager


def register_internal_model_plugins(
    plugin_manager: plugin_dispatch.ModelPluginDispatcher,
    routing_output_path: pathlib.Path,
) -> None:
    from ngen.cal.ngen_hooks.ngen_output import TrouteOutput
    from ngen.cal.ngen_hooks.observations import UsgsObservations

    # t-route outputs
    plugin_manager.register(TrouteOutput(routing_output_path))
    # observations
    plugin_manager.register(UsgsObservations())


def log_loaded_plugins(prefix: str, pm: PluginManager) -> None:
    log.info(f"{prefix} plugins: {loaded_plugins_as_str(pm)}")


def loaded_plugins_as_str(pm: PluginManager) -> str:
    from ngen.cal.utils import type_as_import_string

    plugins: list[str] = []
    for name, plugin in pm.list_name_plugin():
        if not name:
            continue
        # case for a class based plugin. name in this case is the python ref id.
        if name[0].isdigit():
            qualified_name = type_as_import_string(plugin.__class__)
            name = f"{qualified_name} ({name})"

        plugins.append(name)

    return f"{', '.join(plugins)}" if plugins else "none loaded"
