from __future__ import annotations

import mealpy
import typing_extensions as ty

from ngen.cal import strategy


def configure_optimizer(
    algorithm: strategy.Algorithm,
    iterations: int,
    **settings,
) -> mealpy.Optimizer:
    match algorithm:
        case strategy.Algorithm.dds:
            from ngen.cal import dds

            # TODO: extract parameter information from type signature for errors / warnings / validation
            # TODO: move all
            return dds.OriginalDDS(epoch=iterations, **settings)
        case strategy.Algorithm.pso:
            from mealpy import PSO

            return PSO.CL_PSO(epoch=iterations, **settings)
        case strategy.Algorithm.gwo:
            from mealpy import GWO

            return GWO.OriginalGWO(epoch=iterations, **settings)

    raise RuntimeError("unreachable")


def optimizer_mode(
    optimizer: mealpy.Optimizer, max_workers: int
) -> ty.Literal["thread", "single"]:
    if optimizer.is_parallelizable and max_workers > 1:
        return "thread"
    return "single"
