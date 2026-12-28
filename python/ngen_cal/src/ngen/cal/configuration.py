from __future__ import annotations #for pydnaitc

import os

#Typing, datamodel
from pydantic import env_settings
from pydantic import Field, DirectoryPath, validator, BaseSettings, BaseModel
from pathlib import Path
from typing_extensions import Literal
from typing import Any, Dict, Optional, List, Union
from types import ModuleType, FunctionType

#local components for composing configuration
from .strategy import Estimation, Sensitivity
from .model import PosInt
from .ngen import Ngen
from .utils import PyObjectOrModule, type_as_import_string

class General(BaseSettings):
    """
        General ngen-cal configuration requirements
    """
    #required fields
    strategy: Union[Estimation, Sensitivity] = Field(discriminator='type')
    iterations: int
    max_workers: int = 1
    #Fields with reasonable defaults
    restart: bool = False
    start_iteration: PosInt = 0
    workdir: DirectoryPath = Path("./")
    name: str = "ngen-calibration"
    #Optional fields
    log: bool = False
    log_level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"] = "INFO"
    parameter_log_file: Optional[Path]
    objective_log_file: Optional[Path]
    random_seed: Optional[int]
    plugins: List[PyObjectOrModule] = Field(default_factory=list)
    plugin_settings: Dict[str, Dict[str, Any]] = Field(default_factory=dict)

    class Config(BaseSettings.Config):
        env_prefix: str = "ngen_cal_"
        # properly serialize plugins
        json_encoders = {
            type: type_as_import_string,
            ModuleType: lambda mod: mod.__name__,
            FunctionType: type_as_import_string,
        }

        @classmethod
        def customise_sources(
            cls,
            init_settings: env_settings.SettingsSourceCallable,
            env_settings: env_settings.SettingsSourceCallable,
            file_secret_settings: env_settings.SettingsSourceCallable,
        ) -> tuple[env_settings.SettingsSourceCallable, ...]:
            """prefer env settings first"""
            return env_settings, init_settings, file_secret_settings

    @validator("restart", always=True)
    def _handle_restart_from_env_var(cls, value: bool) -> bool:
        # backwards compatibility
        env = os.environ.get("restart", "false").lower() in ("1", "true", "on")
        if env:
            print("restart environment variable set")
        return value or env

class NoModel(BaseModel):
    """
        A simple empty model data class for testing
    """
    type: Literal['none']

class Model(BaseModel):
    """
        Composition data class for defining a model configuration
    """
    model: Union[Ngen, NoModel] = Field(discriminator='type')
