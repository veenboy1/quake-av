"""Normalize downloaded SF seismic source data for the damage pipeline.

Run from the repository root. This script does not clip or rewrite the MATSim
network; it only prepares source layers for later pipeline stages.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
METRIC_CRS = "EPSG:26910"
WGS84 = "EPSG:4326"


def prepare_boundary(overwrite: bool) -> gpd.GeoDataFrame:
    source = RAW / "matsim" / "sf_boundary.geojson"
    dest = OUT / "sf_boundary.gpkg"
    boundary = gpd.read_file(source)
    if boundary.crs is None:
        boundary = boundary.set_crs(WGS84)
    if "GEOID" in boundary and not (boundary["GEOID"].astype(str) == "06075").any():
        raise ValueError("Boundary source is not San Francisco County GEOID 06075")
    metric = boundary.to_crs(METRIC_CRS)
    save_layer(metric, dest, "sf_boundary", overwrite)
    return metric


def prepare_liquefaction(overwrite: bool) -> None:
    source = RAW / "liquefaction" / "sf_soil_liquefaction_hazard.geojson"
    dest = OUT / "sf_liquefaction_hazard.gpkg"
    zones = gpd.read_file(source)
    if zones.crs is None:
        zones = zones.set_crs(WGS84)
    if "liq" not in zones:
        raise ValueError("Expected DataSF 'liq' susceptibility class field")
    labels = {"H": "High", "VH": "Very High"}
    observed = set(zones["liq"].dropna().astype(str).str.upper())
    if not observed or not observed <= labels.keys():
        raise ValueError(f"Unexpected liquefaction classes: {sorted(observed)}")
    zones["susceptibility"] = zones["liq"].astype(str).str.upper().map(labels)
    zones = zones[["susceptibility", "liq", "geometry"]].to_crs(METRIC_CRS)
    save_layer(zones, dest, "liquefaction", overwrite)


def prepare_shakemap(overwrite: bool) -> None:
    source_dir = RAW / "shakemap" / "hayward_m7"
    dest = OUT / "hayward_m7_shakemap.gpkg"
    definitions = (("pga", "pga.shp", "PGA"),
                   ("psa03", "psa03.shp", "Sa03"),
                   ("psa10", "psa10.shp", "Sa10"))
    for index, (layer, filename, metric_name) in enumerate(definitions):
        source = source_dir / filename
        gdf = gpd.read_file(source)
        if gdf.crs is None:
            raise ValueError(f"Missing CRS sidecar for {source.name}")
        field = "PARAMVALUE" if "PARAMVALUE" in gdf.columns else "VALUE"
        if field not in gdf:
            raise ValueError(f"No motion value field found in {source.name}")
        gdf[f"{metric_name.lower()}_g"] = pd.to_numeric(gdf[field], errors="coerce")
        if gdf[f"{metric_name.lower()}_g"].isna().any():
            raise ValueError(f"Null/invalid motion values in {source.name}")
        # USGS's shape.zip records metric values in fractions of g in PARAMVALUE.
        gdf = gdf[["GRID_CODE", f"{metric_name.lower()}_g", "geometry"]].to_crs(METRIC_CRS)
        save_layer(gdf, dest, layer, overwrite if index == 0 else False,
                   mode="w" if index == 0 else "a")


def prepare_buildings(overwrite: bool, chunk_size: int = 25000) -> None:
    source = RAW / "datasf" / "sf_building_footprints.csv"
    dest = OUT / "sf_building_footprints.gpkg"
    if dest.exists() and not overwrite:
        raise FileExistsError(f"Refusing to replace {dest}; rerun with --overwrite")
    if dest.exists():
        dest.unlink()
    usecols = ["sf16_bldgid", "mblr", "area_id", "hgt_mediancm", "hgt_median_m", "shape"]
    first = True
    for frame in pd.read_csv(source, usecols=usecols, dtype={"mblr": "string"},
                             chunksize=chunk_size, low_memory=False):
        frame = frame.dropna(subset=["shape"])
        geom = gpd.GeoSeries.from_wkt(frame.pop("shape"), crs=WGS84)
        frame["parcel_key"] = frame["mblr"].astype("string").str.replace(r"^SF", "", regex=True)
        frame["height_m"] = pd.to_numeric(frame["hgt_median_m"], errors="coerce")
        out = gpd.GeoDataFrame(frame, geometry=geom, crs=WGS84).to_crs(METRIC_CRS)
        out.to_file(dest, layer="buildings", driver="GPKG", mode="w" if first else "a",
                    index=False)
        first = False
    if first:
        raise ValueError("No building footprint rows were parsed")


def prepare_parcels(overwrite: bool, chunk_size: int = 100000) -> None:
    source = RAW / "datasf" / "sf_assessor_parcels.csv"
    dest = OUT / "sf_assessor_parcels.csv"
    if dest.exists() and not overwrite:
        raise FileExistsError(f"Refusing to replace {dest}; rerun with --overwrite")
    columns = ["Parcel Number", "Year Property Built", "Number of Stories",
               "Construction Type", "Use Definition", "Property Class Code Definition"]
    first = True
    for frame in pd.read_csv(source, usecols=columns, dtype="string", chunksize=chunk_size,
                             low_memory=False):
        frame["parcel_key"] = frame["Parcel Number"].str.strip().str.upper().str.zfill(7)
        frame = frame.drop_duplicates(subset="parcel_key", keep="first")
        frame.to_csv(dest, mode="w" if first else "a", index=False, header=first)
        first = False
    if first:
        raise ValueError("No assessor parcel rows were parsed")


def prepare_nbi(boundary_metric: gpd.GeoDataFrame, overwrite: bool, buffer_m: float = 5000.0) -> None:
    source = RAW / "nbi" / "CA26.json"
    json_dest = OUT / "sf_nbi_corridor.json"
    point_dest = OUT / "sf_nbi_corridor.gpkg"
    if (json_dest.exists() or point_dest.exists()) and not overwrite:
        raise FileExistsError("NBI corridor outputs already exist; use --overwrite")
    records = json.loads(source.read_text(encoding="utf-8"))
    boundary = boundary_metric.geometry.unary_union.buffer(buffer_m)
    selected, point_rows = [], []
    candidates = []
    for row in records:
        if row.get("BL01") != 6 or row.get("BL05") is None or row.get("BL06") is None:
            continue
        county_fips = int(row.get("BL02") or 0)
        if county_fips == 75 or (-122.75 <= float(row["BL06"]) <= -122.25 and
                                 37.60 <= float(row["BL05"]) <= 37.95):
            candidates.append(row)
    candidate_points = gpd.GeoDataFrame(
        {"candidate_index": range(len(candidates))},
        geometry=gpd.points_from_xy([float(r["BL06"]) for r in candidates],
                                    [float(r["BL05"]) for r in candidates]),
        crs=WGS84,
    ).to_crs(METRIC_CRS)
    for row, point in zip(candidates, candidate_points.geometry):
        if int(row.get("BL02") or 0) != 75 and not boundary.covers(point):
            continue
        selected.append(row)
        point_rows.append({
            "bridge_id": row.get("BID01"), "bridge_name": row.get("BID02"),
            "county_fips": str(row.get("BL02", "")).zfill(3),
            "year_built": row.get("BW01"), "skew": row.get("BG02"),
            "deck_width": row.get("BG05"), "route": row.get("BL03"),
            "bridge_length": row.get("BG01"), "structure_kind": row.get("BCL01"),
            "features_json": json.dumps(row.get("Features", []), separators=(",", ":")),
            "span_sets_json": json.dumps(row.get("SpanSets", []), separators=(",", ":")),
            "geometry": point,
        })
    if not selected:
        raise ValueError("NBI spatial selection returned no records")
    json_dest.write_text(json.dumps(selected, separators=(",", ":")), encoding="utf-8")
    gpd.GeoDataFrame(point_rows, geometry="geometry", crs=METRIC_CRS).to_file(
        point_dest, layer="bridges", driver="GPKG")


def save_layer(frame: gpd.GeoDataFrame, dest: Path, layer: str, overwrite: bool,
               mode: str = "w") -> None:
    if dest.exists() and mode == "w" and not overwrite:
        raise FileExistsError(f"Refusing to replace {dest}; rerun with --overwrite")
    if mode == "w" and dest.exists():
        dest.unlink()
    frame.to_file(dest, layer=layer, driver="GPKG", mode=mode, index=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overwrite", action="store_true",
                        help="replace generated processed files")
    parser.add_argument("--skip-buildings", action="store_true",
                        help="skip the long, chunked 1.3 GB assessor and footprint conversion")
    parser.add_argument("--only-buildings", action="store_true",
                        help="prepare only the building and assessor datasets")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not args.only_buildings:
        boundary = prepare_boundary(args.overwrite)
        prepare_liquefaction(args.overwrite)
        prepare_shakemap(args.overwrite)
        prepare_nbi(boundary, args.overwrite)
    if not args.skip_buildings:
        prepare_buildings(args.overwrite)
        prepare_parcels(args.overwrite)
    print(f"Prepared source layers under {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Input preparation failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
