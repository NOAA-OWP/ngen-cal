from __future__ import annotations

import math
import typing

import pandas as pd
import pytest

from ngen.cal.parameter import Uniform
from ngen.cal.run_log import ID_COLS, Score, parameter_log_id_vars
from ngen.cal.variable import VarID


@pytest.mark.parametrize(
    "current, candidate, minmax, expected",
    [
        # min mode: a worse (higher) candidate loses; current is kept
        pytest.param(
            Score(1, 0.5), Score(2, 1.0), "min", Score(1, 0.5), id="min-worse-loses"
        ),
        # min mode: a better (lower) candidate wins
        pytest.param(
            Score(1, 1.0), Score(2, 0.1), "min", Score(2, 0.1), id="min-better-wins"
        ),
        # max mode flips both of the above
        pytest.param(
            Score(1, 1.0), Score(2, 0.5), "max", Score(1, 1.0), id="max-worse-loses"
        ),
        pytest.param(
            Score(1, 0.1), Score(2, 1.0), "max", Score(2, 1.0), id="max-better-wins"
        ),
    ],
)
def test_score_best_picks_winner(
    current: Score,
    candidate: Score,
    minmax: typing.Literal["min", "max"],
    expected: Score,
) -> None:
    assert current.best(candidate, minmax) == expected


def test_score_best_tie_keeps_current() -> None:
    # On a tie, `min`/`max` return the first argument. We rely on this so that
    # an earlier iteration keeps the "best" slot when a later one matches it.
    current = Score(iteration=1, score=0.5)
    tie = Score(iteration=2, score=0.5)
    assert current.best(tie, "min") is current
    assert current.best(tie, "max") is current


def test_score_best_candidate_nan_keeps_current() -> None:
    current = Score(iteration=1, score=0.5)
    nan_candidate = Score(iteration=2, score=math.nan)
    assert current.best(nan_candidate, "min") == current


def test_score_best_current_nan_takes_candidate() -> None:
    nan_current = Score(iteration=1, score=math.nan)
    candidate = Score(iteration=2, score=0.5)
    assert nan_current.best(candidate, "min") == candidate


def test_score_best_both_nan_keeps_current() -> None:
    # `candidate.score` is checked first, so a NaN candidate always loses — even
    # if current is also NaN.
    nan_current = Score(iteration=1, score=math.nan)
    nan_candidate = Score(iteration=2, score=math.nan)
    assert nan_current.best(nan_candidate, "min") == nan_current


def test_parameter_log_id_vars_round_trips_ids() -> None:
    # Shape produced by `read_decision_variables_log`: ID_COLS plus one column
    # per iteration.
    df = pd.DataFrame({"model": ["m"], "param": ["x"], "zone": ["uniform"], "0": [0.1]})
    assert list(df.columns) == [*ID_COLS, "0"]  # guards the premise

    got = list(parameter_log_id_vars(df))

    assert got == [VarID(model="m", name="x", zone=Uniform())]
