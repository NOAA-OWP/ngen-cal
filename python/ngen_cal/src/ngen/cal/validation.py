from __future__ import annotations

import pathlib
import typing

from ngen.cal import configuration
from ngen.cal import evaluator as mod_evaluator

if typing.TYPE_CHECKING:
    import hypy
    from ngen.config import realization as ngen_config

    from ngen.cal import _plugin_dispatch as plugin_dispatch
    from ngen.cal import _workdir as workdir
    from ngen.cal import model as mod_model


def run_validation(
    validation: mod_evaluator.Evaluator,
    workdir_pool: workdir.WorkDirPool,
    best_iteration: int,
) -> None:
    from ngen.cal import run_log

    df = run_log.read_decision_variables_log(workdir_pool)
    dvs = run_log.iteration_decision_variables(df, best_iteration)
    # TODO: pass something other than -1 as iteration
    validation.evaluate(-1, dvs)


def setup_validation(
    evaluator: mod_evaluator.NgenEvaluator,
    model: configuration.Model,
) -> mod_evaluator.Evaluator | None:
    from ngen.cal.ngen import NgenBase

    inner: NgenBase = model.model.unwrap()

    if inner.val_params is None:
        return None

    bin, _, args = evaluator.cmd.partition(" ")

    return setup_validation_evaluator(
        evaluator.plugins,
        realization_name=evaluator.realization_name,
        realization=evaluator.realization,
        eval_nexus=evaluator.eval_nexus,
        eval_options=inner.eval_params,
        val_options=inner.val_params,
        bin_args=(bin, args),
        workdir_pool=evaluator.workdir_pool,
    )


# TODO: clean up parameters
def setup_validation_evaluator(
    plugins: plugin_dispatch.ModelPluginDispatcher,
    realization_name: str,
    realization: ngen_config.NgenRealization,
    eval_nexus: hypy.Nexus,
    eval_options: mod_model.EvaluationOptions,
    val_options: mod_model.ValidationOptions,
    # NOTE: this sucks
    bin_args: tuple[str, str],
    workdir_pool: workdir.WorkDirPool,
) -> mod_evaluator.NgenEvaluator:
    realization = realization.copy(deep=True)

    sim_start, sim_end = val_options.sim_interval()
    # get eval period
    evaluation_period = val_options.evaluation_interval()
    eval_start_time, eval_end_time = evaluation_period

    # retrieve observations
    obs = mod_evaluator.observations(
        plugins,
        eval_nexus,
        eval_start_time,
        eval_end_time,
    )

    objective_fn = val_options.objective or eval_options.objective
    objective_function = mod_evaluator.curry_objective_function(
        obs, objective_fn, evaluation_period
    )

    # NOTE: this must be done before updating t-route config
    realization.time.start_time = sim_start
    realization.time.end_time = sim_end

    if realization.routing is not None:
        import yaml

        troute_config_path = realization.routing.config
        troute_config = yaml.safe_load(troute_config_path.read_text())
        _update_troute_config(realization, troute_config)
        here = pathlib.Path(".")
        # NOTE: not ideal to put this in the workspace dir, but its fine
        troute_config_path_validation = here / troute_config_path.with_name(
            "troute_validation.yaml"
        )
        with troute_config_path_validation.open("w") as fp:
            yaml.dump(troute_config, fp)

        # NOTE: do this before `update_config` is called so the right path is written to disk
        realization.routing.config = troute_config_path_validation
    else:
        print("NOTE: routing block is not present in realization.")

    binary, args = bin_args
    cmd = f"{binary} {args}"
    c = plugins.ngen_cal_model_validation_cmd(binary=binary, args=args)
    if c is not None:
        binary, args = c
        cmd = f"{binary} {args}"
        print(f"binary and args overridden. using: {cmd!r}")

    return mod_evaluator.NgenEvaluator(
        realization=realization,
        realization_name=realization_name,
        cmd=cmd,
        workdir_pool=workdir_pool,
        plugins=plugins,
        eval_nexus=eval_nexus,
        objective_fn=objective_function,
    )


def _update_troute_config(
    realization: ngen_config.NgenRealization,
    troute_config: dict[str, typing.Any],
) -> None:
    start = realization.time.start_time
    end = realization.time.end_time
    duration = (end - start).total_seconds()

    troute_config["compute_parameters"]["restart_parameters"]["start_datetime"] = (
        start.strftime("%Y-%m-%d %H:%M:%S")
    )

    forcing_parameters = troute_config["compute_parameters"]["forcing_parameters"]
    dt = forcing_parameters["dt"]
    nts, r = divmod(duration, dt)
    assert r == 0, "routing timestep is not evenly divisible by ngen_timesteps"
    forcing_parameters["nts"] = nts
