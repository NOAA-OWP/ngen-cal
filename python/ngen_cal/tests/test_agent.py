"""
Test suite for reading and manipulating ngen configration files
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd  # type: ignore
import pytest

if TYPE_CHECKING:
    from ngen.cal.agent import Agent


@pytest.mark.usefixtures("agent", "realization_config")
def test_update_config(agent: "Agent", realization_config: str) -> None:
    """
    Ensure that update config properly updates and serializes the config
    """
    i = 0
    params = pd.DataFrame({"model": "CFE", "0": 4.2, "param": "some_param"}, index=[0])
    id = "tst-1"
    agent.job.workdir = Path(realization_config).parent
    agent.update_config(i, params, id)
    with open(realization_config) as fp:
        data = json.load(fp)
    assert (
        data["catchments"][id]["formulations"][0]["params"]["model_params"][
            "some_param"
        ]
        == 4.2
    )

    df = pd.read_parquet(
        agent.job.workdir / f"ngen_cal_{id}_bmi_parameter_df_state.parquet"
    )
    assert df.to_dict() == params.to_dict()
