"""
Python file to clip the previous SF bay area matsim network to the 
extents of the City of San Francisco. 
"""

import gzip
import xml.etree.ElementTree as ET
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Point

# --- Configuration ---
ALLOW_EXTRAZONAL_TRIPS = True  # False = intra-SF trips only; True = snap external trips to SF border cordon links
NETWORK_CRS = "EPSG:26910"     # eqasim-california uses NAD83 / UTM Zone 10N (meters)
BUFFER_METERS = 300.0          # Preserves Bay Bridge & Golden Gate toll plaza approaches

RAW_DIR = Path("data") / "raw" / "matsim"
COUNTIES_PATH = RAW_DIR / "bay_area_counties.geojson"
SF_BOUNDARY_OUT = RAW_DIR / "sf_boundary.geojson"
BAY_NET_IN = RAW_DIR / "bay_area_network.xml.gz"
BAY_PLANS_IN = RAW_DIR / "bay_area_plans.xml.gz"
SF_NET_OUT = RAW_DIR / "sf_network.xml.gz"
SF_PLANS_OUT = RAW_DIR / "sf_plans.xml.gz"


def extract_sf_boundary() -> gpd.GeoDataFrame:
    counties = gpd.read_file(COUNTIES_PATH)
    name_col = next(c for c in counties.columns if "county" in c.lower() or "name" in c.lower())
    sf = counties[counties[name_col].str.contains("San Francisco", case=False, na=False)].copy()
    sf = sf.to_crs(NETWORK_CRS)
    # Dissolve into a single polygon and exclude Farallon Islands (x < 535000)
    sf = sf.explode(index_parts=False)
    sf = sf[sf.geometry.centroid.x > 535000].dissolve()
    sf.to_file(SF_BOUNDARY_OUT, driver="GeoJSON")
    return sf


def clip_network(sf_poly_buffered):
    print("Parsing Bay Area MATSim network...")
    with gzip.open(BAY_NET_IN, "rt", encoding="utf-8") as f:
        tree = ET.parse(f)
    root = tree.getroot()

    nodes_el = root.find("nodes")
    links_el = root.find("links")

    node_coords = {}
    node_in_sf = {}
    for node in nodes_el.findall("node"):
        nid = node.attrib["id"]
        x, y = float(node.attrib["x"]), float(node.attrib["y"])
        node_coords[nid] = (x, y)
        node_in_sf[nid] = sf_poly_buffered.contains(Point(x, y))

    candidate_links = []
    G_car = nx.DiGraph()
    for link in links_el.findall("link"):
        u, v = link.attrib["from"], link.attrib["to"]
        if node_in_sf.get(u, False) or node_in_sf.get(v, False):
            candidate_links.append(link)
            modes = set(link.attrib.get("modes", "car").split(","))
            if "car" in modes:
                G_car.add_edge(u, v)

    # Keep only the largest strongly connected component so MATSim routing never hits dead ends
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
    sf_gdf = extract_sf_boundary()
    sf_strict = sf_gdf.geometry.iloc[0]
    sf_buffered = sf_strict.buffer(BUFFER_METERS)
    all_tree, all_ids, cordon_tree, cordon_ids = clip_network(sf_buffered)
    clip_plans(sf_strict, all_tree, all_ids, cordon_tree, cordon_ids)