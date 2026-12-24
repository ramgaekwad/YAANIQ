# Pune demo road and place data

© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). The
derived database [pune.json.gz](pune.json.gz) is available under the
[Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
The repository's code licence does not replace this data licence.

The source is Geofabrik's [India Western Zone](https://download.geofabrik.de/asia/india/western-zone.html)
extract dated 2026-12-23. Rebuild from the downloaded file at the repository
root in a separate development environment.

```sh
python3 -m pip install osmium==4.4.0
python3 tools/build_pune.py western-zone-261223.osm.pbf
```

The generator clips to part of Pune (73.81–73.97 E, 18.475–18.605 N).
It selects named streets, public places and selected business addresses,
rounds coordinates to five decimals and removes blocked or restricted ways.
An address or road can be missing. A street match uses a representative point.
Reverse lookup returns the closest mapped place within 60 metres or a named
road within 350 metres. No household address directory is provided.

Coordinates are longitude then latitude. Each road contains a name index,
a model speed in km/h and ordered coordinate indexes. Negative speeds encode
one-way travel. Rules represent selected via-node restrictions. Isolated
vertices are excluded when choosing endpoints. Search and routing use this
local file without sending queries or positions to a geocoder or routing API.

Routes are illustrative. The model uses static speeds, lacks live traffic,
temporary closures, complete barrier and turn data, and snaps endpoints to
nearby road vertices up to 600 metres away. It excludes any unmodelled
first or last stretch. Do not use these routes for live navigation.
