from __future__ import annotations

import typing

from ngen.cal import _hydrofabric as hydrofabric
from ngen.cal import _plugin_system as plugin_system
from ngen.cal import _realization as mod_realization
from ngen.cal import configuration, search_space
from ngen.cal import evaluator as mod_evaluator
from ngen.cal import problem as mod_problem
from ngen.cal._logging import log

if typing.TYPE_CHECKING:
    import datetime

    from ngen.config import realization as ngen_config

    import ngen.cal._workdir as workdir
    from ngen.cal import _plugin_dispatch as plugin_dispatch
    from ngen.cal import canceller as mod_canceller
    from ngen.cal import model as mod_model
    from ngen.cal import ngen as mod_ngen
    from ngen.cal import parameter as mod_parameter


# setup_problem, setup_plugins, setup_search_space,
# determine_evaluation_period, build_command, setup_restart
def setup_problem(
    model: configuration.Model,
    workdir_pool: workdir.WorkDirPool,
    canceller: mod_canceller.Canceller,
    restart: bool = False,
) -> mod_problem.NgenCalProblem:
    from ngen.cal.ngen import NgenUniform

    inner = model.model.unwrap()
    match inner:
        case NgenUniform():
            # configure plugins
            plugins = setup_plugins(inner)

            plugins.ngen_cal_model_configure(inner)

            # read realization
            realization = mod_realization.read_realization(inner.realization)

            # get eval period
            evaluation_period = determine_evaluation_period(
                realization, inner.eval_params
            )

            # find eval nexus
            eval_nexus = hydrofabric.find_eval_feature(
                inner.hydrofabric, inner.eval_feature
            )

            # retrieve observations
            obs = mod_evaluator.observations(
                plugins,
                eval_nexus,
                realization.time.start_time,
                realization.time.end_time,
            )

            objective_function = mod_evaluator.curry_objective_function(
                obs, inner.eval_params.objective, evaluation_period
            )
            target = inner.eval_params.target

            search_space = setup_search_space(inner.params, realization)

            evaluator = mod_evaluator.NgenEvaluator(
                realization=realization,
                realization_name=inner.realization.name,
                cmd=build_command(inner),
                workdir_pool=workdir_pool,
                plugins=plugins,
                eval_nexus=eval_nexus,
                objective_fn=objective_function,
            )

            problem = mod_problem.NgenProblem(
                canceller=canceller,
                search_space=search_space,
                evaluator=evaluator,
                minmax=target,
            )
            return setup_restart(problem, workdir_pool) if restart else problem

        case _:
            raise RuntimeError(f"unsupported type: {type(inner)}")


def setup_restart(
    problem: mod_problem.NgenCalProblem,
    workdir_pool: workdir.WorkDirPool,
) -> mod_problem.NgenCalProblem:
    from ngen.cal import replay_problem

    recorded = replay_problem.RecordedRunLog.from_workdir(
        workdir_pool,
        [b.name for b in problem.bounds],
    )
    if recorded is None:
        log.info("no state to restart from")
        return problem
    return replay_problem.ReplayProblem(problem=problem, recorded=recorded)


def setup_plugins(
    model: mod_ngen.NgenBase,
) -> plugin_dispatch.ModelPluginDispatcher:
    # setup plugins
    loaded = plugin_system.setup_model_plugins(
        typing.cast(list[typing.Callable], model.plugins)
    )
    plugin_system.register_internal_model_plugins(loaded, model.routing_output)
    loaded.log_loaded()
    return loaded


def setup_search_space(
    config_parameters: typing.Mapping[str, typing.Sequence[mod_parameter.Parameter]],
    realization: ngen_config.NgenRealization,
) -> search_space.SearchSpace:
    realization_parameters = mod_realization.realization_defined_parameters(realization)
    parameters = mod_realization.merge_parameters(
        config_parameters, realization_parameters
    )

    # TODO: what to do if there are no parameters?
    # TODO: come up with a way to 'namespace' parameters
    # TODO: implement zones
    # if inner.params:
    return search_space.SearchSpace.from_parameters(parameters)


def determine_evaluation_period(
    realization: ngen_config.NgenRealization,
    evaluation_options: mod_model.EvaluationOptions,
) -> tuple[datetime.datetime, datetime.datetime]:
    # NOTE: I don't think its ever validated that the eval time is a subset of
    # the sim time? this should be moved up into the config validation phase.
    # NOTE: refactor this function into a method on a different object.
    return (
        evaluation_options.evaluation_start or realization.time.start_time,
        evaluation_options.evaluation_stop or realization.time.end_time,
    )


def build_command(model: mod_model.ModelExec) -> str:
    return f"{model.get_binary()} {model.get_args()}"
