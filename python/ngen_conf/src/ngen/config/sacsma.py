from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

from .bmi_formulation import BMIFortran


class SacSMAParams(BaseModel, extra="allow"):
    uztwm: Optional[float] = None
    """upper zone tension water maximum storage [mm]"""
    uzfwm: Optional[float] = None
    """upper zone free water maximum storage [mm]"""
    lztwm: Optional[float] = None
    """lower zone tension water maximum storage [mm]"""
    lzfsm: Optional[float] = None
    """lower zone supplemental free water maximum storage [mm]"""
    lzfpm: Optional[float] = None
    """lower zone primary free water maximum storage [mm]"""
    adimp: Optional[float] = None
    """additional impervious area fraction [-]"""
    uzk: Optional[float] = None
    """upper zone free water lateral depletion rate (interflow) [1/day]"""
    lzpk: Optional[float] = None
    """lower zone primary free water depletion rate [1/day]"""
    lzsk: Optional[float] = None
    """lower zone supplemental free water depletion rate [1/day]"""
    zperc: Optional[float] = None
    """maximum percolation rate coefficient [-]"""
    rexp: Optional[float] = None
    """exponent of the percolation equation [-]"""
    pctim: Optional[float] = None
    """minimum impervious area (directly connected to the channel system) [-]"""
    pfree: Optional[float] = None
    """fraction of percolation going directly to lower zone free water [-]"""
    riva: Optional[float] = None
    """riparian vegetation area fraction [-]"""
    side: Optional[float] = None
    """ratio of deep recharge to channel base flow [-]"""
    rserv: Optional[float] = None
    """fraction of lower zone free water not transferable to tension water [-]"""
    hru_area: Optional[float] = None
    """area of the HRU"""


class SacSMA(BMIFortran):
    """A BMIFortran implementation for a sac-SMA module"""

    model_params: Optional[SacSMAParams]
    main_output_variable: str = "tci"
    # NOTE aliases don't propagate to subclasses, so we have to repeat the alias
    model_name: Literal["SacSMA"] = Field("SacSMA", const=True, alias="model_type_name")
