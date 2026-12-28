from __future__ import annotations

import queue
import threading
import typing

from ngen.cal.canceller import Canceller

from ngen.cal import parameter, run_log, search_space
from ngen.cal.problem import NgenProblem

if typing.TYPE_CHECKING:
    from ngen.cal import variable as mod_var


class _StubEvaluator:
    """Minimum shape to satisfy the `Evaluator` Protocol."""

    def __init__(self, scores: list[float] | None = None) -> None:
        self.scores = scores or []
        self.calls: list[int] = []

    def evaluate(
        self,
        iteration: int,
        model_variables: typing.Iterable[mod_var.ModelVarValue],
    ) -> float:
        self.calls.append(iteration)
        return self.scores[iteration]


def _make_problem(
    minmax: typing.Literal["min", "max"] = "min",
    scores: list[float] | None = None,
) -> tuple[NgenProblem, _StubEvaluator]:
    canceller = Canceller(threading.Event(), queue.Queue())
    space = search_space.SearchSpace.from_parameters(
        {"m": [parameter.Parameter(param="x", min=0.0, max=1.0, init=0.5)]}
    )
    evaluator = _StubEvaluator(scores)
    problem = NgenProblem(
        canceller=canceller,
        search_space=space,
        evaluator=evaluator,
        minmax=minmax,
    )
    return problem, evaluator


def test_increment_iteration_counts_up_from_zero() -> None:
    problem, _ = _make_problem()
    assert [problem.increment_iteration() for _ in range(3)] == [0, 1, 2]


def test_replay_iteration_records_first_score_as_best() -> None:
    problem, _ = _make_problem(minmax="min")
    problem.replay_iteration(0.5)
    assert problem.global_best_score == run_log.Score(iteration=0, score=0.5)


def test_replay_iteration_keeps_better_min_score_across_calls() -> None:
    problem, _ = _make_problem(minmax="min")
    problem.replay_iteration(0.5)
    problem.replay_iteration(1.0)  # worse in min mode
    assert problem.global_best_score == run_log.Score(iteration=0, score=0.5)
    problem.replay_iteration(0.1)  # better in min mode
    assert problem.global_best_score == run_log.Score(iteration=2, score=0.1)


def test_replay_iteration_keeps_better_max_score_across_calls() -> None:
    problem, _ = _make_problem(minmax="max")
    problem.replay_iteration(0.5)
    problem.replay_iteration(1.0)  # better in max mode
    assert problem.global_best_score == run_log.Score(iteration=1, score=1.0)


def test_replay_iteration_advances_shared_iteration_counter() -> None:
    """After N replays, the next real evaluation sees iteration N."""
    problem, _ = _make_problem(minmax="min")
    for score in (0.5, 0.3, 0.2):
        problem.replay_iteration(score)
    assert problem.increment_iteration() == 3
