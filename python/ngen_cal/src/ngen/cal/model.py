from __future__ import annotations

from pydantic import BaseModel, DirectoryPath, conint, PyObject, validator, Field, root_validator
from typing import Any, cast, Callable, Dict, List, Optional, Tuple, Union
from types import ModuleType, FunctionType
try: #to get literal in python 3.7, it was added to typing in 3.8
    from typing import Literal
except ImportError:
    from typing_extensions import Literal
from datetime import datetime
from pathlib import Path
from abc import ABC, abstractmethod
from .strategy import Objective
from ngen.cal._plugin_system import setup_scoped_plugin_manager
from .utils import PyObjectOrModule, type_as_import_string
from pluggy import PluginManager
from ngen.cal._hookspec import ModelHooks
# additional constrained types
PosInt = conint(gt=-1)

class Configurable(ABC):
    """
        Abastract interface for wrapping configurable external models
        for use in the ngen-cal package
    """

    @abstractmethod
    def get_binary() -> str:
        """Get the binary string to execute

        Returns:
            str: The binary name or path used to execute the Configurable model
        """

    @abstractmethod
    def get_args() -> str:
        """Get the args to pass to the binary

        Returns:
            str: Preconfigured arg string to pass to the binary upon execution
        """

    @abstractmethod
    def update_config(*args, **kwargs):
        pass

class EvaluationOptions(BaseModel):
    evaluation_start: Optional[datetime]
    evaluation_stop: Optional[datetime]
    objective: Union[Objective, PyObject] = Objective.custom
    target: Union[Literal['min'], Literal['max']] = 'min'

    @root_validator()
    def _validate_start_stop_both_or_neither_exist(cls, values):
        """
            Evaluation range is optional, so both have to None, or both have to be set
        """
        start = values["evaluation_start"]
        stop = values["evaluation_stop"]
        if start is None and stop is None:
            return values
        elif start is not None and stop is not None:
            return values
        raise ValueError("Both 'evaluation_start' and 'evaluation_stop' must be set or neither be set.")

    @validator("objective")
    def validate_objective(cls, value):
        if value is None:
            #raise ValueError("Objective function must not be None")
            print("Objective cannot be none -- setting default objective")
            value = Objective.custom
        return value

    def restart(self) -> int:
        """
            Attempt to restart a calibration from a previous state.
            If no previous state is available, start from 0

            Returns
            -------
            int iteration to start calibration at
        """
        try:
            last_iteration, best_params, best_score = self.read_param_log_file()
            self._best_params_iteration = str(best_params)
            self._best_score = best_score
            start_iteration = last_iteration + 1

            #TODO verify that loaded calibration info aligns with iteration?  Anther reason to consider making this meta
            #per catchment???

        except FileNotFoundError:
            start_iteration = 0

        return start_iteration


class ValidationOptions(BaseModel):
    """A data class holding validation options"""
    #Optional, but co-dependent, see @_validate_start_stop_both_or_neither_exist for validation logic
    evaluation_start: datetime
    evaluation_stop: datetime
    sim_start: Optional[datetime] = None
    sim_stop: Optional[datetime] = None
    objective: Optional[Union[Objective, PyObject]] = Objective.custom
    target: Union[Literal['min'], Literal['max'], float] = 'min'

    def sim_interval(self) -> tuple[datetime, datetime]:
        """Returns a tuple of simulation start and stop datetimes"""
        start = self.sim_start if self.sim_start is not None else self.evaluation_start
        stop = self.sim_stop if self.sim_stop is not None else self.evaluation_stop
        return start, stop

    def evaluation_interval(self) -> tuple[datetime, datetime]:
        """Returns a tuple of evaluation start and stop datetimes"""
        return self.evaluation_start, self.evaluation_stop

    @root_validator(skip_on_failure=True)
    @classmethod
    def _validate_periods(cls, values: dict[str, datetime | None]) -> dict[str, datetime | None]:
        evaluation_start: datetime = values["evaluation_start"] # type: ignore
        evaluation_stop: datetime = values["evaluation_stop"] # type: ignore
        sim_start: datetime | None = values.get("sim_start")
        sim_stop: datetime | None = values.get("sim_stop")

        errs: list[str] = []
        if sim_start is not None and sim_start > evaluation_start:
            errs.append("`sim_start` must be <= `evaluation_start`")

        if sim_stop is not None and sim_stop < evaluation_stop:
            errs.append("`evaluation_stop` must be <= `sim_stop`")

        if evaluation_stop < evaluation_start:
            errs.append("`evaluation_start` must be <= `evaluation_stop`")

        if errs:
            raise ValueError("\n".join(errs))

        return values


class ModelExec(BaseModel, Configurable):
    """
        The data class for a given model, which must also be Configurable
    """
    binary: str
    args: Optional[str]
    workdir: DirectoryPath = Path("./") #FIXME test the various workdirs
    eval_params: Optional[EvaluationOptions] = Field(default_factory=EvaluationOptions)
    # TODO: likely want to move this into `NgenBase` instead of here
    val_params: Optional[ValidationOptions] = None
    plugins: List[PyObjectOrModule] = Field(default_factory=list)
    plugin_settings: Dict[str, Dict[str, Any]] = Field(default_factory=dict)

    _plugin_manager: PluginManager
    class Config(BaseModel.Config):
        # properly serialize plugins
        json_encoders = {
            type: type_as_import_string,
            ModuleType: lambda mod: mod.__name__,
            FunctionType: type_as_import_string,
        }
        underscore_attrs_are_private = True

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)
        model_plugins = cast(List[Union[Callable, ModuleType]], self.plugins)
        self._plugin_manager = setup_scoped_plugin_manager(ModelHooks, model_plugins)

    #FIXME formalize type: str = "ModelName"
    def get_binary(self)->str:
        """Get the binary string to execute

        Returns:
            str: The binary name or path used to execute the Configurable model
        """
        return self.binary

    def get_args(self)->str:
        """Get the args to pass to the binary

        Returns:
            str: Preconfigured arg string to pass to the binary upon execution
        """
        return self.args
