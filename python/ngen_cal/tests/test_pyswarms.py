import importlib
import sys
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
import numpy as np

from ngen.cal.configuration import General
from ngen.cal.search import _import_pyswarms, dds

from .utils import general_w_defaults

if TYPE_CHECKING:
    from ngen.cal.calibration_cathment import CalibrationCatchment
    from ngen.cal.agent import Agent

"""
    Test suite for the optional pyswarms dependency (the `swarm` extra)
"""

@pytest.mark.swarm
def test_pyswarms_canary() -> None:
    """
        Test pyswarms can run a trivial global-best PSO optimization
    """
    import pyswarms

    np.random.seed(42)
    dimensions = 2
    bound = 5.0
    lower = np.full(dimensions, -bound)
    upper = np.full(dimensions, bound)

    def sum_of_squares(x: np.ndarray) -> np.ndarray:
        return np.sum(x**2, axis=1)

    optimizer = pyswarms.single.GlobalBestPSO(
        n_particles=5,
        dimensions=dimensions,
        options={'c1': 0.5, 'c2': 0.3, 'w': 0.9},
        bounds=(lower, upper),
    )
    cost, pos = optimizer.optimize(sum_of_squares, iters=5, verbose=False)

    assert np.isfinite(cost)
    assert pos.shape == (dimensions,)
    assert np.all(pos >= lower)
    assert np.all(pos <= upper)


def test_import_pyswarms_missing_raises_helpful_error(monkeypatch) -> None:
    """
        Test the pyswarms import helper raises a helpful, chained ImportError when pyswarms is absent
    """
    monkeypatch.setitem(sys.modules, 'pyswarms', None)

    with pytest.raises(ImportError) as excinfo:
        _import_pyswarms()

    assert "ngen.cal[swarm]" in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, ImportError)

@pytest.mark.swarm
def test_import_pyswarms_returns_module() -> None:
    """
        Test the pyswarms import helper returns the pyswarms module when it is installed
    """
    ps = _import_pyswarms()

    assert hasattr(ps.single, 'GlobalBestPSO')


class _StandInAgent:
    """
        Minimal stand-in for an Agent that records any attempt at duplication
    """
    def __init__(self) -> None:
        self.parameters = {'particles': 4, 'pool': 1}
        self.duplicate_calls = 0

    def duplicate(self) -> "_StandInAgent":
        self.duplicate_calls += 1
        return _StandInAgent()


def test_pso_search_missing_pyswarms_fails_before_work(monkeypatch) -> None:
    """
        Test pso_search raises the helpful ImportError before creating a pool or duplicating agents
    """
    import ngen.cal.search as search

    monkeypatch.setitem(sys.modules, 'pyswarms', None)
    pool_calls = []
    monkeypatch.setattr(search.pool, 'Pool', lambda *args, **kwargs: pool_calls.append((args, kwargs)))
    agent = _StandInAgent()

    with pytest.raises(ImportError) as excinfo:
        search.pso_search(0, 1, agent)

    assert "ngen.cal[swarm]" in str(excinfo.value)
    assert pool_calls == []
    assert agent.duplicate_calls == 0


def _general_with_algorithm(algorithm: str, workdir) -> General:
    """
        Build a General configuration using the given search algorithm
    """
    conf = {
        **general_w_defaults,
        "strategy": {"type": "estimation", "algorithm": algorithm},
        "workdir": workdir,
    }
    return General(**conf)


def test_main_pso_missing_pyswarms_fails_fast(monkeypatch, tmp_path) -> None:
    """
        Test the CLI main() raises the helpful ImportError for PSO before any model or plugin setup
    """
    import ngen.cal.__main__ as cli

    general = _general_with_algorithm("pso", tmp_path)
    monkeypatch.setitem(sys.modules, 'pyswarms', None)
    model_mock = MagicMock()
    plugin_manager_mock = MagicMock()
    monkeypatch.setattr(cli, 'Model', model_mock)
    monkeypatch.setattr(cli, 'setup_plugin_manager', plugin_manager_mock)

    with pytest.raises(ImportError) as excinfo:
        cli.main(general, {})

    assert "ngen.cal[swarm]" in str(excinfo.value)
    model_mock.assert_not_called()
    plugin_manager_mock.assert_not_called()


class _ModelSentinel(Exception):
    """
        Raised by a patched Model to prove startup proceeded past the PSO dependency check
    """


def test_main_dds_missing_pyswarms_skips_check(monkeypatch, tmp_path) -> None:
    """
        Test the CLI main() does not require pyswarms when a non-PSO algorithm is selected
    """
    import ngen.cal.__main__ as cli

    general = _general_with_algorithm("dds", tmp_path)
    monkeypatch.setitem(sys.modules, 'pyswarms', None)
    monkeypatch.setattr(cli, 'Model', MagicMock(side_effect=_ModelSentinel))

    with pytest.raises(_ModelSentinel):
        cli.main(general, {})


def test_modules_import_without_pyswarms(monkeypatch) -> None:
    """
        Test the search and CLI modules can be freshly imported when pyswarms is absent
    """
    import ngen.cal

    monkeypatch.setitem(sys.modules, 'pyswarms', None)
    for name in ('search', '__main__'):
        # Restore both the sys.modules entry and the parent package attribute after the test
        monkeypatch.delitem(sys.modules, f'ngen.cal.{name}', raising=False)
        monkeypatch.setattr(ngen.cal, name, getattr(ngen.cal, name, None), raising=False)

    importlib.import_module('ngen.cal.search')
    importlib.import_module('ngen.cal.__main__')


@pytest.mark.usefixtures("catchment", "agent")
def test_dds_without_pyswarms(monkeypatch, catchment: 'CalibrationCatchment', agent: 'Agent') -> None:
    """
        Test the DDS search path runs when pyswarms is absent
    """
    monkeypatch.setitem(sys.modules, 'pyswarms', None)

    dds(1, 2, catchment, agent)
    assert catchment.best_score == 0.0
    assert catchment.best_params == '2'
