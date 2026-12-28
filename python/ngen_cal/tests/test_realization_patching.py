from __future__ import annotations

import contextlib
import json
import pathlib
import sys
import typing

import pytest
import yaml

from ngen.cal._realization import (
    update_realization,
    realization_defined_parameters,
    merge_parameters,
)
from ngen.cal.ngen import Ngen, NgenUniform
from ngen.cal.search_space import SearchSpace


parameter_transformation_tests = [
    (
        "data/cal_params/simple.yaml",
        {
            "bmi_c": {"topmodel::bmi": 1.0, "topmodel::both": 1.0},
            "bmi_fortran": {"nom::bmi": 1.0, "nom::both": 1.0, "nom::realization": 2.5},
        },
    ),
    (
        "data/cal_params/transform.yaml",
        {
            "bmi_c": {"topmodel::both": 1.0, "topmodel::bmi": 50.0},
            "bmi_fortran": {"nom::both": 3, "nom::bmi": 50.0, "nom::realization": 2.5},
        },
    ),
]


@pytest.mark.parametrize("ngen_cal_config,expect", parameter_transformation_tests)
def test_init_values_flow_into_realization(
    ngen_cal_config: str,
    expect: dict[str, dict[str, float]],
):
    """
    Loading a yaml, applying each decision variable's `init` through the
    SearchSpace, and patching the realization should produce the expected
    `model_params` at each submodule (transforms applied, dv-scoped params
    excluded).
    """
    test_dir = pathlib.Path(__file__).resolve().parent
    # transforms.py in tests/ is referenced by transform.yaml as "transforms.derive"
    sys.path.append(str(test_dir))

    config_path = test_dir / ngen_cal_config
    data_dir = config_path.parent

    conf = yaml.safe_load(config_path.read_text())
    with pushd(data_dir):
        _resolve_relative_paths(conf)

    from ngen.cal.main import load_model_config

    model = load_model_config(conf)

    assert isinstance(model.model, Ngen)
    m = model.model.unwrap()
    assert isinstance(m, NgenUniform)

    assert m.ngen_realization is not None
    realization_params = realization_defined_parameters(m.ngen_realization)
    params = merge_parameters(m.params, realization_params)

    space = SearchSpace.from_parameters(params)
    dv_values = [
        var.id.with_value(var.init) for var in space.decision_variables.values()
    ]
    model_variables = space.to_model_variables(dv_values)

    realization = m.ngen_realization.copy(deep=True)
    update_realization(realization, model_variables)

    got = _realization_params_from_dict(
        json.loads(realization.json(by_alias=True, exclude_none=True))
    )
    assert got == expect


@contextlib.contextmanager
def pushd(p: pathlib.Path):
    import os

    old = os.getcwd()
    os.chdir(p)
    try:
        yield
    finally:
        os.chdir(old)


def _resolve_relative_paths(d: dict[str, typing.Any]):
    for k, v in d.items():
        if isinstance(v, dict):
            _resolve_relative_paths(v)
            continue
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, dict):
                    _resolve_relative_paths(x)
        elif isinstance(v, str) and (v.startswith("./") or v.startswith("../")):
            v = pathlib.Path(v).absolute()
            d[k] = v


def _module_params_from_dict(f: dict[str, typing.Any]) -> dict[str, dict[str, float]]:
    def formulation_params(f: dict[str, typing.Any]) -> dict[str, float]:
        return f.get("params", {}).get("model_params", {})

    if f["name"] == "bmi_multi":
        return {
            module["name"]: params
            for module in f.get("params", {}).get("modules", [])
            if (params := formulation_params(module))
        }
    else:
        return {f["name"]: formulation_params(f)}


def _realization_params_from_dict(
    d: dict[str, typing.Any],
) -> dict[str, dict[str, float]]:
    out = {}
    for formulation in d.get("global", {}).get("formulations", []):
        params = _module_params_from_dict(formulation)
        out.update(params)
    return out
