"""Read a change file (.osc.gz) into rows.

A change file is XML in three kinds of block: <create>, <modify> and <delete>. Each block lists nodes,
ways and relations in their full new form, not just what changed:

    <modify>
      <node id="366469100" version="7" timestamp="2026-12-13T15:39:12Z" lat="10.77" lon="106.66">
        <tag k="highway" v="crossing"/>
      </node>
      <way id="9975059" version="68" timestamp="2026-12-13T13:31:58Z">
        <nd ref="439516591"/> ...
      </way>
    </modify>

Geofabrik makes these files with `osmium derive-changes`, by comparing two copies of Vietnam. So:

- <create> and <modify> both mean "this version is new in the copy". osmium picks <create> for version 1
  and <modify> for any later version, whether or not the object was in the copy before.
- <delete> means "no longer in the copy". The object may still exist but have left Vietnam. It keeps
  the version and edit time it had in the older copy, and loses its tags and position.
"""

import gzip
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

ACTIONS = {"create", "modify", "delete"}
KINDS = {"node", "way", "relation"}


def _time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def read(path: Path) -> dict[str, list[dict]]:
    """Return {"node": [...], "way": [...], "relation": [...]}, one dict per object.

    Every row has action, id, version, changed_at and tags. Nodes add lat and lon, ways add refs (the
    node ids in order), relations add members (type, ref, role).
    """
    rows: dict[str, list[dict]] = {kind: [] for kind in KINDS}
    action = None
    tags: dict[str, str] = {}
    refs: list[int] = []
    members: list[dict] = []
    with gzip.open(path, "rb") as stream:
        for event, element in ET.iterparse(stream, events=("start", "end")):
            tag = element.tag
            if event == "start":
                if tag in ACTIONS:
                    action = tag
                elif tag in KINDS:
                    tags, refs, members = {}, [], []
                continue
            if tag == "tag":
                tags[element.get("k")] = element.get("v")
            elif tag == "nd":
                refs.append(int(element.get("ref")))
            elif tag == "member":
                members.append(
                    {"type": element.get("type"), "ref": int(element.get("ref")), "role": element.get("role")}
                )
            elif tag in KINDS:
                if action is None:
                    raise ValueError(f"{path.name}: a {tag} outside any create, modify or delete block")
                row = {
                    "action": action,
                    "id": int(element.get("id")),
                    "version": int(element.get("version")),
                    "changed_at": _time(element.get("timestamp")),
                    "tags": tags,
                }
                if tag == "node":
                    row["lat"] = float(element.get("lat"))
                    row["lon"] = float(element.get("lon"))
                elif tag == "way":
                    row["refs"] = refs
                else:
                    row["members"] = members
                rows[tag].append(row)
                element.clear()
            elif tag in ACTIONS:
                action = None
                element.clear()
    return rows
