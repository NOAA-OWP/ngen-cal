import pytest
import numpy as np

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
