"""Shared validation, configuration, and geospatial helpers for SF pipeline."""
from __future__ import annotations

from pathlib import Path
import yaml


ROOT = Path(__file__).resolve().parents[3]


def load_config() -> dict:
    path = ROOT / "config.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Configuration not found: {path}")
    with path.open(encoding="utf-8") as stream:
        cfg = yaml.safe_load(stream)
    required = ("study_area", "crs_metric", "allow_extrazonal_trips",
                "mc_realizations", "random_seed", "paths")
    missing = [key for key in required if key not in cfg]
    if missing:
        raise ValueError(f"Missing config keys: {', '.join(missing)}")
    return cfg


def input_path(cfg: dict, key: str) -> Path:
    return ROOT / cfg["paths"][key]


def require_inputs(cfg: dict, *keys: str) -> dict[str, Path]:
    paths = {key: input_path(cfg, key) for key in keys}
    missing = [f"{key}: {path}" for key, path in paths.items() if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "Required source data is missing; no estimates were generated:\n  " +
            "\n  ".join(missing) +
            "\nPlace authoritative source files at the configured paths in config.yaml."
        )
    return paths


def output_path(cfg: dict, *parts: str) -> Path:
    base = ROOT / cfg["paths"]["processed_dir"]
    base.mkdir(parents=True, exist_ok=True)
    return base.joinpath(*parts)


def report_path(cfg: dict, *parts: str) -> Path:
    base = ROOT / cfg["paths"]["outputs_dir"]
    base.mkdir(parents=True, exist_ok=True)
    return base.joinpath(*parts)


def require_metric_crs(frame, cfg: dict, label: str = "GeoDataFrame"):
    """Reject spatial inputs that were not prepared in the configured metric CRS."""
    expected = cfg["crs_metric"]
    if frame.crs is None:
        raise ValueError(f"{label} has no CRS metadata; expected {expected}")
    if frame.crs.to_string().upper() != expected.upper():
        raise ValueError(
            f"{label} CRS is {frame.crs}; expected {expected}. "
            "Reproject explicitly with to_crs() before metric operations."
        )
    return frame


def load_metric_links(cfg: dict):
    """Load Task 1's link layer and fail unless it is in the metric analysis CRS."""
    import geopandas as gpd

    path = input_path(cfg, "links")
    if not path.is_file():
        raise FileNotFoundError(
            f"Metric MATSim links are missing: {path}. Run Task 1 first."
        )
    links = gpd.read_file(path, layer="links")
    return require_metric_crs(links, cfg, "sf_links.gpkg")
