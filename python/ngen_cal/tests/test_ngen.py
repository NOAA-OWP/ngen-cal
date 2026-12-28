from __future__ import annotations

import pathlib
import typing

import pandas as pd
import pydantic
import pytest

from ngen.cal.ngen import (
    Ngen,
    NgenBase,
    NgenExplicit,
    NgenIndependent,
    NgenStrategy,
    NgenUniform,
)
from ngen.cal.run_log import (
    read_decision_variables_log,
    read_model_variables_log,
    update_decision_variables_log,
    update_model_variables_log,
    variables_dataframe,
)
from ngen.cal.variable import VarID


def test_NgenExplicit_strategy_default_value():
    # construct object without validation.
    o = NgenExplicit.construct()
    assert o.strategy == NgenStrategy.explicit


def test_NgenIndependent_strategy_default_value():
    # construct object without validation.
    o = NgenIndependent.construct()
    assert o.strategy == NgenStrategy.independent


def test_NgenUniform_strategy_default_value():
    # construct object without validation.
    o = NgenUniform.construct()
    assert o.strategy == NgenStrategy.uniform


def test_NgenBase_verify_realization(ngen_config: Ngen):
    # session level pytest fixture. take deep copy to avoid pollution
    config = ngen_config.__root__.copy(deep=True)
    assert isinstance(config, NgenBase)

    assert config.ngen_realization is not None, "should have already raised if not None"
    config.ngen_realization.output_root = pathlib.Path("./output_root")

    with pytest.raises(pydantic.ValidationError):
        Ngen.parse_obj(dict(config))


parameter_space_logging_fns = [
    (update_decision_variables_log, read_decision_variables_log),
    (update_model_variables_log, read_model_variables_log),
]


@pytest.mark.parametrize("update_fn, read_fn", parameter_space_logging_fns)
def test_log_variable_space(
    tmp_path: pathlib.Path,
    update_fn: typing.Callable[[pathlib.Path, pd.DataFrame, int], pd.DataFrame],
    read_fn: typing.Callable[[pathlib.Path], pd.DataFrame],
):
    from ngen.cal.parameter import Uniform

    iteration = 0
    MODEL = "test"
    zone = Uniform()
    vars = [VarID(name="p", model=MODEL, zone=zone).with_value(1)]
    params = variables_dataframe(vars)
    _ = update_fn(tmp_path, params, iteration)
    expect = pd.DataFrame(
        [
            {
                "model": var.model,
                "param": var.name,
                "zone": var.zone.as_str(),
                str(iteration): var.value,
            }
            for var in vars
        ]
    )

    got = read_fn(tmp_path)
    assert got.equals(expect)


@pytest.mark.parametrize("update_fn, read_fn", parameter_space_logging_fns)
def test_log_variable_space_warns(
    tmp_path: pathlib.Path,
    update_fn: typing.Callable[[pathlib.Path, pd.DataFrame, int], pd.DataFrame],
    read_fn: typing.Callable[[pathlib.Path], pd.DataFrame],
):
    from ngen.cal.parameter import Uniform

    iteration = 0
    MODEL = "test"
    zone = Uniform()
    vars = [VarID(name="p", model=MODEL, zone=zone).with_value(1)]
    params = variables_dataframe(vars)
    _ = update_fn(tmp_path, params, iteration)

    vars = [v.id.with_value(2) for v in vars]
    new = variables_dataframe(vars)
    with pytest.warns(UserWarning):
        _ = update_fn(tmp_path, new, iteration)
    expect = pd.DataFrame(
        [
            {
                "model": var.model,
                "param": var.name,
                "zone": var.zone.as_str(),
                str(iteration): var.value,
            }
            for var in vars
        ]
    )
    got = read_fn(tmp_path)
    assert got.equals(expect)
