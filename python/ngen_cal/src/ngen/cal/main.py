from __future__ import annotations

import argparse
import os
import pathlib
import types
import typing

import typing_extensions as ty
import yaml

import ngen.cal._workdir as workdir
from ngen.cal import _plugin_system as plugin_system
from ngen.cal import calibration as mod_calibration
from ngen.cal import configuration
from ngen.cal import optimizer as mod_optimizer
from ngen.cal import termination as mod_termination
from ngen.cal import validation as mod_validation
from ngen.cal._logging import log

if typing.TYPE_CHECKING:
    import collections.abc

    import mealpy


def main(args: typing.Iterable[str] | None = None) -> None:
    parsed = parse_args(args)
    run(parsed)


def run(parsed: Args) -> None:
    general, model = load_configs(parsed.config_file)
    initial_setup(general)
    general_plugin_manager = setup_plugins(general)

    # setup plugins
    general_plugin_manager.hook.ngen_cal_configure(config=general)

    workdir_pool = setup_workdir_pool(general)
    optimizer = setup_optimizer(general)
    problem_canceller, opt_terminator, err_queue = mod_termination.setup_termination()

    problem = mod_calibration.setup_problem(
        model,
        workdir_pool,
        problem_canceller,
        general.restart,
    )
    # TODO: impl early stopping
    # TODO: get n_workers?
    optimizer.solve(
        problem,
        # NOTE: decide how to handle this. make init value optional?
        starting_solutions=problem.starting_solutions(),
        n_workers=general.max_workers,
        mode=mod_optimizer.optimizer_mode(optimizer, general.max_workers),
        seed=general.random_seed,  # ty: ignore[invalid-argument-type]
        termination=opt_terminator,
    )

    # TODO: report multiple errors
    # TODO: provide multiple errors to plugins
    errors = mod_termination.drain_errs(err_queue)
    err = next(iter(errors), None)
    general_plugin_manager.hook.ngen_cal_finish(exception=err)
    if err is not None:
        raise RuntimeError(f"calibration failed with {len(errors)} error(s)") from err

    if (
        validation := mod_validation.setup_validation(problem.evaluator, model)
    ) is not None:
        try:
            mod_validation.run_validation(
                validation, workdir_pool, problem.global_best_score.iteration
            )
        except BaseException as e:
            log.exception("validation failed")
            general_plugin_manager.hook.ngen_cal_finish(exception=e)
            raise RuntimeError("validation failed with error:") from e

        general_plugin_manager.hook.ngen_cal_finish(exception=None)


class Args(argparse.Namespace):
    config_file: pathlib.Path


def parse_args(args: collections.abc.Iterable[str] | None = None) -> Args:
    # get the command line parser
    parser = argparse.ArgumentParser(
        description="Calibrate catchments in NGEN NWM architecture."
    )
    parser.add_argument(
        "config_file",
        type=pathlib.Path,
        help="The configuration yaml file for catchments to be operated on",
    )
    return parser.parse_args(args=args, namespace=Args())


def load_configs(
    config_file: pathlib.Path,
) -> tuple[configuration.General, configuration.Model]:
    raw_config = load_config(config_file)
    general = load_general_config(raw_config)
    model = load_model_config(raw_config)
    return general, model


def load_config(config_file: pathlib.Path) -> dict[str, object]:
    with open(config_file) as file:
        return yaml.safe_load(file)


def load_general_config(conf: dict[str, object]) -> configuration.General:
    return configuration.General.parse_obj(conf["general"])


def load_model_config(conf: dict[str, object]) -> configuration.Model:
    return configuration.Model.parse_obj(conf)


def initial_setup(general: configuration.General) -> None:
    # change directory to workdir
    os.chdir(general.workdir)

    # after changing dirs so log files write relative to the workdir root
    setup_logging(general)

    # seed the random number generators if requested
    seed_rng(general.random_seed)


def seed_rng(seed: int | None) -> None:
    import random

    import numpy as np

    random.seed(seed)

    # TODO: replace / update. likely obsolescent.
    np.random.seed(seed)


def setup_plugins(general: configuration.General) -> plugin_system.PluginManager:
    general_plugin_manager = initialize_plugins(
        ty.cast(
            list[ty.Callable | types.ModuleType],
            general.plugins,
        )
    )
    plugin_system.log_loaded_plugins("general", general_plugin_manager)
    return general_plugin_manager


def initialize_plugins(
    plugins: list[ty.Callable | types.ModuleType],
) -> plugin_system.PluginManager:
    plugin_manager = plugin_system.setup_plugin_manager(plugins)
    return plugin_manager


def setup_workdir_pool(general: configuration.General) -> workdir.WorkDirPool:
    return (
        workdir.WorkDirPool.from_restart(general.workdir, general.max_workers)
        if general.restart
        else workdir.WorkDirPool.new(general.workdir, general.max_workers)
    )


def setup_optimizer(general: configuration.General) -> mealpy.Optimizer:
    from ngen.cal.optimizer import configure_optimizer
    from ngen.cal.strategy import Estimation

    match strategy := general.strategy:
        case Estimation():
            parameters = strategy.parameters or {}
            return configure_optimizer(
                strategy.algorithm,
                iterations=general.iterations,
                **parameters,
            )
    raise RuntimeError("unreachable")


def setup_logging(general: configuration.General) -> None:
    from ngen.cal._logging import configure_logging

    if general.log:
        print("setting up logging")
        configure_logging(general.log_level)


if __name__ == "__main__":
    raise SystemExit(main())
