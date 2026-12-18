"""Task 3: HAZUS CSM building fragility and cross-section debris impacts.

DLML 3.2 provides the HAZUS 6.1 peak-roof-drift fragility thresholds. FEMA
6.1 capacity points and modal factors are materialized separately and hashed.
Explicit material codes map to FEMA HAZUS archetypes; opaque or blank codes
receive documented deterministic inference for the citywide sensitivity case.
"""
from __future__ import annotations

import math

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.special import ndtr
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from seismic_common import ROOT, load_config, load_metric_links, output_path, require_inputs, require_metric_crs


PARAM_ROOT = ROOT / "data/model_parameters"
FRAGILITY_CSV = (PARAM_ROOT / "simcenter-dlml-3.2/seismic/building/portfolio/"
                 "Hazus v6.1/fragility.csv")
CAPACITY_CSV = PARAM_ROOT / "fema-hazus-6.1-capacity-curves.csv"
ATTRS = ["Year Property Built", "Number of Stories", "Construction Type", "Use Definition"]
LEVELS = ("HC", "MC", "LC", "PC")
CODE_CROSSWALK = {"WOO": "wood", "ROW": "rowhome", "STE": "steel", "S": "steel",
                  "CON": "concrete", "C": "concrete", "MAS": "masonry", "BRI": "masonry"}


def _key(values: pd.Series) -> pd.Series:
    return (values.astype("string").str.strip().str.upper()
            .str.replace(r"^SF", "", regex=True).str.replace(r"\.0$", "", regex=True)
            .str.zfill(7))


def _story(value, height_m) -> float:
    n = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.notna(n) and n > 0:
        return float(n)
    h = pd.to_numeric(pd.Series([height_m]), errors="coerce").iloc[0]
    return max(1.0, float(round(h / 3.5))) if pd.notna(h) and h > 0 else np.nan


def _band(stories: float) -> str | None:
    if not np.isfinite(stories):
        return None
    return "1-3" if stories <= 3 else "4-7" if stories <= 7 else "8+"


def _assign_level(year) -> str | None:
    y = pd.to_numeric(pd.Series([year]), errors="coerce").iloc[0]
    if pd.isna(y) or y < 1800 or y > 2030:
        return None
    # Project vintage approximation to FEMA's four conventional design levels.
    if y < 1941:
        return "PC"
    if y < 1974:
        return "LC"
    if y < 1995:
        return "MC"
    return "HC"


def _class_for_height(base: str, stories: float) -> str:
    if base in {"W1", "W2"}:
        return base
    band = "L" if stories <= 3 else "M" if stories <= 7 else "H"
    if base in {"S1", "C1", "C2", "RM2"}:
        return f"{base}{band}"
    if base == "RM1":
        return f"RM1{'L' if stories <= 3 else 'M'}"
    if base == "URM":
        return f"URM{'L' if stories <= 3 else 'M'}"
    return "W1"


def _typology(code, use, stories: float, year, infer: bool) -> tuple[str | None, bool, str]:
    """Return FEMA curve type, explicit-material eligibility, and assignment source."""
    code = str(code).strip().upper() if pd.notna(code) else ""
    use = str(use).strip().lower() if pd.notna(use) else ""
    year_num = pd.to_numeric(pd.Series([year]), errors="coerce").iloc[0]
    if not np.isfinite(stories) or stories < 1:
        return None, False, "unclassified_no_story_height"
    commercial = any(x in use for x in ("commercial", "industrial", "government", "mixed-use", "mixed use"))
    single_family = "single family" in use
    material = CODE_CROSSWALK.get(code)
    recognized = material is not None
    if material == "wood":
        base = "W2" if commercial else "W1"
    elif material == "rowhome":
        base = "W1"
    elif material == "steel":
        base = "S1"
    elif material == "concrete":
        base = "C2"
    elif material == "masonry":
        if np.isfinite(year_num) and year_num < 1941 and commercial:
            base = "URM"
        else:
            base = "RM2" if stories >= 8 else "RM1"
    else:
        if not infer:
            return None, False, "not_explicit_material"
        if commercial and np.isfinite(year_num) and year_num < 1941:
            base = "URM"
        elif stories >= 4:
            base = "C2"
        elif single_family:
            base = "W1"
        elif "multi-family" in use or "multifamily" in use or commercial:
            base = "W2"
        else:
            base = "W1"
    if recognized:
        assignment = "explicit_code_crosswalk"
    elif code:
        assignment = "inferred_opaque_code"
    else:
        assignment = "inferred_blank_or_unmatched"
    return _class_for_height(base, stories), recognized, assignment


def _impute_fields(buildings: gpd.GeoDataFrame, parcels: pd.DataFrame) -> gpd.GeoDataFrame:
    """Join assessor fields and apply the documented nearest-story-band fallback."""
    b = buildings.copy()
    b["join_key"] = _key(b["mblr"])
    p = parcels.copy()
    p["join_key"] = _key(p["parcel_key"])
    p = p.drop_duplicates("join_key", keep="first").set_index("join_key")
    for col in ATTRS:
        # Mutable object columns avoid copy-on-write cost for donor imputations
        # on pandas' Arrow-backed strings.
        b[col] = b["join_key"].map(p[col]).astype(object)
    b["assessor_joined"] = b["join_key"].isin(p.index)
    b["construction_code_original"] = b["Construction Type"]
    year_num = pd.to_numeric(b["Year Property Built"], errors="coerce")
    b["Year Property Built"] = year_num.where(year_num.between(1800, 2030)).astype(object)
    b["stories_model"] = [_story(s, h) for s, h in zip(b["Number of Stories"], b["height_m"])]
    b["story_band"] = b["stories_model"].map(_band)
    b["imputation_level"] = np.where(b["assessor_joined"], "assessor", "unresolved")
    for col in ATTRS:
        b[f"imputed_{col.lower().replace(' ', '_')}"] = False

    donor = b.loc[b["assessor_joined"]].copy()
    donor = donor.loc[donor["geometry"].notna() & donor["story_band"].notna()]
    donor["centroid"] = donor.geometry.centroid
    donor_points = gpd.GeoDataFrame(donor[["story_band", *ATTRS]].copy(),
                                    geometry=donor["centroid"], crs=b.crs)
    # Fill all missing construction/use/year attributes needed by the full
    # inventory inference. Donor values never become explicit materials.
    needs_mask = (~b["assessor_joined"] | b["Year Property Built"].isna())
    needs = b.loc[needs_mask].copy()
    if needs.empty:
        return b
    need_points = gpd.GeoDataFrame(needs[["story_band"]].copy(),
                                   geometry=needs.geometry.centroid, crs=b.crs)
    trees = {}
    study_area_values = {}
    for band, group in donor_points.groupby("story_band", sort=True):
        xy = np.column_stack((group.geometry.x.to_numpy(), group.geometry.y.to_numpy()))
        trees[band] = (group, cKDTree(xy))
        year_values = pd.to_numeric(group["Year Property Built"], errors="coerce")
        year_values = year_values.loc[year_values.between(1800, 2030)]
        fallback = {"Year Property Built": (str(int(round(float(year_values.median()))))
                                               if not year_values.empty else None)}
        for col in ("Construction Type", "Use Definition"):
            values = group[col].dropna().astype(str).str.strip()
            values = values.loc[values.ne("")]
            counts = values.value_counts()
            fallback[col] = sorted(counts[counts == counts.max()].index.astype(str))[0] if not counts.empty else None
        study_area_values[band] = fallback
    print(f"Applying documented attribute fallbacks to {len(needs):,} footprints...", flush=True)
    for count, (idx, row) in enumerate(needs.iterrows(), start=1):
        point = need_points.loc[idx].geometry
        band = row["story_band"]
        if band is None or band not in trees:
            continue
        donor_band, tree = trees[band]
        k = min(5, len(donor_band))
        xy = np.asarray([[point.x, point.y]])
        distances, positions = tree.query(xy, k=k, distance_upper_bound=100.0)
        distances = np.atleast_1d(distances).reshape(-1)
        positions = np.atleast_1d(positions).reshape(-1)
        valid = np.isfinite(distances) & (positions < len(donor_band))
        level = "nearest_100m_story_band"
        if not valid.any():
            distances, positions = tree.query(xy, k=k, distance_upper_bound=500.0)
            distances = np.atleast_1d(distances).reshape(-1)
            positions = np.atleast_1d(positions).reshape(-1)
            valid = np.isfinite(distances) & (positions < len(donor_band))
            level = "nearest_500m_story_band"
        candidates = []
        if valid.any():
            pairs = sorted(zip(distances[valid], positions[valid]), key=lambda pair: (pair[0], pair[1]))
            cand = donor_band.iloc[[int(pos) for _, pos in pairs]].copy()
            cand["distance_m"] = [float(dist) for dist, _ in pairs]
            candidates = cand.to_dict("records")
        study_fallback = not candidates
        if study_fallback:
            level = "study_area_story_band"
        b.at[idx, "imputation_level"] = level
        for col in ATTRS:
            flag = f"imputed_{col.lower().replace(' ', '_')}"
            if pd.notna(b.at[idx, col]) and str(b.at[idx, col]).strip():
                continue
            if study_fallback:
                value = study_area_values[band].get(col)
                if value is None:
                    continue
                b.at[idx, col] = value
                b.at[idx, flag] = True
                continue
            values = [c.get(col) for c in candidates if pd.notna(c.get(col)) and str(c.get(col)).strip()]
            if not values:
                value = study_area_values.get(band, {}).get(col)
                if value is not None:
                    b.at[idx, col] = value
                    b.at[idx, flag] = True
                    b.at[idx, "imputation_level"] = "study_area_story_band"
                continue
            flag = f"imputed_{col.lower().replace(' ', '_')}"
            if col == "Year Property Built":
                donor_years = pd.to_numeric(pd.Series(values), errors="coerce")
                donor_years = donor_years.loc[donor_years.between(1800, 2030)]
                if donor_years.empty:
                    value = study_area_values.get(band, {}).get(col)
                    if value is not None:
                        b.at[idx, col] = value
                        b.at[idx, flag] = True
                        b.at[idx, "imputation_level"] = "study_area_story_band"
                else:
                    b.at[idx, col] = str(int(round(float(donor_years.median()))))
            else:
                counts = pd.Series(values, dtype="string").value_counts()
                top = set(counts[counts == counts.max()].index.astype(str))
                # Donors are distance ordered; ties use nearest donor, then lexical.
                tied = [str(v) for v in values if str(v) in top]
                b.at[idx, col] = min(tied, key=lambda v: (tied.index(v), v))
            b.at[idx, flag] = True
        if count % 2000 == 0:
            print(f"  imputed {count:,}/{len(needs):,}", flush=True)
    b["Number of Stories"] = b["Number of Stories"].fillna(b["stories_model"].round().astype("Int64").astype("string"))
    return b


def _load_shaking(points: gpd.GeoDataFrame, shakemap_path, cfg: dict) -> gpd.GeoDataFrame:
    result = points.copy()
    for layer, field in (("psa03", "sa03_g"), ("psa10", "sa10_g")):
        polys = gpd.read_file(shakemap_path, layer=layer)
        require_metric_crs(polys, cfg, f"ShakeMap {layer}")
        hits = gpd.sjoin(points, polys[[field, "geometry"]], how="left", predicate="intersects")
        values = hits.groupby("building_id", sort=False)[field].first()
        missing = result["building_id"].map(values).isna()
        if missing.any():
            near = gpd.sjoin_nearest(points.loc[missing], polys[[field, "geometry"]], how="left")
            values = values.reindex(values.index.union(near["building_id"]))
            values.update(near.groupby("building_id")[field].first())
        result[field] = result["building_id"].map(values)
    return result


def _demand_intersection(sa03: float, sa10: float, cap: pd.Series) -> tuple[float, float]:
    """Iterate FEMA CSM capacity/demand intersection for one spectrum (g, inches)."""
    if not np.isfinite(sa03) or not np.isfinite(sa10) or sa03 <= 0 or sa10 <= 0:
        return np.nan, np.nan
    tav_input = max(0.30, sa10 / sa03)
    tvd = 4.0  # FEMA WUS M~7 reference default; documented event-duration boundary.
    dy, ay = float(cap.yield_displacement_in), float(cap.yield_acceleration_g)
    du, au = float(cap.ultimate_displacement_in), float(cap.ultimate_acceleration_g)
    kp = (au - ay) / max(du - dy, 1e-9)
    kappa = float(cap.kappa_long_duration)
    be = float(cap.elastic_damping_pct)
    beta = be
    periods = np.geomspace(0.03, 4.0, 700)
    spectral_d = 9.8 * np.maximum(sa03, sa10 / periods) * periods**2
    # The short/velocity branches are joined at the HAZUS spectrum transition.
    raw_sa = np.where(periods <= tav_input, sa03,
                      np.where(periods <= tvd, sa10 / periods, sa10 * tvd / periods**2))
    spectral_d = 9.8 * raw_sa * periods**2
    displacement = np.nan
    acceleration = np.nan
    for _ in range(20):
        ra = 2.12 / (3.21 - 0.68 * math.log(max(beta, 5.0)))
        rv = 1.65 / (2.31 - 0.41 * math.log(max(beta, 5.0)))
        tav_beta = tav_input * ra / max(rv, 1e-9)
        sa = np.where(periods <= tav_beta, sa03 / ra,
                      np.where(periods <= tvd, (sa10 / periods) / rv,
                               (sa10 * tvd / periods**2) / rv))
        sd = 9.8 * sa * periods**2
        order = np.argsort(sd)
        sd, sa, order = sd[order], sa[order], order
        cap_a = np.interp(sd, [0.0, dy, du, max(du * 10, sd[-1])], [0.0, ay, au, au])
        delta = sa - cap_a
        crossings = np.flatnonzero(delta[:-1] * delta[1:] <= 0)
        if len(crossings):
            j = int(crossings[0])
            frac = abs(delta[j]) / max(abs(delta[j]) + abs(delta[j + 1]), 1e-12)
            displacement = float(sd[j] + frac * (sd[j + 1] - sd[j]))
            acceleration = float(sa[j] + frac * (sa[j + 1] - sa[j]))
        else:
            j = int(np.argmin(np.abs(delta)))
            displacement, acceleration = float(sd[j]), float(sa[j])
        post = max(0.0, displacement - dy)
        area = 4.0 * max(0.0, ay * post - 0.5 * kp * min(post, du - dy) ** 2)
        if displacement > du:
            area += 4.0 * au * (displacement - du)
        beta_new = min(60.0, max(5.0, be + 100.0 * kappa * area /
                                 max(2 * math.pi * displacement * acceleration, 1e-9)))
        if abs(beta_new - beta) < 0.05:
            beta = beta_new
            break
        beta = 0.5 * (beta + beta_new)
    return displacement, acceleration


def _fragility_table() -> pd.DataFrame:
    f = pd.read_csv(FRAGILITY_CSV)
    return f.set_index("ID")


def _fragility_id(building_type: str, level: str) -> str:
    if building_type in {"W1", "W2"}:
        return f"STR.{building_type}.{level}"
    for prefix in ("S1", "C1", "C2", "RM1", "RM2", "URM"):
        if building_type.startswith(prefix):
            subtype = building_type[len(prefix):]
            return f"STR.{prefix}.{subtype}.{level}"
    raise ValueError(f"No DLML structural ID for {building_type}")


def _csm_building_damage(buildings: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    capacities = pd.read_csv(CAPACITY_CSV).set_index(["building_type", "design_level"])
    frag = _fragility_table()
    states = ("slight", "moderate", "extensive", "complete")
    keys = ["building_type", "design_level", "sa03_g", "sa10_g"]
    unique = buildings[keys].drop_duplicates().reset_index(drop=True)
    response = {}
    def cache_key(typ, level, sa03, sa10):
        return (typ, level, None if pd.isna(sa03) else float(sa03),
                None if pd.isna(sa10) else float(sa10))
    for row in unique.itertuples(index=False):
        cap = capacities.loc[(row.building_type, row.design_level)]
        response[cache_key(row.building_type, row.design_level, row.sa03_g, row.sa10_g)] = _demand_intersection(
            row.sa03_g, row.sa10_g, cap)[0]
    damage = buildings.copy()
    tuples = [cache_key(*row) for row in damage[keys].itertuples(index=False, name=None)]
    damage["spectral_displacement_in"] = [response[k] for k in tuples]
    alpha2 = np.array([capacities.loc[(t, l), "alpha2"] for t, l in
                       zip(damage["building_type"], damage["design_level"])])
    damage["peak_roof_drift_ratio"] = damage["spectral_displacement_in"] / (
        damage["height_m"].clip(lower=1.0).to_numpy() * 39.3700787 * alpha2)
    for i, state in enumerate(states, 1):
        probs = np.zeros(len(damage), dtype=float)
        for (typ, level), indexes in damage.groupby(["building_type", "design_level"], sort=False).groups.items():
            frag_id = _fragility_id(typ, level)
            if frag_id not in frag.index:
                raise ValueError(f"DLML 3.2 lacks required structural fragility {frag_id}")
            median = float(frag.loc[frag_id, f"LS{i}-Theta_0"])
            beta = float(frag.loc[frag_id, f"LS{i}-Theta_1"])
            drift = damage.loc[indexes, "peak_roof_drift_ratio"].to_numpy(dtype=float)
            ok = np.isfinite(drift) & (drift > 0)
            group_indexes = np.asarray(list(indexes))
            probs[group_indexes[ok]] = ndtr(np.log(drift[ok] / median) / beta)
        damage[f"p_exceed_{state}"] = probs
    return gpd.GeoDataFrame(damage, geometry="geometry", crs=buildings.crs)


def _cross_section_debris(damage: gpd.GeoDataFrame, roads: gpd.GeoDataFrame, cfg: dict) -> pd.DataFrame:
    """Sample perpendicular link cross-sections every 2 m and estimate impact curves."""
    k3 = float(cfg.get("debris_k_ds3", 0.30))
    k4 = float(cfg.get("debris_k_ds4", 0.60))
    min_width = float(cfg.get("min_clear_width_m", 3.0))
    min_ratio = float(cfg.get("min_residual_width_ratio", 0.15))
    b = damage.copy()
    # Join per-footprint fragility output back to the source geometry and make
    # DS3/DS4 influence buffers. Building fragility is probabilistic; buffer
    # intersections below become link-level exceedance probabilities.
    b["p_ds3"] = b["p_exceed_extensive"].fillna(0.0)
    b["p_ds4"] = b["p_exceed_complete"].fillna(0.0)
    b["buffer3"] = [geom.buffer(k3 * h) for geom, h in zip(b.geometry, b["height_m"])]
    b["buffer4"] = [geom.buffer(k4 * h) for geom, h in zip(b.geometry, b["height_m"])]
    b3 = gpd.GeoDataFrame(b[["building_id", "p_ds3", "p_ds4", "buffer3", "buffer4"]].copy(),
                          geometry=b["buffer3"], crs=b.crs)
    hits = gpd.sjoin(roads, b3, how="inner", predicate="intersects")
    if hits.empty:
        return pd.DataFrame(columns=["link_id", "p_exceed_slight", "p_exceed_moderate",
                                     "p_exceed_extensive", "p_exceed_complete",
                                     "min_residual_width_ratio", "min_clear_width_m"])
    grouped = hits.groupby("link_id", sort=True)
    rows = []
    print(f"Evaluating 2 m debris cross-sections on {len(grouped):,} candidate links...", flush=True)
    for n_link, (link_id, candidates) in enumerate(grouped, start=1):
        link = candidates.geometry.iloc[0]
        width = max(float(candidates["lanes"].iloc[0] or 1.0) * 3.5, 3.0)
        p3s = candidates["p_ds3"].to_numpy(dtype=float)
        p4s = candidates["p_ds4"].to_numpy(dtype=float)
        pany3 = float(1.0 - np.prod(1.0 - np.clip(p3s, 0, 1)))
        pany4 = float(1.0 - np.prod(1.0 - np.clip(p4s, 0, 1)))
        union3 = unary_union(candidates["buffer3"].tolist())
        union4 = unary_union(candidates["buffer4"].tolist())
        n = max(1, int(math.ceil(link.length / 2.0)))
        min_clear = width
        for j in range(n + 1):
            distance = min(link.length, j * 2.0)
            center = link.interpolate(distance)
            before = link.interpolate(max(0.0, distance - 0.5))
            after = link.interpolate(min(link.length, distance + 0.5))
            dx, dy = after.x - before.x, after.y - before.y
            norm = math.hypot(dx, dy)
            if norm == 0:
                continue
            nx, ny = -dy / norm, dx / norm
            section = LineString([(center.x - nx * width / 2, center.y - ny * width / 2),
                                  (center.x + nx * width / 2, center.y + ny * width / 2)])
            l3 = section.intersection(union3).length
            l4 = section.intersection(union4).length
            blocked = pany3 * l3 + pany4 * max(0.0, l4 - l3)
            min_clear = min(min_clear, max(0.0, width - min(width, blocked)))
        ratio = min_clear / width
        severe_threshold = ratio <= min_ratio or min_clear < min_width
        p_ext = pany3 if severe_threshold else pany3 * max(0.0, min(1.0, 1.0 - ratio))
        p_comp = pany4 if severe_threshold else pany4 * max(0.0, min(1.0, (0.5 - ratio) / 0.5))
        p_ext = min(pany3, p_ext)
        p_comp = min(p_ext, p_comp)
        rows.append({"link_id": str(link_id), "p_exceed_slight": pany3,
                     "p_exceed_moderate": pany3, "p_exceed_extensive": p_ext,
                     "p_exceed_complete": p_comp,
                     "min_residual_width_ratio": ratio, "min_clear_width_m": min_clear})
        if n_link % 500 == 0:
            print(f"  cross-section links {n_link:,}/{len(grouped):,}", flush=True)
    return pd.DataFrame(rows)


def build_products(cfg: dict) -> tuple[gpd.GeoDataFrame, pd.DataFrame, gpd.GeoDataFrame, pd.DataFrame]:
    paths = require_inputs(cfg, "buildings", "parcels", "shakemap", "links")
    links = load_metric_links(cfg)
    buildings = gpd.read_file(paths["buildings"], layer="buildings")
    require_metric_crs(buildings, cfg, "building footprints")
    parcels = pd.read_csv(paths["parcels"], dtype="string", low_memory=False)
    buildings = _impute_fields(buildings, parcels)
    buildings["Year Property Built"] = pd.to_numeric(
        buildings["Year Property Built"], errors="coerce").round().astype("Int64")
    buildings["height_m"] = pd.to_numeric(buildings["height_m"], errors="coerce")
    missing_h = ~buildings["height_m"].gt(0)
    buildings.loc[missing_h, "height_m"] = pd.to_numeric(
        buildings.loc[missing_h, "stories_model"], errors="coerce") * 3.5
    roads = links.loc[links["road_class"].fillna("").astype(str).str.len().gt(0) &
                      pd.to_numeric(links["lanes"], errors="coerce").fillna(1).gt(0),
                      ["link_id", "lanes", "geometry"]].copy()
    buildings["design_level"] = buildings["Year Property Built"].map(_assign_level)
    buildings["construction_code"] = buildings["construction_code_original"].astype("string").str.strip().str.upper()
    buildings["building_id"] = buildings["sf16_bldgid"].astype("string")
    typologies = [_typology(code, use, stories, year, infer=True) for code, use, stories, year in zip(
        buildings["construction_code_original"], buildings["Use Definition"], buildings["stories_model"],
        buildings["Year Property Built"])]
    buildings[["building_type", "explicit_material_code", "class_assignment"]] = pd.DataFrame(
        typologies, index=buildings.index)
    valid = (buildings["building_type"].notna() & buildings["design_level"].notna() &
             buildings["height_m"].gt(0))
    full = buildings.loc[valid].copy()
    centroids = gpd.GeoDataFrame(full[["building_id"]].copy(),
                                 geometry=full.geometry.centroid, crs=full.crs)
    centroids = _load_shaking(centroids, paths["shakemap"], cfg)
    full = full.merge(centroids.drop(columns="geometry"), on="building_id", how="left")
    full = gpd.GeoDataFrame(full, geometry="geometry", crs=buildings.crs)
    full_damage = _csm_building_damage(full)
    explicit_source = buildings["explicit_material_code"].fillna(False).astype(bool)
    explicit = buildings.loc[valid & explicit_source].copy()
    explicit = explicit.merge(centroids.drop(columns="geometry"), on="building_id", how="left")
    explicit = gpd.GeoDataFrame(explicit, geometry="geometry", crs=buildings.crs)
    explicit_damage = _csm_building_damage(explicit)
    for damage in (full_damage, explicit_damage):
        damage["assessor_joined"] = damage["assessor_joined"].to_numpy()
        damage["imputation_level"] = damage["imputation_level"].to_numpy()
    full_debris = _cross_section_debris(full_damage, roads, cfg)
    explicit_debris = _cross_section_debris(explicit_damage, roads, cfg)
    return full_damage, full_debris, explicit_damage, explicit_debris


def main() -> None:
    cfg = load_config()
    if not CAPACITY_CSV.is_file():
        raise FileNotFoundError(f"Run scripts/materialize_fema_hazus_capacity_parameters.py first: {CAPACITY_CSV}")
    damage, debris, explicit_damage, explicit_debris = build_products(cfg)
    damage.to_parquet(output_path(cfg, "building_fragility.parquet"), index=False)
    debris.to_parquet(output_path(cfg, "debris_fragility.parquet"), index=False)
    explicit_damage.to_parquet(output_path(cfg, "building_fragility_explicit.parquet"), index=False)
    explicit_debris.to_parquet(output_path(cfg, "debris_fragility_explicit.parquet"), index=False)
    print(f"Wrote {len(damage):,} full-inventory and {len(explicit_damage):,} explicit-material building rows; "
          f"{len(debris):,} / {len(explicit_debris):,} debris-link rows (full / explicit)")


if __name__ == "__main__":
    main()
