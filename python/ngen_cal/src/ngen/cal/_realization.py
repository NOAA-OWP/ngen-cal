from __future__ import annotations

import collections
import pathlib
import typing
import warnings

from ngen.config import formulation as mod_formulation
from ngen.config import realization
from ngen.config import realization as mod_realization

from ngen.cal import parameter as mod_parameter
from ngen.cal import variable as mod_var


def read_realization(realization: pathlib.Path) -> mod_realization.NgenRealization:
    return mod_realization.NgenRealization.parse_file(realization)


def realization_defined_parameters(
    realization: realization.NgenRealization,
) -> dict[str, list[mod_parameter.Parameter]]:
    from ngen.config.multi import MultiBMI

    if typing.TYPE_CHECKING:
        from ngen.config.formulation import Formulation

    def extract_formulation_parameters(
        f: Formulation,
        zone: mod_parameter.Zone,
    ) -> typing.Iterable[mod_var.Var]:
        from pydantic import BaseModel

        model_name = f.params.model_name
        model_params = f.params.model_params or {}
        if isinstance(model_params, BaseModel):
            model_params = model_params.dict(by_alias=True, exclude_unset=True)
        for name, value in model_params.items():
            value = float(value)
            parameter = mod_parameter.Parameter(
                param=name,
                min=value,
                max=value,
                init=value,
                zone=zone,
                scope=mod_parameter.Scope.MV,
            )
            yield mod_var.Var(model=model_name, parameter=parameter)

    def extract_parameters(
        formulations: typing.Sequence[Formulation],
        zone: mod_parameter.Zone,
    ) -> typing.Iterable[mod_var.Var]:
        for formulation in formulations:
            module = formulation.params
            if isinstance(module, MultiBMI):
                yield from extract_parameters(module.modules, zone)
            else:
                yield from extract_formulation_parameters(formulation, zone)

    # NOTE: expect this to change in the future
    parameters: dict[str, list[mod_parameter.Parameter]] = collections.defaultdict(list)
    formulations = realization.global_config.formulations
    for parameter in extract_parameters(formulations, mod_parameter.Uniform()):
        parameters[parameter.model].append(parameter.parameter)

    catchments = realization.catchments or {}
    for zone, form in catchments.items():
        # TODO: impl zone
        raise TypeError("explicit zone not supported")
        # yield from extract_parameters(form.formulations, zone)

    return dict(parameters)


def merge_parameters(
    primary: typing.Mapping[str, mod_parameter.Parameters],
    fallback: typing.Mapping[str, mod_parameter.Parameters],
) -> dict[str, list[mod_parameter.Parameter]]:
    merged: dict[str, list[mod_parameter.Parameter]] = {}
    for model_name in dict.fromkeys((*primary, *fallback)):
        primary_parameters = primary.get(model_name, [])
        fallback_parameters = fallback.get(model_name, [])

        # TODO: impl zone
        taken = {p.name for p in primary_parameters}
        shadowed = [p.name for p in fallback_parameters if p.name in taken]
        if shadowed:
            warnings.warn(
                f"{model_name}: parameters {shadowed} are defined twice. "
                "using the calibration config definitions",
                UserWarning,
                stacklevel=2,
            )

        merged[model_name] = [
            *primary_parameters,
            *(p for p in fallback_parameters if p.name not in taken),
        ]
    return merged


def update_realization(
    realization: realization.NgenRealization,
    parameters: typing.Iterable[mod_var.VarValue],
) -> None:
    if typing.TYPE_CHECKING:
        from ngen.config.formulation import Formulation

    def global_formulation() -> Formulation:
        return realization.global_config.formulations[0]

    def catchment_formulation(id: str) -> Formulation:
        assert realization.catchments is not None, (
            "catchment specific realization not present. verify your realization is correctly configured."
        )
        return realization.catchments[id].formulations[0]

    for parameter in parameters:
        # TODO: zone support
        match parameter.zone:
            case mod_parameter.Uniform():
                mod = global_formulation()
                if not _update_module(mod, parameter):
                    raise RuntimeError(
                        f"realization update failure; failed to set parameter: {parameter.zone.as_str()} {parameter.model!r} {parameter.name!r}"
                    )

            case _:
                raise RuntimeError(
                    f"unsupported zone: {parameter.zone.as_str()!r}; only 'global' zones are currently supported"
                )


def _update_module(
    module: mod_formulation.Formulation,
    parameter: mod_var.VarValue,
) -> bool:
    from ngen.config.multi import MultiBMI
    from pydantic import BaseModel

    def update_model_params(m: mod_formulation.Formulation) -> None:
        if m.params.model_params is None:
            m.params.model_params = {}  # ty: ignore[invalid-assignment]

        if isinstance(m.params.model_params, BaseModel):
            # NOTE: while correct, this may be a breaking change.
            cls = type(m.params.model_params)
            data = m.params.model_params.dict(by_alias=True, exclude_none=True)
            data[parameter.name] = parameter.value
            m.params.model_params = cls.parse_obj(data)  # ty: ignore[invalid-assignment]
        else:
            m.params.model_params[parameter.name] = parameter.value  # ty: ignore[invalid-assignment]

    if isinstance(module.params, MultiBMI):
        for m in module.params.modules:
            if m.params.model_name != parameter.model:
                continue
            update_model_params(m)
            return True
        return False
    else:
        update_model_params(module)
        return True
