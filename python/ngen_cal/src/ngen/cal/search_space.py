from __future__ import annotations

import collections
import dataclasses
import itertools
import typing

import typing_extensions as ty

from ngen.cal import parameter as mod_parameter
from ngen.cal import variable as mod_var

if typing.TYPE_CHECKING:
    DecisionVarMapping = typing.Mapping[mod_var.VarID, mod_var.DecisionVar]
    ModelVarMapping = typing.Mapping[mod_var.VarID, mod_var.ModelVar]


@dataclasses.dataclass
class SearchSpace:
    """
    A SearchSpace is the bridge between the decision variable space and the
    model variable space. It maps values from decision variable space into the
    model variable space, applying configured transformations along the way.

    Decision variables are adjusted by the calibration algorithm. Derived model
    variables are not adjusted directly; their values are computed from the
    decision variables and set on the model. A variable can be both a decision
    and model variable. See `ngen.cal.parameter.Parameter` `scope` for more
    information. Use `from_parameters` to create a `SearchSpace`.
    """

    _decision_variables: dict[mod_var.VarID, mod_var.DecisionVar] = dataclasses.field(
        init=False, default_factory=dict
    )
    _derived_model_variables: dict[mod_var.VarID, mod_var.ModelVar] = dataclasses.field(
        init=False, default_factory=dict
    )

    @property
    def decision_variables(self) -> DecisionVarMapping:
        return self._decision_variables

    @property
    def derived_model_variables(
        self,
    ) -> ModelVarMapping:
        return self._derived_model_variables

    def verify_decision_variable_solution(
        self,
        solution: typing.Sequence[mod_var.DecisionVarValue],
    ) -> typing.Sequence[mod_var.DecisionVarValue]:
        """
        `verify_decision_variable_solution` checks `solution` has a value for
        each decision variable.

        It raises `ValueError` if a variable: is duplicated, is unknown, or is
        missing.
        """
        out: list[mod_var.DecisionVarValue] = []
        seen: set[mod_var.VarID] = set()
        for var in solution:
            self._require_decision_variable(var.id)
            if var.id in seen:
                raise ValueError(f"duplicate decision variable {var.id!r}")
            seen.add(var.id)
            out.append(var)

        if len(seen) < len(self.decision_variables):
            missing = [k for k in self.decision_variables if k not in seen]
            names = ", ".join(str(k) for k in missing)
            raise ValueError(f"missing decision variables: {names}")
        return out

    def to_model_variables(
        self,
        solution: typing.Sequence[mod_var.DecisionVarValue],
    ) -> typing.Sequence[mod_var.ModelVarValue]:
        """
        `to_model_variables` translates decision variable values into model
        variable values.

        It applies each parameter's transform and computes the derived model
        variables. Variables with scope `Scope.DV` are omitted from the result.

        It raises `ValueError` if a variable: is duplicated, is unknown, or is
        missing.
        """
        solution = self.verify_decision_variable_solution(solution)
        return self.to_model_variables_unchecked(solution)

    def to_model_variables_unchecked(
        self,
        solution: typing.Iterable[mod_var.DecisionVarValue],
    ) -> typing.Sequence[mod_var.ModelVarValue]:
        """
        `to_model_variables_unchecked` is like `to_model_variables` but does
        not validate `solution`. Use it when `solution` has already been
        checked with `verify_decision_variable_solution`.
        """
        return apply_transforms(
            solution,
            itertools.chain(
                self.decision_variables.values(),
                self.derived_model_variables.values(),
            ),
        )

    def _require_decision_variable(self, var_id: mod_var.VarID) -> None:
        if var_id not in self.decision_variables:
            known = ", ".join(repr(k) for k in self.decision_variables)
            raise ValueError(
                f"solution contains unknown decision variable {var_id!r}. "
                f"known decision variables: {known}"
            )

    @classmethod
    def from_parameters(
        cls,
        parameters: typing.Mapping[str, mod_parameter.Parameters],
    ) -> ty.Self:

        def create_mapping(
            input: dict[str, mod_parameter.Parameters],
        ) -> DecisionVarMapping:
            out = {}
            for model, variables in input.items():
                for variable in variables:
                    var = mod_var.Var(model=model, parameter=variable)
                    out[var.id] = var
            return out

        decision_variables, derived_variables = (
            partition_into_decision_and_model_variables(parameters)
        )

        this = cls()
        this._decision_variables.update(create_mapping(decision_variables))
        this._derived_model_variables.update(create_mapping(derived_variables))
        return this


def partition_into_decision_and_model_variables(
    parameters: typing.Mapping[str, mod_parameter.Parameters],
) -> tuple[dict[str, mod_parameter.Parameters], dict[str, mod_parameter.Parameters]]:
    """
    partition decision and model variables into separate dictionaries.
    decision variables have a scope of `Scope.DV` or `Scope.Both`.
    model variables have a scope of `Scope.MV`.
    """
    import collections

    model_variables = collections.defaultdict(list)
    decision_variables = collections.defaultdict(list)
    for model, params in parameters.items():
        for param in params:
            if param.scope == mod_parameter.Scope.MV:
                model_variables[model].append(param)
            else:
                decision_variables[model].append(param)

    return dict(decision_variables), dict(model_variables)


def apply_transforms(
    inputs: typing.Iterable[mod_var.DecisionVarValue],
    targets: typing.Iterable[mod_var.DecisionVar | mod_var.ModelVar],
) -> list[mod_var.ModelVarValue]:
    inputs_by_zone: dict[mod_parameter.Zone, mod_var.DecisionVarValues] = (
        collections.defaultdict(dict)
    )
    for var in inputs:
        inputs_by_zone[var.zone][var.id] = var

    vars_by_zone: dict[
        mod_parameter.Zone, list[mod_var.DecisionVar | mod_var.ModelVar]
    ] = collections.defaultdict(list)
    for var in targets:
        vars_by_zone[var.zone].append(var)

    out = []
    for zone, zone_solution in inputs_by_zone.items():
        zone_vars = vars_by_zone[zone]
        applied = _apply_transforms_for_zone(zone_solution, zone_vars)
        out.extend(applied.values())
    return out


def _apply_transforms_for_zone(
    values: mod_var.DecisionVarValues,
    targets: typing.Sequence[mod_var.DecisionVar | mod_var.ModelVar],
) -> mod_var.ModelVarValues:
    out: mod_var.ModelVarValues = {}

    set_params, unset_params = _partition_set_unset(values, targets)
    set_params_maybe_duplicates = _set_params_workaround(set_params)

    for var_id, param in set_params.items():
        # skip calibration only parameters
        if param.scope == mod_parameter.Scope.DV:
            continue
        # QUESTION: should parameter transformations be aware of their zone?
        # FIXME: requires more surgery. at the moment, within a "zone",
        # parameters are identified by their _name_. this can lead to clashing.
        # they should be identified by their model and name. for now, allow
        # clashing but warn if its detected.
        # SAFETY: dict[str, SetValue] okay b.c. full has same fields as parameters.SetParameter
        value = param.parameter.apply_transform(set_params_maybe_duplicates)  # ty: ignore[invalid-argument-type]
        out[var_id] = mod_var.VarValue(id=var_id, value=value)

    for var_id, param in unset_params.items():
        assert param.scope != mod_parameter.Scope.DV, (
            f"invariant: cal scoped parameter. {var_id}"
        )
        # SAFETY: dict[str, SetValue] okay b.c. full has same fields as parameters.SetParameter
        value = param.parameter.apply_transform(set_params_maybe_duplicates)  # ty: ignore[invalid-argument-type]
        out[var_id] = mod_var.VarValue(id=var_id, value=value)
    return out


def _partition_set_unset(
    inputs: mod_var.DecisionVarValues,
    targets: typing.Sequence[mod_var.DecisionVar | mod_var.ModelVar],
) -> tuple[mod_var.BoundVars, mod_var.UnboundVars]:
    inputs = inputs.copy()
    set_params: mod_var.BoundVars = {}
    unset_params: mod_var.UnboundVars = {}
    for param in targets:
        value = inputs.pop(param.id, None)
        if param.scope == mod_parameter.Scope.MV:
            assert value is None, (
                f"invariant: model variable (mv) scoped parameter in decision variable (dv) scoped context. {param.name}"
            )
            unset_params[param.id] = param
            continue

        assert value is not None, (
            f"invariant: tracked parameter not present. expected: {param.name}"
        )
        set_params[param.id] = mod_var.BoundVar(var=param, value=value.value)

    if inputs:
        remaining = ", ".join(str(var) for var in inputs)
        raise RuntimeError(
            f"invariant: inputs must be a subset of targets. got: {remaining}"
        )
    return set_params, unset_params


def _set_params_workaround(
    set_params: mod_var.BoundVars,
) -> dict[str, mod_var.BoundVar]:
    # TODO: migrate key to VarID
    out: dict[str, mod_var.BoundVar] = {}
    for key, value in set_params.items():
        if key.name in out:
            import warnings

            warnings.warn(
                f"duplicate model variable names detected. {key.name}. this may cause undesirable results.",
                UserWarning,
                stacklevel=2,
            )
        out[key.name] = value
    return out
