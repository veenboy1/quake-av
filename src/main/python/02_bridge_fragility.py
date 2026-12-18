"""Task 2: bridge fragility and road-class-filtered MATSim matching.

Fragility parameters are read unmodified from the pinned SimCenter DLML 3.2
HAZUS 5.1 transportation portfolio.  The 6.1 FEMA manual retains the same
HWB shaking medians and dispersion; see the source audit for the version check.
"""
from __future__ import annotations

import json

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.special import ndtr

from seismic_common import (ROOT, input_path, load_config, load_metric_links,
                            output_path, require_inputs, require_metric_crs)


PARAMETER_CSV = ROOT / "data/model_parameters/simcenter-dlml-3.2/seismic/transportation_network/portfolio/Hazus v5.1/fragility.csv"
ROAD_CLASSES = {"motorway", "motorway_link", "trunk", "trunk_link"}


def _clean_year(value) -> float:
    try:
        year = float(value)
        return year if 1900 <= year <= 2030 else np.nan
    except (TypeError, ValueError):
        return np.nan


def _n_spans(span_sets_json: str) -> int | None:
    try:
        spans = json.loads(span_sets_json or "[]")
        counts = [int(float(s["BSP02"])) for s in spans if s.get("BSP02") not in (None, "")]
        return sum(counts) if counts else None
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def assign_hwb(row: pd.Series) -> str | None:
    """Assign the documented design-era/major/single-span baseline classes.

    Detailed FHWA structure subtype crosswalks are not present in the prepared
    SNBI subset. Other classes therefore use the nearest conservative HAZUS
    conventional-bridge proxy and are explicitly flagged.
    """
    year = _clean_year(row.get("year_built"))
    length = pd.to_numeric(pd.Series([row.get("bridge_length")]), errors="coerce").iloc[0]
    spans = _n_spans(row.get("span_sets_json", ""))
    if not np.isfinite(length) or not np.isfinite(year):
        return None
    seismic_era = year >= 1975  # California threshold in Hazus Table 7-1
    if length > 150:
        return "HWB2" if seismic_era else "HWB1"
    if spans == 1:
        return "HWB4" if seismic_era else "HWB3"
    # SNBI's summarized subset does not supply the material, bearing, pier,
    # and continuity fields needed to resolve the remaining 24 detailed types.
    # Use HWB6 as a declared proxy rather than silently fabricate a subtype.
    return "HWB6"


def _load_parameters() -> pd.DataFrame:
    if not PARAMETER_CSV.is_file():
        raise FileNotFoundError(f"Pinned DLML bridge table missing: {PARAMETER_CSV}")
    table = pd.read_csv(PARAMETER_CSV)
    table = table.loc[table["ID"].astype(str).str.fullmatch(r"HWB\.GS\.(?:[1-9]|1[0-9]|2[0-8])")].copy()
    if len(table) != 28:
        raise ValueError(f"Expected all 28 HWB ground-shaking models, found {len(table)}")
    table["bridge_class"] = table["ID"].str.rsplit(".", n=1).str[-1].map(lambda x: f"HWB{x}")
    table = table.set_index("bridge_class")
    if set(table.index) != {f"HWB{i}" for i in range(1, 29)}:
        raise ValueError("Pinned bridge fragility table does not contain HWB1-HWB28")
    return table


def _sample_shakemap(points: gpd.GeoDataFrame, shakemap_path, cfg: dict) -> gpd.GeoDataFrame:
    layers = {}
    for layer, field, output in (("psa10", "sa10_g", "sa10_g"),
                                 ("psa03", "sa03_g", "sa03_g"),
                                 ("pga", "pga_g", "pga_g")):
        polygons = gpd.read_file(shakemap_path, layer=layer)
        require_metric_crs(polygons, cfg, f"ShakeMap {layer}")
        if field not in polygons:
            raise ValueError(f"ShakeMap {layer} layer has no {field} field")
        hit = gpd.sjoin(points, polygons[[field, "geometry"]], how="left", predicate="intersects")
        if hit[field].isna().any():
            nearest = gpd.sjoin_nearest(points, polygons[[field, "geometry"]], how="left")
            hit[field] = hit[field].fillna(nearest[field].to_numpy())
        layers[output] = hit.groupby("bridge_id", sort=False)[field].first()
    result = points.copy()
    for field, series in layers.items():
        result[field] = result["bridge_id"].map(series)
    return result


def build_bridge_curves(cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    paths = require_inputs(cfg, "bridges", "shakemap", "links")
    links = load_metric_links(cfg)
    bridge_path = ROOT / "data/processed/sf_nbi_corridor.gpkg"
    if not bridge_path.is_file():
        raise FileNotFoundError(f"Prepared corridor bridges are missing: {bridge_path}")
    bridges = gpd.read_file(bridge_path, layer="bridges")
    require_metric_crs(bridges, cfg, "SNBI corridor bridge points")
    if "bridge_id" not in bridges:
        raise ValueError("Prepared bridge layer has no bridge_id field")
    bridges["bridge_class"] = bridges.apply(assign_hwb, axis=1)
    bridges["class_proxy"] = bridges["bridge_class"].eq("HWB6")
    bridges = _sample_shakemap(bridges, paths["shakemap"], cfg)

    roads = links.loc[links["road_class"].astype(str).str.lower().isin(ROAD_CLASSES)].copy()
    if roads.empty:
        raise ValueError("No motorway/trunk links available for bridge matching")
    max_distance = float(cfg.get("bridge_match_max_dist_m", 25.0))
    matches = gpd.sjoin_nearest(bridges, roads[["link_id", "road_class", "geometry"]],
                                how="inner", max_distance=max_distance,
                                distance_col="match_distance_m")
    if matches.empty:
        raise ValueError(f"No SNBI bridges matched eligible road links within {max_distance:g} m")
    matches = matches.loc[matches["sa10_g"].notna() & matches["bridge_class"].notna()].copy()
    params = _load_parameters()
    rows = []
    states = ("slight", "moderate", "extensive", "complete")
    for row in matches.itertuples(index=False):
        p = params.loc[row.bridge_class]
        sa = float(row.sa10_g)
        cumulative = []
        for i, state in enumerate(states, 1):
            median = float(p[f"LS{i}-Theta_0"])
            beta = float(p[f"LS{i}-Theta_1"])
            probability = 0.0 if sa <= 0 else float(ndtr(np.log(sa / median) / beta))
            cumulative.append(probability)
        # Preserve the single-asset distribution; Task 5 combines independent
        # bridges mapped to a shared MATSim link.
        rows.append({
            "link_id": str(row.link_id), "bridge_id": str(row.bridge_id),
            "bridge_class": row.bridge_class, "class_proxy": bool(row.class_proxy),
            "match_distance_m": float(row.match_distance_m), "road_class": row.road_class,
            "sa10_g": sa, "sa03_g": float(row.sa03_g) if pd.notna(row.sa03_g) else np.nan,
            **{f"p_exceed_{s}": value for s, value in zip(states, cumulative)},
        })
    frame = pd.DataFrame(rows)
    return frame, matches


def main() -> None:
    cfg = load_config()
    frame, matches = build_bridge_curves(cfg)
    dest = output_path(cfg, "bridge_fragility_curves.parquet")
    frame.to_parquet(dest, index=False)
    match_path = output_path(cfg, "bridge_link_matches.gpkg")
    matches.to_file(match_path, layer="bridge_matches", driver="GPKG")
    print(f"Wrote {len(frame):,} bridge fragility rows to {dest}")
    print(f"Matched {frame.bridge_id.nunique():,} bridges to {frame.link_id.nunique():,} links; "
          f"{int(frame.class_proxy.sum()):,} use HWB6 class proxy")


if __name__ == "__main__":
    main()
