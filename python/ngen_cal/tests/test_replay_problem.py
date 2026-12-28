from __future__ import annotations

import pathlib
import typing

import mealpy
import numpy as np
import pandas as pd
import pytest

from ngen.cal import run_log
from ngen.cal.parameter import Uniform
from ngen.cal.replay_problem import RecordedRunLog, ReplayProblem
from ngen.cal.variable import VarID, VarValue

# Shared single-variable identity used across these tests.
_VAR_ID: typing.Final = VarID(model="m", name="x", zone=Uniform())
_BOUND_NAME: typing.Final = _VAR_ID.as_id_str()


def _build_recorded(
    iterations: list[tuple[int, float, float]],
) -> RecordedRunLog:
    """build a RecordedRunLog directly from (iteration, score, dv_value) tuples"""
    solutions = pd.DataFrame(
        {str(it): [dv] for it, _, dv in iterations},
        index=[_BOUND_NAME],
    )
    objective_values = pd.DataFrame(
        [(it, score) for it, score, _ in iterations],
        columns=["iteration", "value"],
    )
    return RecordedRunLog(solutions=solutions, objective_values=objective_values)


@pytest.fixture
def recorded() -> RecordedRunLog:
    return _build_recorded(
        [
            # (iteration, score, dv)
            (0, 0.5, 0.1),
            (1, 0.8, 0.3),
            (2, 0.2, 0.7),
        ]
    )


def test_recorded_run_log_counts_logged_iterations(recorded: RecordedRunLog) -> None:
    assert len(recorded) == 3


def test_recorded_run_log_from_workdir_missing_logs_returns_none(
    tmp_path: pathlib.Path,
) -> None:
    assert RecordedRunLog.from_workdir(tmp_path, bound_names=[_BOUND_NAME]) is None


def test_recorded_run_log_finds_logged_solution(recorded: RecordedRunLog) -> None:
    def case(input: np.ndarray, expect: float) -> bool:
        value = recorded.find_objective_value(input)
        assert value is not None, (
            f"expected to find objective fn value: {expect} for input: {input}"
        )
        return np.allclose(value, expect)

    assert case(np.array([0.1]), 0.5)
    assert case(np.array([0.3]), 0.8)
    assert case(np.array([0.7]), 0.2)


def test_recorded_run_log_returns_none_for_unseen_solution(
    recorded: RecordedRunLog,
) -> None:
    assert recorded.find_objective_value(np.array([0.999])) is None


class _StubProblem:
    """Satisfies the slice of `NgenCalProblem` that `ReplayProblem` reads."""

    def __init__(self, minmax: typing.Literal["min", "max"] = "min") -> None:
        self.bounds = [mealpy.FloatVar(name=_BOUND_NAME, lb=0.0, ub=1.0)]
        self.minmax: typing.Literal["min", "max"] = minmax

        self.replayed: list[float] = []
        self.obj_func_calls: list[np.ndarray] = []
        self.obj_func_return: float = 0.999

    def starting_solutions(self) -> np.ndarray:
        return np.array([[0.5]])

    def replay_iteration(self, score: float) -> None:
        self.replayed.append(score)

    def obj_func(self, solution: np.ndarray) -> float:
        self.obj_func_calls.append(solution.copy())
        return self.obj_func_return

    @property
    def evaluator(self) -> typing.Any:
        return None

    @property
    def global_best_score(self) -> run_log.Score:
        raise AssertionError("ReplayProblem should not read global_best_score")


def test_replay_problem_returns_logged_score_without_running_model(
    recorded: RecordedRunLog,
) -> None:
    stub = _StubProblem()
    replay = ReplayProblem(problem=stub, recorded=recorded)

    assert np.allclose(replay.obj_func(np.array([0.3])), 0.8)
    assert stub.obj_func_calls == []
    assert np.allclose(stub.replayed, [0.8])


def test_replay_problem_rehydrates_best_via_replay_iteration(
    recorded: RecordedRunLog,
) -> None:
    stub = _StubProblem()
    replay = ReplayProblem(problem=stub, recorded=recorded)

    for dv in (0.1, 0.3, 0.7):
        replay.obj_func(np.array([dv]))

    assert np.allclose(stub.replayed, [0.5, 0.8, 0.2])
    assert stub.obj_func_calls == []


def test_replay_problem_falls_through_to_inner_on_novel_solution(
    recorded: RecordedRunLog,
) -> None:
    stub = _StubProblem()
    stub.obj_func_return = 42.0
    replay = ReplayProblem(problem=stub, recorded=recorded)

    novel = np.array([0.999])
    result = replay.obj_func(novel)

    assert np.allclose(result, 42.0)
    assert len(stub.obj_func_calls) == 1
    np.testing.assert_array_equal(stub.obj_func_calls[0], novel)
    assert stub.replayed == []


def test_replay_problem_resumes_after_replaying_prefix(
    recorded: RecordedRunLog,
) -> None:
    """Covers 'resumed at iteration N, then continued' from old test_restart_1."""
    stub = _StubProblem()
    replay = ReplayProblem(problem=stub, recorded=recorded)

    # Replay two logged solutions, then a novel one.
    replay.obj_func(np.array([0.1]))
    replay.obj_func(np.array([0.3]))
    replay.obj_func(np.array([0.999]))

    assert np.allclose(stub.replayed, [0.5, 0.8])
    assert len(stub.obj_func_calls) == 1


def test_recorded_run_log_from_workdir_round_trips_logged_iterations(
    tmp_path: pathlib.Path,
) -> None:
    """End-to-end: `run_log.record` several iterations into a workdir, read
    them back via `RecordedRunLog.from_workdir`, and verify the result answers
    the same queries as a `RecordedRunLog` built from the same source tuples."""
    iterations = [
        # (iteration, score, dv)
        (0, 0.5, 0.1),
        (1, 0.8, 0.3),
        (2, 0.2, 0.7),
    ]
    for it, score, dv_value in iterations:
        dv = VarValue(id=_VAR_ID, value=dv_value)
        run_log.record(
            score=run_log.Score(iteration=it, score=score),
            best_score=run_log.Score(iteration=it, score=score),
            model_variables=[dv],
            decision_variables=[dv],
            workdir=tmp_path,
        )

    result = RecordedRunLog.from_workdir(tmp_path, bound_names=[_BOUND_NAME])

    assert result is not None
    assert len(result) == len(iterations)
    for _, score, dv_value in iterations:
        value = result.find_objective_value(np.array([dv_value]))
        assert value is not None
        assert np.isclose(value, score)
    assert result.find_objective_value(np.array([0.999])) is None
