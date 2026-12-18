"""Summarize footprint-to-assessor coverage and required attribute completeness."""
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BUILDINGS = ROOT / "data/processed/sf_building_footprints.gpkg"
PARCELS = ROOT / "data/processed/sf_assessor_parcels.csv"
REPORT = ROOT / "docs/building-parcel-qa.md"
ATTRS = {
    "year built": "Year Property Built",
    "stories": "Number of Stories",
    "construction type": "Construction Type",
    "use definition": "Use Definition",
}


def normalized_key(values: pd.Series) -> pd.Series:
    return (values.astype("string").str.strip().str.upper()
            .str.replace(r"^SF", "", regex=True)
            .str.replace(r"\.0$", "", regex=True).str.zfill(7))


def main() -> None:
    buildings = gpd.read_file(BUILDINGS, layer="buildings", columns=["mblr", "parcel_key", "height_m"])
    parcels = pd.read_csv(PARCELS, dtype="string", low_memory=False)
    buildings["join_key"] = normalized_key(buildings["mblr"])
    parcels["join_key"] = normalized_key(parcels["parcel_key"])
    parcels = parcels.drop_duplicates("join_key", keep="first").set_index("join_key")
    matched = buildings["join_key"].isin(parcels.index)
    lines = ["# Building and assessor join QA", "",
             "Generated from the prepared local footprint and assessor files.",
             "The coverage denominator is building footprints (not parcels).", "",
             f"- Building footprints: **{len(buildings):,}**",
             f"- Footprints with a parcel key: **{buildings['join_key'].notna().sum():,}** "
             f"({buildings['join_key'].notna().mean():.1%})",
             f"- Footprints matched to assessor roll: **{matched.sum():,}** "
             f"({matched.mean():.1%})",
             f"- Unique assessor parcel keys: **{len(parcels):,}**", "",
             "| Attribute | Nonmissing, all footprints | Nonmissing, matched footprints |",
             "|---|---:|---:|"]
    for label, field in ATTRS.items():
        values = buildings["join_key"].map(parcels[field])
        nonempty = values.notna() & values.astype("string").str.strip().ne("")
        denom = max(int(matched.sum()), 1)
        lines.append(f"| {label} | {nonempty.sum():,} ({nonempty.mean():.1%}) | "
                     f"{(nonempty & matched).sum():,} ({(nonempty & matched).sum()/denom:.1%}) |")
    valid_height = pd.to_numeric(buildings["height_m"], errors="coerce").gt(0)
    lines += ["", f"- Footprints with positive usable median height: **{valid_height.sum():,}** "
              f"({valid_height.mean():.1%})",
              f"- Footprints without positive usable median height: **{(~valid_height).sum():,}** "
              f"({(~valid_height).mean():.1%})", "",
              "## Source vintage caveat", "",
              "The prepared assessor CSV does not retain the source export metadata or a "
              "fiscal-year field. Confirm the original DataSF export vintage before "
              "treating the roll as a specific assessment year.", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
