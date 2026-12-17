from __future__ import annotations

import dataclasses
import enum
import pathlib
import typing

import geopandas as gpd
import hypy
import pandas as pd


def read_hydrofabric(hydrofabric: pathlib.Path) -> HydroFabric:
    # NOTE: breaking change, dropping support for gpkg hydrofabric
    # Read the catchment hydrofabric data
    match _hf_version(hydrofabric):
        case _HFVersion.HF_2_0:
            return _read_legacy_gpkg_hydrofabric(hydrofabric)
        case _HFVersion.HF_2_1:
            return _read_gpkg_hydrofabric_2_1(hydrofabric)
        case _HFVersion.HF_2_2:
            return _read_gpkg_hydrofabric_2_2(hydrofabric)
        case _HFVersion.HF_4_0:
            return _read_gpkg_hydrofabric_4_0(hydrofabric)
        case _:
            raise RuntimeError("unreachable")


@dataclasses.dataclass
class HydroFabric:
    nexuses: gpd.GeoDataFrame
    divides: gpd.GeoDataFrame
    flowpaths: gpd.GeoDataFrame
    crosswalk: pd.Series


def find_eval_feature(
    hydrofabric: pathlib.Path,
    eval_feature: str | None,
) -> hypy.Nexus:
    def ids(nexuses: typing.Iterable[hypy.Nexus]) -> str:
        return ", ".join(str(nexus.id) for nexus in nexuses)

    hf = read_hydrofabric(hydrofabric)

    gauged = build_gauged_hyfeatures_nexuses(hf)
    if not gauged:
        raise ValueError(f"no gauged nexuses found in hydrofabric {hydrofabric}")

    if not eval_feature:
        if len(gauged) > 1:
            raise ValueError(
                f"hydrofabric {hydrofabric} has {len(gauged)} gauged nexuses, "
                "but only one can be evaluated. "
                f"set eval_feature to one of: {ids(gauged)}"
            )
        return gauged.pop()

    candidates = find_eval_candidates(eval_feature, gauged)
    if not candidates:
        raise ValueError(
            f"eval_feature {eval_feature!r} does not match a gauged nexus in "
            f"hydrofabric {hydrofabric}. gauged nexuses: {ids(gauged)}"
        )
    if len(candidates) > 1:
        raise ValueError(
            f"eval_feature {eval_feature!r} matches {len(candidates)} gauged "
            f"nexuses ({ids(candidates)}), but it must match exactly one"
        )
    return candidates.pop()


def build_gauged_hyfeatures_nexuses(hf: HydroFabric) -> list[hypy.Nexus]:
    """
    Build HY Features Nexus objects for USGS gauged locations.

    Nexus objects realize the connection between a `nexus`, an associated USGS
    gage (see hypy.nwis_location.NWISLocation), and contributing catchment
    `divides`.

    divides:
        index:
            type: str
                divide ids (e.g. 'cat-1')
        cols:
            toid: str
                nexus ids (e.g. 'nex-1')
            id: str
                flowpath ids (e.g. 'wb-1')
    nexuses:
        index:
            type: str
                nexus ids (e.g. 'nex-1')
        cols:
            geometry: shapely.geometry.Point
    crosswalk:
        index:
            type: str
                flowpath ids (e.g. 'wb-1')
        value:
            type: str
                USGS gage id
    """
    eval_nexus: list[hypy.Nexus] = []
    for wb_id, gage_id in hf.crosswalk.items():
        assert isinstance(wb_id, str), (
            f"id expected to be str subtype. is type: {type(wb_id)}"
        )
        # NOTE: assume 1 wb to 1 cat AND wb-x is in cat-x
        nexus_id = hf.divides.loc[wb_id.replace("wb", "cat"), "toid"]
        contributing_catchments = hf.divides.index[hf.divides["toid"] == nexus_id]
        nexus_geometry = hf.nexuses.at[nexus_id, "geometry"]
        location = hypy.NWISLocation(gage_id, nexus_id, nexus_geometry)
        nexus = hypy.Nexus(
            nexus_id,
            location,
            (),
            [hypy.Catchment(id, {}) for id in contributing_catchments],
        )
        eval_nexus.append(nexus)
    return eval_nexus


def find_eval_candidates(
    eval_feature: str, nexuses: list[hypy.Nexus]
) -> list[hypy.Nexus]:
    """
    eval_feature can be: `nex-`, gage id, `wb-`, or `cat-`

    If `wb-` or `cat-` only `eval_feature` included as contributing catchment.
    Consequently, if there are more than 1 contributing catchments,
    their contributions will not be included when comparing against
    observations.
    """
    candidates: list[hypy.Nexus] = []

    if eval_feature.startswith("wb-"):
        eval_feature = eval_feature.replace("wb-", "cat-")

    for n in nexuses:
        if eval_feature.startswith("nex-") and eval_feature == n.id:
            candidates.append(n)
        elif eval_feature.startswith("cat-"):
            # NOTE: only want to compare at this `wb` / `cat`, NOT all
            # `cat`s that contribute to entire nexus.
            for catchment in n.contributing_catchments:
                if eval_feature == catchment.id:
                    candidates.append(n)
                    # assume uniqueness
                    break
        else:
            assert isinstance(n._hydro_location, hypy.NWISLocation)
            if eval_feature == n._hydro_location.station_id:
                candidates.append(n)

    return candidates


class _HFVersion(enum.Enum):
    HF_2_0 = enum.auto()
    HF_2_1 = enum.auto()
    HF_2_2 = enum.auto()
    HF_4_0 = enum.auto()


def _hf_version(hydrofabric: pathlib.Path) -> _HFVersion:
    """Detect HF version using table schema. Raise KeyError if unsuccessful."""
    import sqlite3

    connection = sqlite3.connect(hydrofabric)
    query = "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'flow%';"
    try:
        cursor = connection.execute(query)
        values = cursor.fetchall()
        values = set(map(lambda v: v[0], values))
    finally:
        connection.close()
    assert len(values) >= 2, "expect at least two table names that start with 'flow'"
    # hydrofabric <= 2.1 use 'flowpaths' AND 'flowpath_attributes'
    # hydrofabric >= 2.1; < 2.2 use 'flowlines' AND 'flowpath-attributes'
    # hydrofabric >= 2.2 use 'flowpaths' AND 'flowpath-attributes'
    # hydrofabric >= 4 has 'flowpaths' AND 'flowlines'
    if {"flowlines", "flowpaths"}.issubset(values):
        return _HFVersion.HF_4_0
    elif {"flowpaths", "flowpath_attributes"} == values:
        return _HFVersion.HF_2_0
    elif {"flowlines", "flowpath-attributes"} == values:
        return _HFVersion.HF_2_1
    elif {"flowpaths", "flowpath-attributes"} == values:
        return _HFVersion.HF_2_2
    else:
        raise KeyError(f"could not determine HF version. debug information: {values!s}")


def _read_gpkg_hydrofabric_4_0(hydrofabric: pathlib.Path) -> HydroFabric:
    def replace_fp_with_wb(s: pd.Series) -> pd.Series:
        """ngen.cal uses wb- as the flowpath prefix internally"""
        # ignore if this is non-string. e.g. nexus table nexus_toid is null
        if not pd.api.types.is_string_dtype(s):
            return s
        return s.str.replace("fp-", "wb-", 1)

    # Read geopackage hydrofabric
    divides: gpd.GeoDataFrame = gpd.read_file(hydrofabric, layer="divides")
    divides["flowpath_id"] = replace_fp_with_wb(divides["flowpath_id"])
    divides.rename(columns={"flowpath_toid": "toid", "flowpath_id": "id"}, inplace=True)
    divides.set_index("divide_id", inplace=True)

    nexuses: gpd.GeoDataFrame = gpd.read_file(hydrofabric, layer="nexus")
    # hydrofabric >= 4.0 use 'nexus_id'
    nexuses["nexus_toid"] = replace_fp_with_wb(nexuses["nexus_toid"])
    nexuses.rename(columns={"nexus_id": "id", "nexus_toid": "toid"}, inplace=True)
    nexuses.set_index("id", inplace=True)

    flowpaths: gpd.GeoDataFrame = gpd.read_file(hydrofabric, layer="flowpaths")
    flowpaths["flowpath_id"] = replace_fp_with_wb(flowpaths["flowpath_id"])
    flowpaths.rename(
        columns={"flowpath_id": "id", "flowpath_toid": "toid"}, inplace=True
    )
    flowpaths.set_index("id", inplace=True)

    attributes = gpd.read_file(hydrofabric, layer="flowpath-attributes")
    attributes["flowpath_id"] = replace_fp_with_wb(attributes["flowpath_id"])
    # hydrofabric >= 4.0 use 'flowpath_id'
    attributes.set_index("flowpath_id", inplace=True)
    # like:
    # lid-WCLN3,nwis-01152500,lid-WCLN3
    # want: 01152500

    hl_reference: pd.Series = attributes["hl_reference"]
    has_gage = hl_reference.str.contains("nwis-")
    split = hl_reference[has_gage].str.split(",")
    only_gages = split.apply(
        lambda r: [x[len("nwis-") :] for x in set(r) if x.startswith("nwis-")]
    )

    crosswalk: pd.Series = only_gages.explode()
    return HydroFabric(
        nexuses=nexuses,
        divides=divides,
        flowpaths=flowpaths,
        crosswalk=crosswalk,
    )


def _read_gpkg_hydrofabric_2_2(hydrofabric: pathlib.Path) -> HydroFabric:
    # Read geopackage hydrofabric
    divides = gpd.read_file(hydrofabric, layer="divides")
    divides.set_index("divide_id", inplace=True)

    nexuses = gpd.read_file(hydrofabric, layer="nexus")
    nexuses.set_index("id", inplace=True)

    # hydrofabric >= 2.2 use 'flowpaths'
    flowpaths = gpd.read_file(hydrofabric, layer="flowpaths")
    flowpaths.set_index("id", inplace=True)

    # hydrofabric > 2.1 use 'flowpath-attributes'
    attributes = gpd.read_file(hydrofabric, layer="flowpath-attributes")
    attributes.set_index("id", inplace=True)

    # hydrofabric >= 2.2 uses 'gage' instead of 'rl_gages'
    crosswalk = attributes.loc[attributes["gage"].notna(), "gage"]
    return HydroFabric(
        nexuses=nexuses,
        divides=divides,
        flowpaths=flowpaths,
        crosswalk=crosswalk,
    )


def _read_gpkg_hydrofabric_2_1(hydrofabric: pathlib.Path) -> HydroFabric:
    # Read geopackage hydrofabric
    divides = gpd.read_file(hydrofabric, layer="divides")
    divides.set_index("divide_id", inplace=True)

    nexuses = gpd.read_file(hydrofabric, layer="nexus")
    nexuses.set_index("id", inplace=True)

    # hydrofabric > 2.1 use 'flowlines'
    flowpaths = gpd.read_file(hydrofabric, layer="flowlines")
    flowpaths.set_index("id", inplace=True)

    # hydrofabric > 2.1 use 'flowpath-attributes'
    attributes = gpd.read_file(hydrofabric, layer="flowpath-attributes")
    attributes.set_index("id", inplace=True)

    crosswalk = pd.Series(attributes[~attributes["rl_gages"].isna()]["rl_gages"])
    return HydroFabric(
        nexuses=nexuses,
        divides=divides,
        flowpaths=flowpaths,
        crosswalk=crosswalk,
    )


def _read_legacy_gpkg_hydrofabric(hydrofabric: pathlib.Path) -> HydroFabric:
    # Read geopackage hydrofabric
    divides = gpd.read_file(hydrofabric, layer="divides")
    divides.set_index("divide_id", inplace=True)

    nexuses = gpd.read_file(hydrofabric, layer="nexus")
    nexuses.set_index("id", inplace=True)

    # hydrofabric <= 2.1 use 'flowpaths'
    flowpaths = gpd.read_file(hydrofabric, layer="flowpaths")
    flowpaths.set_index("id", inplace=True)

    # hydrofabric <= 2.1 use 'flowpath_attributes'
    attributes = gpd.read_file(hydrofabric, layer="flowpath_attributes")
    attributes.set_index("id", inplace=True)

    crosswalk = pd.Series(attributes[~attributes["rl_gages"].isna()]["rl_gages"])
    return HydroFabric(
        nexuses=nexuses,
        divides=divides,
        flowpaths=flowpaths,
        crosswalk=crosswalk,
    )
