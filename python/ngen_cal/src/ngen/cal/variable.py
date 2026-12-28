from __future__ import annotations

import dataclasses
import typing

import typing_extensions as ty

from ngen.cal import parameter as mod_parameter


@dataclasses.dataclass(frozen=True, slots=True)
class VarID:
    """`VarID` uniquely identifies a decision and model variable"""

    model: str
    name: str
    zone: mod_parameter.Zone

    _id_str_delim: typing.ClassVar[str] = "::"

    def as_id_str(self) -> str:
        return f"{self.zone.as_str()}{self._id_str_delim}{self.model}{self._id_str_delim}{self.name}"

    @classmethod
    def from_id_str(cls, value: str) -> ty.Self:
        try:
            zone, model, name = value.split(cls._id_str_delim, 2)
        except ValueError:
            raise ValueError(
                f"invalid id, {value!r}. expected 2 {cls._id_str_delim!r} delimiters"
            ) from None
        return cls(name=name, model=model, zone=mod_parameter.parse_zone(zone))

    @classmethod
    def from_id_vars(cls, model: str, name: str, zone: str) -> ty.Self:
        return cls(name=name, model=model, zone=mod_parameter.parse_zone(zone))

    def with_value(self, value: float) -> VarValue:
        return VarValue(id=self, value=value)


@dataclasses.dataclass(frozen=True)
class Var:
    """`Variable` binds a `Parameter` to a model."""

    model: str
    parameter: mod_parameter.Parameter

    @property
    def id(self) -> VarID:
        return VarID(model=self.model, name=self.name, zone=self.parameter.zone)

    @property
    def name(self) -> str:
        return self.parameter.name

    @property
    def min(self) -> float:
        return self.parameter.min

    @property
    def max(self) -> float:
        return self.parameter.max

    @property
    def init(self) -> float:
        return self.parameter.init

    @property
    def scope(self) -> mod_parameter.Scope:
        return self.parameter.scope

    @property
    def zone(self) -> mod_parameter.Zone:
        return self.parameter.zone

    def with_value(self, value: float) -> BoundVar:
        return BoundVar(var=self, value=value)


@dataclasses.dataclass(frozen=True, slots=True)
class VarValue:
    """`VarValue` binds a variable _identity_ to a value"""

    id: VarID
    value: float

    @property
    def model(self) -> str:
        return self.id.model

    @property
    def name(self) -> str:
        return self.id.name

    @property
    def zone(self) -> mod_parameter.Zone:
        return self.id.zone


@dataclasses.dataclass(frozen=True)
class BoundVar:
    """`BoundVar` binds a decision or model variable to a value"""

    var: Var
    value: float

    def as_var_value(self) -> VarValue:
        return VarValue(id=self.id, value=self.value)

    @property
    def id(self) -> VarID:
        return self.var.id

    @property
    def parameter(self) -> mod_parameter.Parameter:
        return self.var.parameter

    @property
    @ty.deprecated("use 'parameter' instead")
    def param(self) -> mod_parameter.Parameter:
        return self.var.parameter

    @property
    def name(self) -> str:
        return self.var.name

    @property
    def min(self) -> float:
        return self.var.min

    @property
    def max(self) -> float:
        return self.var.max

    @property
    def init(self) -> float:
        return self.var.init

    @property
    def scope(self) -> mod_parameter.Scope:
        return self.var.scope

    @property
    def zone(self) -> mod_parameter.Zone:
        return self.var.zone


DecisionVar = Var
ModelVar = Var

DecisionVars = typing.Mapping[VarID, DecisionVar]
ModelVars = typing.Mapping[VarID, ModelVar]

DecisionVarValue = VarValue
ModelVarValue = VarValue

DecisionVarValues = dict[VarID, DecisionVarValue]
ModelVarValues = dict[VarID, ModelVarValue]

BoundVars = dict[VarID, BoundVar]
UnboundVars = dict[VarID, Var]
