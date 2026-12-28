from __future__ import annotations

import dataclasses
import threading
import typing

import mealpy
import numpy as np
import pandas as pd
import typing_extensions as ty

from ngen.cal import _workdir as mod_workdir
from ngen.cal._logging import log

if typing.TYPE_CHECKING:
    import pathlib

    from ngen.cal import problem as mod_problem
    from ngen.cal import run_log


@ty.final
class ReplayProblem(mealpy.Problem):
    """
    ReplayProblem wraps a problem and scores solutions from the logs of a
    previous run. A solution that is not in the logs is evaluated by the
    underlying problem.

    If the seed and optimizer settings match the previous run, the optimizer
    proposes the same solutions, and they are scored from `recorded` without
    running the model.
    """

    def __init__(
        self,
        problem: mod_problem.NgenCalProblem,
        recorded: Recorded,
        **kwargs,
    ) -> None:
        self._problem = problem
        self._recorded = recorded

        self._replayed = 0
        self._resumed = False
        self._mu = threading.RLock()

        super().__init__(
            bounds=problem.bounds,
            minmax=problem.minmax,
            log_to=None,
            **kwargs,
        )

    def starting_solutions(self) -> np.ndarray[np.ndarray[np.float64]]:
        return self._problem.starting_solutions()

    def replay_iteration(self, score: float) -> None: ...

    @ty.override
    def obj_func(self, solution: np.ndarray) -> float:
        # FIXME: figure out a way to avoid looking after resumed w/out taking
        # the lock

        score = self._recorded.find_objective_value(solution)
        if score is not None:
            self._problem.replay_iteration(score)

            with self._mu:
                self._replayed += 1
            return score

        with self._mu:
            first_miss = not self._resumed
            self._resumed = True
            replayed = self._replayed
        if first_miss:
            log.info(
                f"replayed {replayed} of {len(self._recorded)} recorded "
                "evaluations. resuming model runs"
            )
        return self._problem.obj_func(solution)

    @property
    def evaluator(self) -> mod_problem.Evaluator:
        return self._problem.evaluator

    @property
    def global_best_score(self) -> run_log.Score:
        return self._problem.global_best_score


if typing.TYPE_CHECKING:
    # protocol assertion
    _: type[mod_problem.NgenCalProblem] = ReplayProblem


class Recorded(typing.Protocol):
    def find_objective_value(self, solution: np.ndarray) -> float | None: ...
    def __len__(self) -> int: ...


@dataclasses.dataclass(slots=True)
class RecordedRunLog:
    solutions: pd.DataFrame
    """
    wide dataframe of decision variable solutions.

    index: str encoded VarID
    cols: one per iteration; column name type: str
    rows: decision variable
    """

    objective_values: pd.DataFrame
    """
    long dataframe of iterations and objective function scores.

    cols: iteration, value
    """

    def find_objective_value(self, solution: np.ndarray) -> float | None:
        if len(solution) != len(self.solutions):
            raise ValueError(
                f"expected shape {len(self.solutions)}, got {len(solution)}"
            )

        mask = np.isclose(self.solutions, solution.reshape(-1, 1)).all(axis=0)
        if not mask.any():
            return None
        iteration = int(self.solutions.columns.values[mask.argmax()])
        return self.objective_values.loc[
            self.objective_values["iteration"] == iteration, "value"
        ].item()

    def __len__(self) -> int:
        return len(self.objective_values)

    @classmethod
    def from_logs(
        cls,
        objective_log: pd.DataFrame,
        decision_variables_log: pd.DataFrame,
        bound_names: list[str],
    ) -> RecordedRunLog:
        return recorded_evaluations(objective_log, decision_variables_log, bound_names)

    @classmethod
    def from_workdir(
        cls,
        workdir: pathlib.Path | mod_workdir.WorkDirPool,
        bound_names: list[str],
    ) -> RecordedRunLog | None:
        from ngen.cal import run_log

        if isinstance(workdir, mod_workdir.WorkDirPool):
            workdir = workdir.base_dir
        if not run_log.path_decision_variables_log(workdir).exists():
            return None
        path_objective_log = run_log.path_objective_log(workdir)
        if not path_objective_log.exists():
            return None

        decision_variables = run_log.read_decision_variables_log(workdir)
        with open(path_objective_log) as log:
            objective_log = run_log._read_objective_log(log)

        return cls.from_logs(objective_log, decision_variables, bound_names)


def recorded_evaluations(
    objective_log: pd.DataFrame,
    decision_variables_log: pd.DataFrame,
    bound_names: list[str],
) -> RecordedRunLog:
    from ngen.cal import run_log

    ids = [
        id.as_id_str() for id in run_log.parameter_log_id_vars(decision_variables_log)
    ]

    if (sorted_ids := sorted(ids)) != (sorted_bounds := sorted(bound_names)):
        raise ValueError(
            "recorded decision variables do not match the search space. "
            f"recorded: {sorted_ids}. expected: {sorted_bounds}"
        )

    # NOTE: ordered by `bound_names`
    values = (
        decision_variables_log.drop(columns=run_log.ID_COLS)
        .set_axis(ids, axis="index")
        .loc[bound_names]
    )

    if (
        not pd.Index(objective_log["iteration"])
        .symmetric_difference(values.columns.astype(int))
        .empty
    ):
        raise ValueError(
            "objective_log and decision_variables_log contain different iterations"
        )

    return RecordedRunLog(
        solutions=values,
        objective_values=objective_log,
    )


if typing.TYPE_CHECKING:
    # protocol assertion
    _: type[Recorded] = RecordedRunLog
