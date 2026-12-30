from __future__ import annotations

from typing import Optional

from ngen.init_config import format_serializers
from ngen.init_config import serializer_deserializer as serde
from ngen.init_config.units import CommonUnits, Field


class TopoflowGlacier(serde.YamlSerializerDeserializer):
    """Per-catchment init config for the TopoFlow-Glacier BMI
    (``topoflow_glacier.bmi.bmi_topoflow_glacier.BmiTopoflowGlacier``).

    Based on: topoflow_glacier.bmi.config.TopoflowGlacierConfig

    Field names match the BMI config keys. Required fields have no default.
    Optional fields default to ``None`` and are excluded from output, so the
    BMI's own defaults apply unless a value is set explicitly. The BMI default
    is noted in each optional field's description.
    """

    # -----------------------
    # Required configuration
    # -----------------------
    site_prefix: str = Field(description="file prefix for the study site (e.g. divide id)")
    # NOTE: when ngen provides forcing through BMI (`uses_forcing_file: false`),
    # this is a placeholder (e.g. "BMI").
    forcing_file: str = Field(description="forcing .csv file, or 'BMI' when forced by ngen")
    # NOTE: the BMI interprets values <= 10 as hours (legacy) and converts to seconds.
    dt: int = Field(ge=0, units=CommonUnits.Second, description="model timestep")
    # NOTE: TopoFlow gets model time from this config, not from ngen. Without
    # `start_time` it uses a 1970-01-01 placeholder, which breaks its solar
    # geometry. These MUST match the ngen realization's start / end time.
    start_time: Optional[str] = Field(None, description="start time 'YYYY-MM-DD HH:MM:SS'")
    end_time: Optional[str] = Field(None, description="end time 'YYYY-MM-DD HH:MM:SS'")

    # catchment characteristics
    da: float = Field(units="kilometer**2", description="drainage area")
    # NOTE: the BMI computes the slope angle as arctan(slope), i.e. rise / run,
    # NOT degrees.
    slope: float = Field(units="meter/meter", description="mean terrain slope (rise / run)")
    lat: float = Field(units="degree", description="catchment centroid latitude")
    lon: float = Field(units="degree", description="catchment centroid longitude (negative west)")
    elev: float = Field(units=CommonUnits.Meter, description="mean catchment elevation")

    # glacier / snow initial states
    h0_snow: float = Field(units=CommonUnits.Meter, description="initial snow depth")
    h0_ice: float = Field(units=CommonUnits.Meter, description="initial ice depth")
    h0_swe: float = Field(units=CommonUnits.Meter, description="initial snow water equivalent")
    h0_iwe: float = Field(units=CommonUnits.Meter, description="initial ice water equivalent")

    # -----------------------
    # Optional / calibratable
    # -----------------------
    T_rain_snow: Optional[float] = Field(
        None, units="degC", description="rain / snow threshold air temperature (BMI default 1.0)"
    )
    # NOTE: radians clockwise from north, NOT degrees.
    aspect: Optional[float] = Field(
        None, units="radian", description="catchment aspect, clockwise from north (BMI default 0.0)"
    )
    dust_atten: Optional[float] = Field(
        None, units=CommonUnits.Dimensionless,
        description="aerosol dust reduction of transmittance [0.0, 0.2] (BMI default 0.08)",
    )
    canopy_factor: Optional[float] = Field(
        None, units=CommonUnits.Dimensionless,
        description="canopy factor that masks solar radiation [0.0, 1.0] (BMI default 0.0)",
    )
    cloud_factor: Optional[float] = Field(
        None, units=CommonUnits.Dimensionless,
        description="cloud fraction [0.0, 1.0] (BMI default 0.0)",
    )
    h_active_layer: Optional[float] = Field(
        None, units=CommonUnits.Meter, description="active ice layer thickness (BMI default 0.125)"
    )
    T0: Optional[float] = Field(None, units="degC", description="reference temperature (BMI default -0.2)")
    z0_air: Optional[float] = Field(
        None, units=CommonUnits.Meter,
        description="surface roughness length [0.0001, 0.1] (BMI default 0.01)",
    )
    em_surf: Optional[float] = Field(
        None, units=CommonUnits.Dimensionless,
        description="surface emissivity [0.9, 1.0] (BMI default 0.985)",
    )
    P_factor: Optional[float] = Field(
        None, units=CommonUnits.Dimensionless, description="precipitation multiplier (BMI default 1.0)"
    )
    PRECIP_ONLY: Optional[bool] = Field(None, description="use precip only (BMI default False)")
    SATTERLUND: Optional[bool] = Field(
        None, description="use Satterlund method for e_air / em_air (BMI default False)"
    )

    # -----------------------
    # Physical constants
    # -----------------------
    rho_air: Optional[float] = Field(None, units="kilogram/meter**3", description="air density (BMI default 1.2614)")
    rho_snow: Optional[float] = Field(None, units="kilogram/meter**3", description="snow density (BMI default 50.0)")
    rho_ice: Optional[float] = Field(None, units="kilogram/meter**3", description="ice density (BMI default 917.0)")
    rho_H2O: Optional[float] = Field(None, units="kilogram/meter**3", description="water density (BMI default 1000.0)")
    Cp_air: Optional[float] = Field(None, units="joule/kilogram/kelvin", description="air specific heat (BMI default 1005.7)")
    Cp_ice: Optional[float] = Field(None, units="joule/kilogram/kelvin", description="ice specific heat (BMI default 2060.0)")
    Cp_snow: Optional[float] = Field(None, units="joule/kilogram/kelvin", description="snow specific heat (BMI default 2090.0)")
    g: Optional[float] = Field(None, units="meter/second**2", description="gravity (BMI default 9.81)")
    Lf: Optional[float] = Field(None, units="joule/kilogram", description="latent heat of fusion (BMI default 334000.0)")
    Lv: Optional[float] = Field(None, units="joule/kilogram", description="latent heat of vaporization (BMI default 2500000)")
    eps: Optional[float] = Field(None, units=CommonUnits.Dimensionless, description="ratio of gas constants (BMI default 0.622)")
    kappa: Optional[float] = Field(None, units=CommonUnits.Dimensionless, description="von Karman constant (BMI default 0.408)")
    latent_heat_constant: Optional[float] = Field(
        None, units=CommonUnits.Dimensionless, description="latent heat constant, Dingman (2002) (BMI default 0.622)"
    )
    sigma: Optional[float] = Field(
        None, units="watt/meter**2/kelvin**4", description="Stefan-Boltzmann constant (BMI default 5.67e-8)"
    )
    sea_level_p0: Optional[float] = Field(None, units="pascal", description="sea-level pressure (BMI default 101325.0)")
    sea_level_T0: Optional[float] = Field(None, units=CommonUnits.Kelvin, description="sea-level temperature (BMI default 288.15)")
    T_lapse_rate: Optional[float] = Field(None, units="kelvin/meter", description="temperature lapse rate (BMI default 0.0065)")
    uni_gas_const: Optional[float] = Field(
        None, units="joule/mole/kelvin", description="universal gas constant (BMI default 8.3144598)"
    )
    M_mass_air: Optional[float] = Field(None, units="kilogram/mole", description="molar mass of dry air (BMI default 0.0289644)")

    # -----------------------
    # Glacier dynamics
    # -----------------------
    min_glacier_thick: Optional[float] = Field(None, units=CommonUnits.Meter, description="minimum glacier thickness (BMI default 1.0)")
    glens_A: Optional[float] = Field(None, units="pascal**-3/second", description="Glen's law coefficient (BMI default 2.142e-16)")
    B: Optional[float] = Field(None, units="meter/pascal/year", description="flow law parameter, MacGregor (2000) (BMI default 0.0012)")
    char_sliding_vel: Optional[float] = Field(None, units="meter/year", description="characteristic sliding velocity (BMI default 10.0)")
    char_tau_bed: Optional[float] = Field(None, units="pascal", description="characteristic bed shear stress (BMI default 100000.0)")
    depth_to_water_table: Optional[float] = Field(
        None, units=CommonUnits.Meter, description="ice surface to water table distance (BMI default 20.0)"
    )
    max_float_fraction: Optional[float] = Field(None, units=CommonUnits.Percent, description="max water level in ice (BMI default 80.0)")
    Hp_eff: Optional[float] = Field(None, units=CommonUnits.Meter, description="effective water pressure head (BMI default 20.0)")
    init_ELA: Optional[float] = Field(None, units=CommonUnits.Meter, description="initial equilibrium line altitude (BMI default 3350.0)")
    ELA_step_size: Optional[float] = Field(None, units=CommonUnits.Meter, description="ELA step size (BMI default -10.0)")
    ELA_step_interval: Optional[float] = Field(None, units=CommonUnits.Meter, description="ELA step interval (BMI default 500.0)")
    grad_Bz: Optional[float] = Field(None, units="meter/year/meter", description="mass balance gradient in z (BMI default 0.01)")
    max_Bz: Optional[float] = Field(None, units="meter/year", description="maximum mass balance (BMI default 2.0)")
    spinup_time: Optional[float] = Field(None, units="year", description="spinup time (BMI default 200.0)")
    sea_level: Optional[float] = Field(None, units=CommonUnits.Meter, description="sea level (BMI default -100.0)")
    geothermal_heat_flux: Optional[float] = Field(
        None, units="joule/year/meter**2", description="geothermal heat flux (BMI default 1575000.0)"
    )
    geothermal_gradient: Optional[float] = Field(None, units="delta_degC/meter", description="geothermal gradient (BMI default -0.0255)")

    def to_yaml_str(self) -> str:
        return format_serializers.to_yaml_str(self.dict(by_alias=True, exclude_none=True))
