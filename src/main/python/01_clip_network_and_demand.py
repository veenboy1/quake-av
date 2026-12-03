"""Task 1: Prepare the supplied clipped MATSim network for spatial analysis.

MATSim XML coordinates carry no CRS tag. The supplied clipped network is in
EPSG:2227 (NAD83 / California zone 3, US survey feet). Every link is built in
that CRS and explicitly reprojected to the metric analysis CRS before export.
"""
import gzip
import xml.etree.ElementTree as ET

import geopandas as gpd
from shapely.geometry import LineString

from seismic_common import load_config, output_path, require_inputs, require_metric_crs


def load_network_links(path, source_crs: str, metric_crs: str) -> gpd.GeoDataFrame:
    """Read MATSim node/link XML and return links in the configured metric CRS."""
    nodes: dict[str, tuple[float, float]] = {}
    rows = []
    with gzip.open(path, "rb") as stream:
        for _event, elem in ET.iterparse(stream, events=("end",)):
            if elem.tag == "node":
                nodes[elem.attrib["id"]] = (float(elem.attrib["x"]),
                                             float(elem.attrib["y"]))
                elem.clear()
            elif elem.tag == "link":
                from_id, to_id = elem.attrib["from"], elem.attrib["to"]
                if from_id not in nodes or to_id not in nodes:
                    raise ValueError(f"Link {elem.attrib.get('id')} references a missing node")
                link_attributes = {
                    child.attrib["name"]: (child.text or "").strip()
                    for child in elem.findall("./attributes/attribute")
                    if child.attrib.get("name")
                }
                rows.append({
                    "link_id": str(elem.attrib["id"]),
                    "from_node": from_id,
                    "to_node": to_id,
                    "length_matsim": float(elem.attrib.get("length", "nan")),
                    "freespeed": float(elem.attrib.get("freespeed", "nan")),
                    "capacity": float(elem.attrib.get("capacity", "nan")),
                    "lanes": float(elem.attrib.get("permlanes", "1")),
                    "modes": elem.attrib.get("modes", ""),
                    "road_class": link_attributes.get("osm:way:highway", ""),
                    "road_name": link_attributes.get("osm:way:name", ""),
                    "geometry": LineString((nodes[from_id], nodes[to_id])),
                })
                elem.clear()
    if not rows:
        raise ValueError(f"No MATSim links found in {path}")
    links = gpd.GeoDataFrame(rows, geometry="geometry", crs=source_crs)
    # Coordinates in sf_network.xml.gz are US survey feet; all subsequent
    # distance, buffer, width, and nearest-link calculations use meters.
    links = links.to_crs(metric_crs)
    return links


def main() -> None:
    cfg = load_config()
    paths = require_inputs(cfg, "network", "population", "boundary")
    links = load_network_links(paths["network"], cfg["network_source_crs"],
                               cfg["crs_metric"])
    require_metric_crs(links, cfg, "MATSim links")
    destination = output_path(cfg, "sf_links.gpkg")
    links.to_file(destination, layer="links", driver="GPKG", index=False)
    print(f"Wrote {len(links):,} links in {cfg['crs_metric']} to {destination}")
    print("The supplied sf_network.xml.gz and sf_plans.xml.gz are already clipped; "
          "network clipping and demand pruning are not repeated by this stage.")


if __name__ == "__main__":
    main()
