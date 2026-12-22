from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

from .bmi_formulation import BMIFortran


class Snow17Params(BaseModel, extra="allow"):
    scf: Optional[float] = None
    """Multiplying factor applied to precipitation that falls as snow (mainly gage catch deficiency) [-]"""
    mfmax: Optional[float] = None
    """maximum melt factor during non-rain periods (June 21) [mm/degC/6hr]"""
    mfmin: Optional[float] = None
    """minimum melt factor during non-rain periods (December 21) [mm/degC/6hr]"""
    uadj: Optional[float] = None
    """average wind function during rain-on-snow periods [mm/mb/6hr]"""
    si: Optional[float] = None
    """water equivalent above which there is always 100% areal snow cover [mm]"""

    # areal depletion curve ordinates, lowest to highest [-]
    adc1: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.0 [fraction]"""
    adc2: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.1 [fraction]"""
    adc3: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.2 [fraction]"""
    adc4: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.3 [fraction]"""
    adc5: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.4 [fraction]"""
    adc6: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.5 [fraction]"""
    adc7: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.6 [fraction]"""
    adc8: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.7 [fraction]"""
    adc9: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.8 [fraction]"""
    adc10: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 0.9 [fraction]"""
    adc11: Optional[float] = None
    """areal snow cover at water equivalent / areal index = 1.0 [fraction]"""


class Snow17(BMIFortran):
    """A BMIFortran implementation for a snow-17 module"""

    model_params: Optional[Snow17Params]
    main_output_variable: str = "raim"
    # NOTE aliases don't propagate to subclasses, so we have to repeat the alias
    model_name: Literal["Snow17"] = Field("Snow17", const=True, alias="model_type_name")
