"""Generate web/data/pune.json.gz from the Geofabrik Western Zone OSM PBF.

Offline build tool only. Install osmium==4.4.0 separately. See web/data/README.md.
"""

import gzip
import json
from pathlib import Path
import sys

import osmium

# West, south, east, north. Locations in the file are [longitude, latitude].
BOUNDS = (73.81, 18.475, 73.97, 18.605)
SPEED = dict(
    motorway=45,
    trunk=35,
    primary=28,
    secondary=24,
    tertiary=21,
    unclassified=17,
    residential=14,
    living_street=8,
    service=10,
)
PUBLIC = dict(
    railway={"station", "halt"},
    amenity={
        "hospital",
        "university",
        "college",
        "bus_station",
        "library",
        "townhall",
        "cinema",
        "fuel",
        "theatre",
        "marketplace",
        "charging_station",
    },
    tourism={"museum", "attraction", "hotel"},
    leisure={"park", "stadium"},
    shop={"mall", "supermarket"},
    aeroway={"terminal", "aerodrome"},
    historic={"fort", "monument", "palace"},
    place={"suburb", "neighbourhood", "quarter"},
)


def inside(p):
    return (
        p.valid()
        and BOUNDS[0] <= p.lon <= BOUNDS[2]
        and BOUNDS[1] <= p.lat <= BOUNDS[3]
    )


def access(tags):
    for key in ("motorcar", "motor_vehicle", "vehicle", "access"):
        if key in tags:
            return tags[key] in {"yes", "permissive", "designated"}
    return True


def position(p):
    return [round(p.lon, 5), round(p.lat, 5)]


def build(source):
    nodes, names, coords, roads, places, rules = {}, {"": 0}, [], [], [], []
    way_ids, barriers = {}, set()
    stream = osmium.FileProcessor(source).with_locations("sparse_mem_array")
    stream.with_filter(
        osmium.filter.KeyFilter("highway", "barrier", "restriction", *PUBLIC)
    )
    for obj in stream:
        tags = obj.tags
        if obj.is_relation():
            rule = tags.get("restriction:motorcar") or tags.get("restriction", "")
            if rule.startswith(("only_", "no_")) and "motorcar" not in tags.get(
                "except", ""
            ):
                parts = {
                    m.role: m.ref
                    for m in obj.members
                    if m.type == ("n" if m.role == "via" else "w")
                }
                if (
                    parts.get("from") in way_ids
                    and parts.get("to") in way_ids
                    and parts.get("via") in nodes
                ):
                    rules.append(
                        [
                            nodes[parts["via"]],
                            way_ids[parts["from"]],
                            way_ids[parts["to"]],
                            rule.startswith("only_"),
                        ]
                    )
            continue
        if obj.is_node():
            if not inside(obj.location):
                continue
            if "barrier" in tags and (
                not access(tags)
                or tags["barrier"]
                in {
                    "bollard",
                    "block",
                    "fence",
                    "wall",
                    "bus_trap",
                    "cycle_barrier",
                    "jersey_barrier",
                    "lift_gate",
                    "gate",
                }
            ):
                barriers.add(obj.id)
            point = position(obj.location)
        else:
            if not len(obj.nodes) or not inside(obj.nodes[0].location):
                continue
            if any(not inside(n.location) for n in obj.nodes):
                continue
            point = position(obj.nodes[len(obj.nodes) // 2].location)
        name = tags.get("name:en") or tags.get("name", "")
        if name and (
            any(tags.get(key) in kinds for key, kinds in PUBLIC.items())
            or (
                "addr:street" in tags
                and ("shop" in tags or "amenity" in tags)
                and access(tags)
            )
        ):
            address = " ".join(
                filter(
                    None,
                    [
                        tags.get("addr:housenumber"),
                        tags.get("addr:street"),
                        tags.get("addr:suburb"),
                    ],
                )
            )
            places.append([name, address, *point])
        if obj.is_node() or "highway" not in tags or len(obj.nodes) < 2:
            continue
        kind = tags["highway"].removesuffix("_link")
        if (
            kind not in SPEED
            or not access(tags)
            or tags.get("area") == "yes"
            or tags.get("service")
            in {"driveway", "parking_aisle", "emergency_access", "drive-through"}
        ):
            continue
        if any(n.ref in barriers for n in obj.nodes):
            # Do not route through gates or blocked access points.
            continue
        one = tags.get(
            "oneway",
            "yes"
            if tags.get("junction") == "roundabout" or kind == "motorway"
            else "no",
        )
        speed = SPEED[kind]
        if tags.get("maxspeed", "").isdigit():
            speed = min(speed, max(1, int(tags["maxspeed"])))
        path = []
        for n in obj.nodes:
            if n.ref not in nodes:
                nodes[n.ref] = len(coords)
                coords.append(position(n.location))
            if not path or path[-1] != nodes[n.ref]:
                path.append(nodes[n.ref])
        if len(path) < 2:
            continue
        if one == "-1":
            path.reverse()
        way_ids[obj.id] = len(roads)
        # Negative speeds encode a one-way road in path order.
        roads.append(
            [
                names.setdefault(name, len(names)),
                -speed if one in {"yes", "true", "1", "-1"} else speed,
                *path,
            ]
        )
    # Avoid snapping endpoints to disconnected parking lanes or one-way islands.
    forward, backward = {}, {}
    for _, speed, *path in roads:
        for a, b in zip(path, path[1:]):
            forward.setdefault(a, []).append(b)
            backward.setdefault(b, []).append(a)
            if speed > 0:
                forward.setdefault(b, []).append(a)
                backward.setdefault(a, []).append(b)

    def reachable(edges):
        pending = [max(forward, key=lambda i: len(forward[i]))]
        visited = set(pending)
        while pending:
            for i in edges.get(pending.pop(), []):
                if i not in visited:
                    visited.add(i)
                    pending.append(i)
        return visited

    connected = reachable(forward) & reachable(backward)
    if len(connected) < len(coords) / 2:
        raise ValueError(
            "Check the connected road network before publishing this extract"
        )
    isolated = sorted(set(range(len(coords))) - connected)
    return dict(
        bounds=BOUNDS,
        names=list(names),
        coords=coords,
        roads=roads,
        places=places,
        rules=rules,
        isolated=isolated,
    )


if __name__ == "__main__":
    graph = build(sys.argv[1])
    output = Path(__file__).resolve().parents[1] / "web/data/pune.json.gz"
    print({k: len(v) for k, v in graph.items()})
    output.write_bytes(
        gzip.compress(
            json.dumps(graph, ensure_ascii=False, separators=(",", ":")).encode(),
            mtime=0,
        )
    )
