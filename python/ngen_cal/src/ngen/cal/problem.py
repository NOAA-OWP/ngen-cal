from __future__ import annotations

import threading
import typing

import mealpy
import numpy as np
import typing_extensions as ty

from ngen.cal import mealpy_adapter, run_log, search_space
from ngen.cal._logging import log

if typing.TYPE_CHECKING:
    from mealpy.utils import space

    from ngen.cal import canceller as mod_canceller
    from ngen.cal import evaluator as mod_evaluator


class NgenCalProblem(typing.Protocol):
    def starting_solutions(self) -> np.ndarray[np.ndarray[np.float64]]: ...
    def obj_func(self, solution: np.ndarray) -> float: ...
    def replay_iteration(self, score: float) -> None: ...

    @property
    def bounds(self) -> typing.Sequence[space.BaseVar]: ...
    @property
    def minmax(self) -> str: ...
    # TODO: remove and refactor
    @property
    def evaluator(self) -> mod_evaluator.Evaluator: ...
    @property
    def global_best_score(self) -> run_log.Score: ...


@ty.final
class NgenProblem(mealpy.Problem):
    def __init__(
        self,
        canceller: mod_canceller.Canceller,
        search_space: search_space.SearchSpace,
        evaluator: mod_evaluator.Evaluator,
        minmax: typing.Literal["min", "max"] = "min",
        **kwargs,
    ) -> None:
        self._evaluator = evaluator
        bounds = mealpy_adapter.as_vars(search_space.decision_variables)
        self._search_space = search_space

        self._canceller = canceller

        # SAFETY: concurrent.futures.ThreadPoolExecutor guarantees that tasks
        # are submitted in the order they are received.
        self._nfe = 0
        # NOTE: this isn't _strictly_ necessary b.c. GIL
        self._nfe_mu = threading.RLock()

        self._best_score: run_log.Score | None = None
        self._run_log_mu = threading.RLock()

        super().__init__(bounds=bounds, minmax=minmax, log_to=None, **kwargs)

    def starting_solutions(self) -> np.ndarray[np.ndarray[np.float64]]:
        return mealpy_adapter.initial_values(self._search_space.decision_variables)

    def increment_iteration(self) -> int:
        with self._nfe_mu:
            iteration = self._nfe
            self._nfe += 1
        return iteration

    def replay_iteration(self, score: float) -> None:
        iteration = self.increment_iteration()
        iteration_score = run_log.Score(iteration=iteration, score=score)
        self._set_global_best_score(iteration_score)

    @ty.override
    def obj_func(self, solution: np.ndarray) -> float:
        if self._canceller.done():
            return float("nan")

        iteration = self.increment_iteration()
        decision_variables = self._search_space.verify_decision_variable_solution(
            mealpy_adapter.decode_dictionary_solution(self.decode_solution(solution))
        )
        assert len(decision_variables) > 0, "invariant: need decision variables"
        model_variables = self._search_space.to_model_variables_unchecked(
            decision_variables
        )

        # TODO: shutdown all running evaluators if an error occurs.
        try:
            score = self._evaluator.evaluate(iteration, model_variables)
        except BaseException as e:
            log.exception(
                f"evaluation failed at iteration {iteration}; stopping calibration"
            )
            self._canceller.fail(e)
            return float("nan")

        with self._run_log_mu:
            iteration_score = run_log.Score(iteration=iteration, score=score)
            global_best = self._set_global_best_score(iteration_score)
            run_log.record(
                score=iteration_score,
                best_score=global_best,
                model_variables=model_variables,
                decision_variables=decision_variables,
            )
        return score

    def _set_global_best_score(self, score: run_log.Score) -> run_log.Score:
        with self._run_log_mu:
            if self._best_score is None:
                self._best_score = score
            score = self._best_score.best(score, self.minmax)
            self._best_score = score

        return score

    @property
    def global_best_score(self) -> run_log.Score:
        with self._run_log_mu:
            assert self._best_score is not None, "invariant: no best score set"
            return self._best_score

    @property
    def evaluator(self) -> mod_evaluator.Evaluator:
        return self._evaluator
