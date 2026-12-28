from __future__ import annotations

import dataclasses
import pathlib
import subprocess
import typing

import pandas as pd

from ngen.cal import _realization as mod_realization
from ngen.cal import run_log
from ngen.cal._logging import log

if typing.TYPE_CHECKING:
    import datetime

    import hypy
    from ngen.config import realization as ngen_config

    import ngen.cal._workdir as workdir
    from ngen.cal import _plugin_dispatch as plugin_dispatch
    from ngen.cal import variable as mod_var


class Evaluator(typing.Protocol):
    """
    An Evaluator runs the model for one set of model variable values and scores
    the result.
    """

    def evaluate(
        self,
        iteration: int,
        model_variables: typing.Iterable[mod_var.ModelVarValue],
    ) -> float: ...


@dataclasses.dataclass(frozen=True)
class NgenEvaluator:
    """
    An Evaluator runs the model for one set of model variable values and scores
    the result.

    Each call to `evaluate` runs in its own working directory, acquired from
    `workdir_pool`.
    """

    realization: ngen_config.NgenRealization
    realization_name: str
    cmd: str
    workdir_pool: workdir.WorkDirPool
    plugins: plugin_dispatch.ModelPluginDispatcher
    eval_nexus: hypy.Nexus
    objective_fn: typing.Callable[[pd.Series], float]

    def evaluate(
        self,
        iteration: int,
        model_variables: typing.Iterable[mod_var.ModelVarValue],
    ) -> float:
        """
        `evaluate` runs the model with `model_variables` and returns its score.

        If the model exits with an error, it logs the failure and returns
        `failure_score`.
        """
        realization = self.realization.copy(deep=True)
        mod_realization.update_realization(realization, model_variables)

        with self.workdir_pool.acquire() as wd:
            self._write_realization(realization, wd.path)

            try:
                run_command(self.cmd, wd.path)
            except subprocess.CalledProcessError as err:
                # TODO: cancel scheduled workdir cleanup
                log.exception(
                    f"iteration {iteration}: model exited with status "
                    f"{err.returncode}. see {run_log.path_ngen_log(wd.path)}",
                )
                # NOTE: ngen_cal_model_iteration_finish is not called
                raise

            # TODO: add job meta parameter
            sim = self.plugins.ngen_cal_model_output(self.eval_nexus)
            score = self.objective_fn(sim)

            # TODO: migrate plugin to new JobMeta
            self.plugins.ngen_cal_model_iteration_finish(
                iteration,
                JobMeta(
                    root_dir=self.workdir_pool.base_dir,
                    workdir=wd.path,
                    log_file=run_log.path_ngen_log(wd.path),
                ),
            )
        return score

    def _write_realization(
        self,
        realization: ngen_config.NgenRealization,
        workdir: pathlib.Path,
    ) -> None:
        with open(workdir / self.realization_name, "w") as fp:
            fp.write(realization.json(by_alias=True, exclude_none=True))


# NOTE: obsoletes ngen.cal.meta.JobMeta
@dataclasses.dataclass(frozen=True, slots=True)
class JobMeta:
    root_dir: pathlib.Path
    workdir: pathlib.Path
    log_file: pathlib.Path


if typing.TYPE_CHECKING:
    # protocol assertion
    _: type[Evaluator] = NgenEvaluator


def observations(
    plugins: plugin_dispatch.ModelPluginDispatcher,
    nexus: hypy.Nexus,
    start_time: datetime.datetime,
    end_time: datetime.datetime,
) -> pd.Series:
    # TODO: derive this from realization config
    simulation_interval = pd.Timedelta(3600, unit="s")
    simulation_interval = typing.cast(pd.Timedelta, simulation_interval)
    obs = plugins.ngen_cal_model_observations(
        nexus=nexus,
        start_time=start_time,
        end_time=end_time,
        simulation_interval=simulation_interval,
    )
    obs.rename("obs_flow", inplace=True)
    return obs


def curry_objective_function(
    observed_hydrograph: pd.Series,
    objective: typing.Callable[[pd.Series, pd.Series], float],
    eval_range: tuple[datetime.datetime, datetime.datetime] | None = None,
) -> typing.Callable[[pd.Series], float]:
    def calculate_objective_function(simulated_hydrograph: pd.Series) -> float:
        df = pd.merge(
            simulated_hydrograph,
            observed_hydrograph,
            left_index=True,
            right_index=True,
        )
        if eval_range:
            df = df.loc[eval_range[0] : eval_range[1]]
        if df.empty:
            lines = ["Cannot compute objective function, do time indicies align?"]
            if eval_range:
                lines.append(f"eval range: [{eval_range[0]!s} : {eval_range[1]!s}]")
            lines.extend(
                (
                    f"sim interval: [{simulated_hydrograph.index.min()!s} : {simulated_hydrograph.index.max()!s}]",
                    f"obs interval: [{observed_hydrograph.index.min()!s} : {observed_hydrograph.index.max()!s}]",
                )
            )
            log.warning("\n\t".join(lines))

        # Evaluate custom objective function providing simulated, observed series
        return objective(df["obs_flow"], df["sim_flow"])
        # NOTE: consider
        # return objective(df.iloc[:, 0], df.iloc[:, 1])

    return calculate_objective_function


def run_command(
    cmd: str,
    workdir: pathlib.Path,
    log_file: pathlib.Path | None = None,
) -> None:
    """default log_file location used if log_file is not provided"""
    if log_file is None:
        log_file = run_log.path_ngen_log(workdir)
    with open(log_file, "a+") as fp:
        # TODO: check if shell really needs to be on
        subprocess.check_call(cmd, stdout=fp, stderr=fp, shell=True, cwd=workdir)
