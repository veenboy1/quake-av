import gzip
import xml.etree.ElementTree as ET
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
from pyproj import CRS
from scipy.spatial import cKDTree
from shapely.geometry import Point

# --- Configuration ---
ALLOW_EXTRAZONAL_TRIPS = True  # False = intra-SF only; True = snap external trips to SF border cordon links
BUFFER_METERS = 300.0          # Preserves Bay Bridge & Golden Gate toll plaza approaches

RAW_DIR = Path("data") / "raw" / "matsim"
SF_BOUNDARY_PATH = RAW_DIR / "sf_boundary.geojson"
BAY_NET_IN = RAW_DIR / "san_francisco_network.xml.gz"
BAY_PLANS_IN = RAW_DIR / "san_francisco_population.xml.gz"
SF_NET_OUT = RAW_DIR / "sf_network.xml.gz"
SF_PLANS_OUT = RAW_DIR / "sf_plans.xml.gz"


def detect_network_crs(root: ET.Element) -> str:
    """Read CRS from MATSim network attributes, or infer from SF/Bay Area coordinate bounds."""
    for attr in root.findall(".//attribute"):
        if attr.attrib.get("name") == "coordinateReferenceSystem" and attr.text:
            text = attr.text.strip()
            if text.upper().startswith("EPSG:"):
                return text.upper()

    # Fallback: infer from sample node coordinates
    sample_nodes = root.findall(".//node")[:500]
    xs = [float(n.attrib["x"]) for n in sample_nodes]
    ys = [float(n.attrib["y"]) for n in sample_nodes]
    mx, my = float(np.median(xs)), float(np.median(ys))

    if -130 < mx < -115 and 32 < my < 43:
        return "EPSG:4326"
    if -400000 < mx < 0 and -200000 < my < 200000:
        return "EPSG:3310"  # NAD83 / California Albers (meters)
    if 450000 < mx < 700000 and 4050000 < my < 4300000:
        return "EPSG:26910"  # NAD83 / UTM Zone 10N (meters)
    if 5800000 < mx < 6300000 and 1900000 < my < 2350000:
        return "EPSG:2227"  # NAD83 / California Zone 3 (US feet)
    raise ValueError(f"Could not infer CRS from median node coordinates ({mx}, {my}).")


def load_sf_polygon(target_crs: str):
    sf_gdf = gpd.read_file(SF_BOUNDARY_PATH)
    minx, miny, _, _ = sf_gdf.total_bounds
    # Guard against GeoJSON files saved in EPSG:26910 without CRS metadata
    if 500000 < minx < 600000 and 4100000 < miny < 4200000:
        sf_gdf = sf_gdf.set_crs("EPSG:26910", allow_override=True)
    elif -124 < minx < -121 and 36 < miny < 39:
        sf_gdf = sf_gdf.set_crs("EPSG:4326", allow_override=True)

    sf_reproj = sf_gdf.to_crs(target_crs)
    sf_strict = sf_reproj.geometry.unary_union

    # Scale buffer distance to match target CRS units (meters vs. US feet vs. degrees)
    unit = CRS.from_user_input(target_crs).axis_info[0].unit_name.lower()
    if "foot" in unit:
        buffer_dist = BUFFER_METERS * 3.28084
    elif "degree" in unit:
        buffer_dist = BUFFER_METERS / 111000.0
    else:
        buffer_dist = BUFFER_METERS

    return sf_strict, sf_strict.buffer(buffer_dist)


def clip_network():
    print("Parsing Bay Area MATSim network...")
    with gzip.open(BAY_NET_IN, "rt", encoding="utf-8") as f:
        tree = ET.parse(f)
    root = tree.getroot()

    net_crs = detect_network_crs(root)
    print(f"Detected MATSim network CRS: {net_crs}")
    sf_strict, sf_buffered = load_sf_polygon(net_crs)

    nodes_el = root.find("nodes")
    links_el = root.find("links")

    node_coords = {}
    node_in_sf = {}
    for node in nodes_el.findall("node"):
        nid = node.attrib["id"]
        x, y = float(node.attrib["x"]), float(node.attrib["y"])
        node_coords[nid] = (x, y)
        node_in_sf[nid] = sf_buffered.contains(Point(x, y))

    inside_count = sum(node_in_sf.values())
    print(f"Nodes inside buffered SF boundary: {inside_count} / {len(node_coords)}")
    if inside_count == 0:
        raise RuntimeError(
            f"0 nodes fell inside SF boundary in {net_crs}. "
            f"SF bounds: {sf_buffered.bounds}"
        )

    candidate_links = []
    G_car = nx.DiGraph()
    for link in links_el.findall("link"):
        u, v = link.attrib["from"], link.attrib["to"]
        if node_in_sf.get(u, False) or node_in_sf.get(v, False):
            candidate_links.append(link)
            modes = set(link.attrib.get("modes", "car").split(","))
            if "car" in modes:
                G_car.add_edge(u, v)

    print(f"Candidate links: {len(candidate_links)} | Car edges: {G_car.number_of_edges()}")
    largest_scc = max(nx.strongly_connected_components(G_car), key=len)

    kept_links = []
    kept_node_ids = set()
    link_midpoints = []
    link_ids = []
    cordon_midpoints = []
    cordon_link_ids = []

    for link in candidate_links:
        u, v = link.attrib["from"], link.attrib["to"]
        if u in largest_scc and v in largest_scc:
            kept_links.append(link)
            kept_node_ids.update([u, v])
            ux, uy = node_coords[u]
            vx, vy = node_coords[v]
            mx, my = (ux + vx) / 2.0, (uy + vy) / 2.0
            link_midpoints.append((mx, my))
            link_ids.append(link.attrib["id"])
            if not (node_in_sf[u] and node_in_sf[v]):
                cordon_midpoints.append((mx, my))
                cordon_link_ids.append(link.attrib["id"])

    for node in list(nodes_el):
        if node.attrib["id"] not in kept_node_ids:
            nodes_el.remove(node)
    for link in list(links_el):
        links_el.remove(link)
    for link in kept_links:
        links_el.append(link)

    xml_bytes = ET.tostring(root, encoding="utf-8")
    header = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<!DOCTYPE network SYSTEM "http://www.matsim.org/files/dtd/network_v2.dtd">\n'
    )
    with gzip.open(SF_NET_OUT, "wb") as f:
        f.write(header + xml_bytes)

    print(f"Saved {SF_NET_OUT}: {len(kept_node_ids)} nodes, {len(kept_links)} links.")
    return (
        sf_strict,
        cKDTree(np.array(link_midpoints)),
        link_ids,
        cKDTree(np.array(cordon_midpoints or link_midpoints)),
        cordon_link_ids or link_ids,
    )


def clip_plans(sf_poly_strict, all_tree, all_ids, cordon_tree, cordon_ids):
    print("Streaming Bay Area MATSim plans...")
    kept_persons = 0

    with gzip.open(SF_PLANS_OUT, "wb") as out_f:
        out_f.write(
            b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<!DOCTYPE population SYSTEM "http://www.matsim.org/files/dtd/population_v6.dtd">\n'
            b"<population>\n"
        )
        with gzip.open(BAY_PLANS_IN, "rt", encoding="utf-8") as in_f:
            context = ET.iterparse(in_f, events=("end",))
            for _, elem in context:
                if elem.tag == "person":
                    plan = elem.find("plan[@selected='yes']") or elem.find("plan")
                    if plan is not None:
                        acts = plan.findall("activity")
                        inside_flags = [
                            sf_poly_strict.contains(Point(float(a.attrib["x"]), float(a.attrib["y"])))
                            for a in acts
                            if "x" in a.attrib and "y" in a.attrib
                        ]
                        keep = (
                            (len(inside_flags) > 0 and all(inside_flags))
                            if not ALLOW_EXTRAZONAL_TRIPS
                            else any(inside_flags)
                        )
                        if keep:
                            for act in acts:
                                if "x" not in act.attrib:
                                    continue
                                pt = (float(act.attrib["x"]), float(act.attrib["y"]))
                                if sf_poly_strict.contains(Point(*pt)):
                                    _, idx = all_tree.query(pt)
                                    act.attrib["link"] = all_ids[idx]
                                else:
                                    _, idx = cordon_tree.query(pt)
                                    cordon_xy = cordon_tree.data[idx]
                                    act.attrib["x"] = f"{cordon_xy[0]:.2f}"
                                    act.attrib["y"] = f"{cordon_xy[1]:.2f}"
                                    act.attrib["link"] = cordon_ids[idx]

                            for leg in plan.findall("leg"):
                                route = leg.find("route")
                                if route is not None:
                                    leg.remove(route)

                            out_f.write(ET.tostring(elem, encoding="utf-8") + b"\n")
                            kept_persons += 1
                    elem.clear()

        out_f.write(b"</population>\n")
    print(f"Saved {SF_PLANS_OUT}: {kept_persons} agents kept (allow_extrazonal_trips={ALLOW_EXTRAZONAL_TRIPS}).")


if __name__ == "__main__":
    sf_strict, all_tree, all_ids, cordon_tree, cordon_ids = clip_network()
    clip_plans(sf_strict, all_tree, all_ids, cordon_tree, cordon_ids)