from __future__ import annotations

from pydantic import FilePath, root_validator, BaseModel, Field
from typing import Optional, Sequence, Mapping, Union, NamedTuple
try: #to get literal in python 3.7, it was added to typing in 3.8
    from typing import Literal
except ImportError:
    from typing_extensions import Literal
from pathlib import Path
import logging
import warnings
#supress geopandas debug logs
logging.disable(logging.DEBUG)
import json
import enum
json.encoder.FLOAT_REPR = str #lambda x: format(x, '%.09f')
import geopandas as gpd
import pandas as pd
import shutil
from enum import Enum
import re
import os
from ngen.config.realization import NgenRealization, Realization, CatchmentRealization
from ngen.config.multi import MultiBMI
from .model import ModelExec, PosInt, Configurable
from .parameter import Scope, apply_transforms, Parameter, Parameters
from .calibration_cathment import CalibrationCatchment, AdjustableCatchment
from .calibration_set import CalibrationSet, UniformCalibrationSet
#HyFeatures components
from hypy.hydrolocation import NWISLocation
from hypy.nexus import Nexus
from hypy.catchment import Catchment


class NgenStrategy(str, Enum):
    """
    """
    #multiplier = "multiplier"
    uniform = "uniform"
    explicit = "explicit"
    independent = "independent"


class NgenBase(ModelExec):
    """
        Data class specific for Ngen

        Inherits the ModelParams attributes and Configurable interface
    """
    type: Literal['ngen']
    #required fields
    # TODO with the ability to generate realizations programaticaly, this may not be
    # strictly required any longer...for now it "works" so we are using info from
    # an existing realization to build various calibration realization configs
    # but we should probably take a closer look at this in the near future
    realization: FilePath
    hydrofabric: FilePath
    eval_feature: Optional[str]
    catchments: Optional[FilePath]
    nexus: Optional[FilePath]
    crosswalk: Optional[FilePath]
    ngen_realization: Optional[NgenRealization]
    routing_output: Path = Path("flowveldepth_Ngen.csv")
    #optional fields
    partitions: Optional[FilePath]
    parallel: Optional[PosInt]
    params: Optional[ Mapping[str, Parameters] ]
    #dependent fields
    binary: str = 'ngen'
    args: Optional[str]

    class Config:
        """Override configuration for pydantic BaseModel
        """
        underscore_attrs_are_private = True
        use_enum_values = True
        smart_union = True

    def __init__(self, **kwargs):
        #Let pydantic work its magic
        super().__init__(**kwargs)
        #now we work ours
        #Make a copy of the config file, just in case
        shutil.copy(self.realization, str(self.realization)+'_original')

        #Read the calibration specific info
        with open(self.realization) as fp:
            data = json.load(fp)
        self.ngen_realization = NgenRealization(**data)

    @root_validator
    def set_defaults(cls, values: dict):
        """Compose default values

            This validator will set/adjust the following data values for the class
            args: if not explicitly configured, ngen args default to
                  catchments "all" nexus "all" realization
            binary: if parallel is defined and valid then the binary command is adjusted to
                    mpirun -n parallel binary
                    also, if parallel is defined the args are adjusted to include the partition field
                    catchments "" nexus "" realization partitions
        Args:
            values (dict): mapping of key/value pairs to validate

        Returns:
            Dict: validated key/value pairs with default values set for known keys
        """
        parallel = values.get('parallel')
        partitions = values.get('partitions')
        binary = values.get('binary')
        args = values.get('args')
        catchments = values.get('catchments')
        nexus = values.get('nexus')
        realization = values.get('realization')
        hydrofabric = values.get('hydrofabric')

        custom_args = False
        if args is None:
            if hydrofabric is not None:
                args = f'{hydrofabric.resolve()} "all" {hydrofabric.resolve()} "all" {realization.name}'
            else:
                args = f'{catchments.resolve()} "all" {nexus.resolve()} "all" {realization.name}'
            values['args'] = args
        else:
            custom_args = True

        if parallel is not None and partitions is not None:
            binary = f'mpirun -n {parallel} {binary}'
            if not custom_args:
                # only append this if args weren't already custom defined by user
                args += f' {partitions}'
            values['binary'] = binary
            values['args'] = args

        # accept `eval_feature` from environment if not already provided
        eval_feature = values.get('eval_feature') or os.environ.get('eval_feature')
        if eval_feature is not None:
            values["eval_feature"] = eval_feature

        return values

    @root_validator(pre=True) #pre-check, don't validate anything else if this fails
    def check_for_partitions(cls, values: dict):
        """Validate that if parallel is used and valid that partitions is passed (and valid)

        Args:
            values (dict): values to validate

        Raises:
            ValueError: If no partition field is defined and parallel support (greater than 1) is requested.

        Returns:
            dict: Values valid for this rule
        """
        parallel = values.get('parallel')
        partitions = values.get('partitions')
        if parallel is not None and parallel > 1 and partitions is None:
            raise ValueError("Must provide partitions if using parallel")
        return values

    @root_validator
    def _validate_model(cls, values: dict) -> dict:
        NgenBase._verify_hydrofabric(values)
        realization: Optional[NgenRealization] = values.get("ngen_realization")
        NgenBase._verify_ngen_realization(realization)
        return values

    @staticmethod
    def _verify_hydrofabric(values: dict) -> None:
        """
        Verify hydrofabric information is provided either as (deprecated) GeoJSON
        or (preferred) GeoPackage files.

        Args:
            values: root validator dictionary

        Raises:
            ValueError: If a geopackage hydrofabric or set of geojsons are not found

        Returns:
            None
        """
        hf: FilePath = values.get('hydrofabric')
        cats: FilePath = values.get("catchments")
        nex: FilePath = values.get("nexus")
        x: FilePath = values.get("crosswalk")

        if hf is None and cats is None and nex is None and x is None:
            msg = "Must provide a geopackage input with the hydrofabric key"\
                  "or proide catchment, nexus, and crosswalk geojson files."
            raise ValueError(msg)

        if cats is not None or nex is not None or x is not None:
            warnings.warn("GeoJSON support will be deprecated in a future release, use geopackage hydrofabric.", DeprecationWarning)

    @staticmethod
    def _verify_ngen_realization(realization: Optional[NgenRealization]) -> None:
        """
        Verify `ngen_realization` uses supported features.

        Args:
            realization: maybe an `NgenRealization` instance

        Raises:
            UnsupportedFeatureError: If `realization.output_root` is not None.
                                     Feature not supported.

        Returns:
            None
        """
        if realization is None:
            return None

        if realization.output_root is not None:
            from .errors import UnsupportedFeatureError
            raise UnsupportedFeatureError(
                "ngen realization `output_root` field is not supported by ngen.cal. will be removed in future; see https://github.com/NOAA-OWP/ngen-cal/issues/150"
            )


class NgenExplicit(NgenBase):
    strategy: Literal[NgenStrategy.explicit] = NgenStrategy.explicit


class NgenIndependent(NgenBase):
    strategy: Literal[NgenStrategy.independent] = NgenStrategy.independent
    params: Mapping[str, Parameters] #required in this case...


class NgenUniform(NgenBase):
    """
        Uses a global ngen configuration and permutes just this global parameter space
        which is applied to each catchment in the hydrofabric being simulated.
    """
    strategy: Literal[NgenStrategy.uniform] = NgenStrategy.uniform
    params: Mapping[str, Parameters] #required in this case...


class Ngen(BaseModel, Configurable, smart_union=True):
    __root__: Union[NgenExplicit, NgenIndependent, NgenUniform] = Field(discriminator="strategy")

    #proxy methods for Configurable
    def get_args(self) -> str:
        return self.__root__.get_args()
    def get_binary(self) -> str:
        return self.__root__.get_binary()

    def unwrap(self) -> NgenBase:
        """convenience method that returns the underlying __root__ instance"""
        return self.__root__

    def resolve_paths(self, relative_to: Path | None=None):
        """resolve any possible relative paths in the realization
        """
        if self.__root__.ngen_realization != None:
            self.__root__.ngen_realization.resolve_paths(relative_to)
