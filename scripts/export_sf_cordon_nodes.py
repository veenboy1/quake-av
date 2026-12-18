"""Export network endpoints that lie at the county boundary from prepared layers."""
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
LINKS = ROOT / "data/processed/sf_links.gpkg"
BOUNDARY = ROOT / "data/processed/sf_boundary.gpkg"
OUTPUT = ROOT / "data/processed/sf_cordon_nodes.geojson"


def main() -> None:
    links = gpd.read_file(LINKS, layer="links")
    boundary = gpd.read_file(BOUNDARY, layer="sf_boundary").to_crs(links.crs)
    edge = boundary.geometry.union_all().boundary
    nodes = {}
    for row in links.loc[links.geometry.intersects(edge)].itertuples():
        for node_id, coordinate in ((row.from_node, row.geometry.coords[0]),
                                    (row.to_node, row.geometry.coords[-1])):
            point = Point(coordinate)
            if edge.distance(point) <= 1.0:
                nodes[str(node_id)] = point
    if not nodes:
        raise ValueError("No supplied link endpoints fall on the county boundary")
    result = gpd.GeoDataFrame({"node_id": list(nodes), "geometry": list(nodes.values())},
                              geometry="geometry", crs=links.crs)
    result.to_file(OUTPUT, driver="GeoJSON", index=False)
    print(f"Wrote {len(result):,} derived cordon nodes to {OUTPUT}")


if __name__ == "__main__":
    main()
