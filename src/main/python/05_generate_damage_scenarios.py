"""Task 5: reproducible Monte Carlo combination and percentile export."""
from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from seismic_common import input_path, load_config, load_metric_links, output_path, report_path


STATES = ("none", "slight", "moderate", "extensive", "complete")
SEVERITY = {name: i for i, name in enumerate(STATES)}
FACTORS = {
    "none": (1.0, 1.0, False),
    "slight": (0.90, 0.95, False),
    "moderate": (0.60, 0.75, False),
    "extensive": (0.30, 0.50, False),
    "complete": (np.nan, np.nan, True),
}


def _sample_state(rng: np.random.Generator, cumulative: np.ndarray) -> np.ndarray:
    """Sample ordered exceedance probabilities into mutually exclusive states."""
    c = np.asarray(cumulative, dtype=float)
    if c.ndim == 1:
        c = c.reshape(1, -1)
    if c.shape[1] != 4:
        raise ValueError("Each fragility row must provide four exceedance probabilities")
    c = np.clip(c, 0.0, 1.0)
    c = np.minimum.accumulate(c, axis=1)
    u = rng.random(c.shape[0])
    ix = (u[:, None] <= c).sum(axis=1)
    return np.asarray(STATES, dtype=object)[ix]


def _validate_curve_rows(frame: pd.DataFrame, source: str) -> None:
    cols = [f"p_exceed_{state}" for state in ("slight", "moderate", "extensive", "complete")]
    missing = [c for c in ["link_id", *cols] if c not in frame]
    if missing:
        raise ValueError(f"{source} is missing required columns: {missing}")
    vals = frame[cols].to_numpy(dtype=float)
    if not np.isfinite(vals).all() or (vals < 0).any() or (vals > 1).any():
        raise ValueError(f"{source} has non-finite or out-of-range exceedance probabilities")
    if (vals[:, 1:] > vals[:, :-1] + 1e-10).any():
        raise ValueError(f"{source} exceedance probabilities are not monotonically decreasing")


def _sensitivity_summary(cfg: dict) -> tuple[int, int, pd.DataFrame]:
    """Sample building damage and debris-link outcomes for explicit/full inputs."""
    cols = [f"p_exceed_{s}" for s in ("slight", "moderate", "extensive", "complete")]
    summaries = []
    for scenario, suffix in (("Explicit material crosswalk only", "_explicit"),
                             ("Full inventory with inference", "")):
        building_path = output_path(cfg, f"building_fragility{suffix}.parquet")
        debris_path = output_path(cfg, f"debris_fragility{suffix}.parquet")
        buildings = pd.read_parquet(building_path)
        debris = pd.read_parquet(debris_path)
        for frame, label in ((buildings, "building fragility"), (debris, "debris fragility")):
            _validate_curve_rows(frame.assign(link_id=frame.get("link_id", frame.get("building_id"))), label)
        building_draws, debris_draws = [], []
        for realization in range(int(cfg["mc_realizations"])):
            rng = np.random.default_rng(int(cfg["random_seed"]) + realization)
            building_state = _sample_state(rng, buildings[cols].to_numpy(dtype=float))
            building_draws.append(int(np.count_nonzero(building_state != "none")))
            combined = debris.groupby("link_id", sort=True)[cols].agg(
                lambda x: 1.0 - np.prod(1.0 - x.to_numpy(dtype=float)))
            debris_state = _sample_state(rng, combined.to_numpy(dtype=float))
            debris_draws.append(int(np.count_nonzero(debris_state != "none")))
        summaries.append({
            "Scenario": scenario, "Building fragility rows": len(buildings),
            "Debris candidate links": debris["link_id"].nunique(),
            "Damaged buildings p10": int(np.percentile(building_draws, 10)),
            "Damaged buildings p50": int(np.percentile(building_draws, 50)),
            "Damaged buildings p90": int(np.percentile(building_draws, 90)),
            "Debris-affected links p10": int(np.percentile(debris_draws, 10)),
            "Debris-affected links p50": int(np.percentile(debris_draws, 50)),
            "Debris-affected links p90": int(np.percentile(debris_draws, 90)),
        })
    return int(summaries[0]["Building fragility rows"]), int(summaries[1]["Building fragility rows"]), pd.DataFrame(summaries)


def _network_ids(path) -> set[str]:
    opener = gzip.open if str(path).endswith(".gz") else open
    ids: set[str] = set()
    with opener(path, "rb") as stream:
        for _, element in ET.iterparse(stream, events=("end",)):
            if element.tag.rsplit("}", 1)[-1] == "link":
                value = element.attrib.get("id")
                if value is not None:
                    ids.add(str(value))
                element.clear()
    return ids


def _source_states(cfg: dict, seed: int) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    products = {
        "bridge": output_path(cfg, "bridge_fragility_curves.parquet"),
        "debris": output_path(cfg, "debris_fragility.parquet"),
    }
    sampled: dict[str, np.ndarray] = {}
    for key, path in products.items():
        if not path.is_file():
            raise FileNotFoundError(f"Run Task {2 if key == 'bridge' else 3} first: {path}")
        frame = pd.read_parquet(path)
        _validate_curve_rows(frame, key)
        frame["link_id"] = frame["link_id"].astype(str)
        # Multiple damaged assets may map to a link. Their independent hazards
        # combine as 1 - product(1-p) for each exceedance state.
        cols = [f"p_exceed_{s}" for s in ("slight", "moderate", "extensive", "complete")]
        grouped = frame.groupby("link_id", sort=True)[cols].agg(
            lambda x: 1.0 - np.prod(1.0 - x.to_numpy(dtype=float)))
        sampled[key] = _sample_state(rng, grouped.to_numpy())
        sampled[f"{key}_ids"] = grouped.index.to_numpy(dtype=str)
    return sampled


def generate_realizations(cfg: dict) -> tuple[list[pd.DataFrame], pd.DataFrame]:
    links = load_metric_links(cfg)
    links["link_id"] = links["link_id"].astype(str)
    link_ids = links["link_id"].to_numpy(dtype=str)
    allowed = set(link_ids)
    network_path = input_path(cfg, "network")
    network_ids = _network_ids(network_path)
    if not network_ids:
        raise ValueError("No MATSim links found in the configured clipped network")
    if not allowed.issubset(network_ids):
        absent = sorted(allowed - network_ids)
        raise ValueError(f"Prepared link layer has IDs absent from MATSim network: {absent[:10]}")

    bridge_file = output_path(cfg, "bridge_fragility_curves.parquet")
    debris_file = output_path(cfg, "debris_fragility.parquet")
    liq_file = output_path(cfg, "liquefaction_overlay.parquet")
    for path in (bridge_file, debris_file, liq_file):
        if not path.is_file():
            raise FileNotFoundError(f"Run Tasks 2–4 first; missing {path}")

    n = int(cfg["mc_realizations"])
    seed = int(cfg["random_seed"])
    realization_frames: list[pd.DataFrame] = []
    # Each realization uses a derived independent seed while remaining stable
    # across runs and independent of the ordering of unrelated output rows.
    for realization in range(n):
        rng = np.random.default_rng(seed + realization)
        states = pd.DataFrame({"link_id": link_ids})
        for key, path in (("bridge", bridge_file), ("debris", debris_file)):
            fr = pd.read_parquet(path)
            fr["link_id"] = fr["link_id"].astype(str)
            _validate_curve_rows(fr, key)
            cols = [f"p_exceed_{s}" for s in ("slight", "moderate", "extensive", "complete")]
            combined = fr.groupby("link_id", sort=True)[cols].agg(
                lambda x: 1.0 - np.prod(1.0 - x.to_numpy(dtype=float)))
            draw = _sample_state(rng, combined.to_numpy())
            states = states.merge(pd.DataFrame({"link_id": combined.index, key: draw}),
                                  how="left", on="link_id")
        liq = pd.read_parquet(liq_file)
        if "link_id" not in liq:
            raise ValueError("Liquefaction overlay is missing link_id")
        liq["link_id"] = liq["link_id"].astype(str)
        liq_state = (liq.groupby("link_id")["damage_state"].agg(
            lambda x: max(x.astype(str), key=lambda s: SEVERITY.get(s, 0)))
                     .rename("liquefaction"))
        states = states.merge(liq_state, how="left", on="link_id")
        states = states.fillna({"bridge": "none", "debris": "none", "liquefaction": "none"})

        all_states = states[["bridge", "debris", "liquefaction"]].to_numpy(dtype=object)
        severity = np.vectorize(lambda s: SEVERITY.get(s, 0))(all_states)
        final_ix = severity.max(axis=1)
        final = np.asarray(STATES, dtype=object)[final_ix]
        factors = np.asarray([FACTORS[s] for s in final], dtype=float)
        # CSV contract uses blank numeric modifiers on effectively closed links.
        out = pd.DataFrame({
            "link_id": link_ids,
            "damage_state": np.where(final == "slight", "minor",
                              np.where(np.isin(final, ["extensive", "complete"]), "severe", final)),
            "freespeed_factor": factors[:, 1],
            "capacity_factor": factors[:, 0],
            "closed": factors[:, 2].astype(bool),
        })
        out = out.loc[out["damage_state"].ne("none")].copy()
        realization_frames.append(out)
    return realization_frames, links


def main() -> None:
    cfg = load_config()
    frames, links = generate_realizations(cfg)
    links = links[["link_id", "length_matsim", "lanes", "geometry"]].copy()
    ranking = []
    for i, frame in enumerate(frames):
        metrics = frame.merge(links.drop(columns="geometry"), on="link_id", how="left")
        capacity = metrics["capacity_factor"].fillna(0.0).to_numpy()
        lane_km_loss = float(np.sum(metrics["length_matsim"] * metrics["lanes"] * (1.0 - capacity)) / 1000)
        ranking.append((i, lane_km_loss))
    ranking.sort(key=lambda item: (item[1], item[0]))
    order = [i for i, _ in ranking]
    percentiles = cfg.get("export_percentiles", [10, 50, 90])
    chosen: dict[int, tuple[int, float]] = {}
    for pct in percentiles:
        rank = int(round((float(pct) / 100) * (len(order) - 1)))
        chosen[int(pct)] = (order[rank], ranking[rank][1])
        path = report_path(cfg, f"sf_damage_hayward_m7_p{int(pct)}.csv")
        frames[order[rank]].sort_values("link_id").to_csv(path, index=False)

    # Compact diagnostics and an impact map for the representative median.
    median_ix, _ = chosen.get(50, chosen[sorted(chosen)[len(chosen) // 2]])
    median = frames[median_ix]
    import geopandas as gpd
    import matplotlib.pyplot as plt
    impact = links.merge(median, on="link_id", how="inner")
    report_lines = [
        "# HayWired M7.0 roadway damage ensemble", "",
        f"Generated with {len(frames)} realizations and seed {int(cfg['random_seed'])}.",
        "Percentiles rank realizations by lane-kilometers of capacity loss.", "",
        "| Percentile | Realization index | Lane-km capacity loss | Damaged links | Closed links |",
        "|---:|---:|---:|---:|---:|",
    ]
    for pct, (idx, loss) in sorted(chosen.items()):
        frame = frames[idx]
        report_lines.append(f"| {pct} | {idx} | {loss:.2f} | {len(frame):,} | {int(frame['closed'].sum()):,} |")
    report_lines += ["", "## Damage state counts (median realization)", ""]
    report_lines += [f"- {state}: {int((median['damage_state'] == state).sum()):,}"
                     for state in ("minor", "moderate", "extensive", "severe", "complete")]
    report_lines += ["", "## Notes", "",
                     "Damage factors are translation values for the MATSim CSV contract. "
                     "Closed links have blank factors and use the converter's effective-closure semantics.",
                     "Bridge and debris component exceedance probabilities combine independently by link; "
                     "the exported link state is the most severe sampled component state.", ""]
    _, _, sensitivity = _sensitivity_summary(cfg)
    report_lines += ["## Building and debris coverage sensitivity", "",
                     "Counts below are p10/p50/p90 across the same 30 seeded Monte Carlo realizations. "
                     "Building damage counts sample the building fragility rows; debris link counts sample "
                     "the corresponding debris exceedance curves.", "",
                     "| Scenario | Buildings modeled | Debris candidate links | Damaged buildings p10 / p50 / p90 | Debris-affected links p10 / p50 / p90 |",
                     "|---|---:|---:|---:|---:|"]
    for row in sensitivity.itertuples(index=False):
        report_lines.append(
            f"| {row[0]} | {row[1]:,} | {row[2]:,} | "
            f"{row[3]:,} / {row[4]:,} / {row[5]:,} | {row[6]:,} / {row[7]:,} / {row[8]:,} |"
        )
    report_lines += ["",
                     "The direct-code baseline contains only footprints whose original assessor construction "
                     "value maps through the defined material crosswalk. Opaque and blank values are handled "
                     "by the deterministic inference tree in the full-inventory scenario.", ""]
    report_path(cfg, "damage_summary_report.md").write_text("\n".join(report_lines), encoding="utf-8")
    fig, ax = plt.subplots(figsize=(10, 10))
    links.plot(ax=ax, color="#d7dce2", linewidth=0.25)
    if not impact.empty:
        impact.plot(ax=ax, column="damage_state", categorical=True, legend=True,
                    linewidth=1.2, cmap="YlOrRd")
    ax.set_title("San Francisco roadway damage – median realization")
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(report_path(cfg, "sf_damage_hayward_m7_map.png"), dpi=180)
    plt.close(fig)
    print(f"Wrote {len(chosen)} damage CSVs, report, and map under {cfg['paths']['outputs_dir']}")


if __name__ == "__main__":
    main()
