from __future__ import annotations

from typing import Literal, Optional, Mapping
from pydantic import Field

from .bmi_formulation import BMIPython

class TopoflowGlacier(BMIPython):
    """A BMIPython implementation for the Topoflow Glacier ngen module
    """
    # model_params: Optional[TopoflowGlacierParams]
    python_type: str = "topoflow_glacier.bmi.bmi_topoflow_glacier.BmiTopoflowGlacier"
    main_output_variable: Literal[
        "land_surface_water__runoff_volume_flux"
    ] = "land_surface_water__runoff_volume_flux"
    model_name: Literal["Topoflow_Glacier"] = Field("Topoflow_Glacier", alias="model_type_name")

    # _variable_names_map =  {
    # }
