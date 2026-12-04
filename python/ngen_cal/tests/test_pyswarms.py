import sys

import pytest
import numpy as np

from ngen.cal.search import _import_pyswarms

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
