from __future__ import annotations

import mealpy
import warnings
import numpy as np
import typing_extensions as typing

if typing.TYPE_CHECKING:
    import numpy.typing as npt
    from mealpy.utils import agent as mod_agent
    from mealpy.utils import target as mod_target


class OriginalDDS(mealpy.Optimizer):
    """
    Dynamically Dimensioned Search (Tolson & Shoemaker, 2007)
    https://doi.org/10.1029/2005WR004723

    Single-solution greedy search. One epoch == one objective evaluation.

    epoch: number of iterations
    neighborhood_size: perturbation size as a fraction of each variable's range
            (paper default 0.2)
    n_init: uniform random samples used to pick the start point when no
            starting solution is supplied; None -> max(5, round(0.005 * epoch))
    """

    epoch: int
    neighborhood_size: float = 0.2
    problem: mealpy.Problem
    sigma: npt.NDArray[np.float64]

    def __init__(
        self,
        epoch: int,
        neighborhood_size: float = 0.2,
        n_init: int | None = None,
        **kwargs,
    ) -> None:
        if (pop_size := kwargs.get("pop_size")) is not None and pop_size != 1:
            warnings.warn(
                "DDS supports a population size of 1. ignoring provided pop_size kwarg",
                RuntimeWarning,
                stacklevel=2,
            )
        super().__init__(**kwargs)

        self.epoch = self.validator.check_int("epoch", epoch, [2, 1_000_000])
        if not 0.0 < neighborhood_size <= 1.0:
            raise ValueError("r must be in (0, 1].")
        self.neighborhood_size = float(neighborhood_size)
        self.n_init = n_init
        self.pop_size = 1
        self.set_parameters(["epoch", "neighborhood_size", "n_init"])
        self.sort_flag = False
        self.is_parallelizable = False

    @typing.override
    def initialize_variables(self) -> None:
        # Called by solve() once self.problem exists
        if typing.TYPE_CHECKING:
            self.problem.ub = typing.cast(np.ndarray, self.problem)
            self.problem.lb = typing.cast(np.ndarray, self.problem)
        self.sigma: np.ndarray = self.neighborhood_size * (
            self.problem.ub - self.problem.lb
        )
        # Section 2.2 [18]
        # > After initial testing, it was decided that in the absence of a
        # > specific initial solution, a simple approach to reduce DDS
        # > sensitivity to a poor randomly sampled initial solution was to
        # > initialize DDS to the best of M uniform random solutions, where M is
        # > the largest integer of 0.005m and 5. [m=max function evaluations]
        self._n_init = (
            self.n_init
            if self.n_init is not None
            else max(5, round(0.005 * self.epoch))
        )

    @typing.override
    def initialization(self) -> None:
        # self.pop is already set if the caller passed starting_solutions=[x0]
        if self.pop is None:
            samples = self.generate_population(self._n_init)
            pick = min if self.problem.minmax == "min" else max
            self.pop = [pick(samples, key=lambda a: a.target.fitness)]

    @typing.override
    def amend_solution(self, solution: np.ndarray) -> np.ndarray:
        # DDS bound handling
        if typing.TYPE_CHECKING:
            self.problem.ub = typing.cast(np.ndarray, self.problem)
            self.problem.lb = typing.cast(np.ndarray, self.problem)
        lb, ub = self.problem.lb, self.problem.ub
        below, above = solution < lb, solution > ub
        # Figure 1. Step 4.2
        x = np.where(below, lb + (lb - solution), solution)
        x = np.where(below & (x > ub), lb, x)
        # Figure 1. Step 4.3
        x = np.where(above, ub - (solution - ub), x)
        x = np.where(above & (x < lb), ub, x)
        return x

    def _not_worse(self, new: mod_target.Target, current: mod_target.Target) -> bool:
        # DDS accepts ties; mealpy's compare_target is strict
        if self.problem.minmax == "min":
            return new.fitness <= current.fitness
        return new.fitness >= current.fitness

    @typing.override
    def evolve(self, epoch: int) -> None:
        if typing.TYPE_CHECKING:
            self.pop = typing.cast(list[mod_agent.Agent], self.pop)
            self.generator = typing.cast(np.random.Generator, self.generator)
            self.problem.n_dims = typing.cast(int, self.problem.n_dims)

        best = self.pop[0]

        # see Figure 1 in https://doi.org/10.1029/2005WR004723
        # Figure 1. Step 3.1
        # probability a dv is included in the set using the current iteration
        inclusion_probability = 1.0 - np.log(epoch) / np.log(self.epoch)

        # Figure 1. Step 3.2
        # select a random set of variables to modify
        mask = self.generator.binomial(
            1, inclusion_probability, self.problem.n_dims
        ).astype("bool")
        # Figure 1. Step 3.3
        if not mask.any():
            mask[self.generator.integers(self.problem.n_dims)] = True

        # Perturb the current best in the selected dimensions
        x_new = best.solution.copy()
        # Figure 1. Step 4.1
        x_new[mask] += self.sigma[mask] * self.generator.standard_normal(
            int(mask.sum())
        )
        # Figure 1. Step 4.{2,3}
        # amend_solution() + problem-level correction
        x_new = self.correct_solution(x_new)

        # Evaluate and greedily accept
        agent = self.generate_empty_agent(x_new)
        agent.target = self.get_target(x_new)
        if self._not_worse(agent.target, best.target):
            self.pop[0] = agent

    @typing.override
    def track_optimize_process(self) -> None:
        # A population of one has zero diversity, so the base class divides by zero
        with np.errstate(divide="ignore", invalid="ignore"):
            super().track_optimize_process()
