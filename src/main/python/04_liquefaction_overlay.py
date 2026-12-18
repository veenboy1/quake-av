"""Task 4: Apply the configured liquefaction/PGA impact floor to MATSim links."""
import geopandas as gpd
import pandas as pd

from seismic_common import (load_config, load_metric_links, output_path,
                            require_inputs, require_metric_crs)


def build_overlay(cfg: dict) -> pd.DataFrame:
    paths = require_inputs(cfg, "liquefaction", "shakemap", "links")
    links = load_metric_links(cfg)
    zones = gpd.read_file(paths["liquefaction"], layer="liquefaction")
    pga = gpd.read_file(paths["shakemap"], layer="pga")
    for layer, label in ((zones, "Liquefaction zones"), (pga, "PGA ShakeMap")):
        require_metric_crs(layer, cfg, label)
    if "susceptibility" not in zones or "pga_g" not in pga:
        raise ValueError("Prepared hazard fields missing (susceptibility, pga_g)")

    min_pga = float(cfg.get("liquefaction_min_pga_g", 0.20))
    moderate_pga = float(cfg.get("liquefaction_moderate_pga_g", 0.40))
    capacity_factor = float(cfg.get("liquefaction_capacity_factor", 0.75))
    speed_factor = float(cfg.get("liquefaction_freespeed_factor", 0.50))
    # Keep network links that represent roads; exclude non-road links when OSM
    # classification is available. Link IDs are retained as strings end-to-end.
    roads = links.loc[links["road_class"].fillna("").astype(str).str.len() > 0,
                      ["link_id", "geometry"]].copy()
    zones = zones.loc[zones["susceptibility"].astype(str).str.lower().isin(
        {"high", "very high"}), ["susceptibility", "geometry"]]
    # The source has multipart hazard zones spanning large extents. Exploding
    # them lets the STRtree reject distant components before exact predicates.
    zones = zones.explode(index_parts=False, ignore_index=True)
    print(f"Overlaying {len(roads):,} road links with liquefaction zones...", flush=True)
    zone_hits = gpd.sjoin(roads, zones, how="inner", predicate="intersects")
    print(f"Found {len(zone_hits):,} link-zone intersections; checking PGA cells...", flush=True)
    pga_hits = gpd.sjoin(roads, pga[["pga_g", "geometry"]], how="inner",
                         predicate="intersects")
    print(f"Found {len(pga_hits):,} link-PGA intersections; combining impacts...", flush=True)
    if zone_hits.empty or pga_hits.empty:
        return pd.DataFrame(columns=["link_id", "pga_g", "susceptibility",
                                     "capacity_factor", "freespeed_factor",
                                     "damage_state", "closed"])
    by_zone = (zone_hits.groupby("link_id")["susceptibility"]
               .agg(lambda values: ";".join(sorted(set(values.astype(str)))))
               .rename("susceptibility"))
    by_pga = pga_hits.groupby("link_id")["pga_g"].max().rename("pga_g")
    combined = pd.concat([by_zone, by_pga], axis=1).dropna(subset=["susceptibility", "pga_g"])
    combined = combined.loc[combined["pga_g"] >= min_pga].reset_index()
    combined["link_id"] = combined["link_id"].astype(str)
    combined["capacity_factor"] = capacity_factor
    combined["freespeed_factor"] = speed_factor
    combined["damage_state"] = combined["pga_g"].ge(moderate_pga).map(
        {True: "moderate", False: "slight"})
    combined["closed"] = False
    return combined[["link_id", "pga_g", "susceptibility", "capacity_factor",
                     "freespeed_factor", "damage_state", "closed"]]


def main() -> None:
    cfg = load_config()
    result = build_overlay(cfg)
    destination = output_path(cfg, "liquefaction_overlay.parquet")
    result.to_parquet(destination, index=False)
    print(f"Wrote {len(result):,} liquefaction-affected links to {destination}")


if __name__ == "__main__":
    main()
