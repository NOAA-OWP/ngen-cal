from __future__ import annotations

import typing

import mealpy
import numpy as np

from ngen.cal import variable as mod_var

if typing.TYPE_CHECKING:
    import numpy.typing as npt


def decode_dictionary_solution(
    solution: dict[str, float | npt.NDArray[np.float64]],
) -> typing.Sequence[mod_var.DecisionVarValue]:
    out = []
    for key, var_value in solution.items():
        var_id = mod_var.VarID.from_id_str(key)
        assert isinstance(var_value, np.floating), (
            f"I think this should be a numpy float? {type(var_value)=} {var_value=}"
        )
        var_value = float(var_value)
        out.append(var_id.with_value(var_value))
    return out


def as_vars(decision_variables: mod_var.DecisionVars) -> list[mealpy.FloatVar]:
    return [
        mealpy.FloatVar(name=key.as_id_str(), lb=var.min, ub=var.max)
        for key, var in decision_variables.items()
    ]


def initial_values(
    decision_variables: mod_var.DecisionVars,
) -> np.ndarray[np.ndarray[np.float64]]:
    # FIXME: does not support algorithms with multiple starting solutions
    return np.array([np.array([var.init for var in decision_variables.values()])])
