"""Small invented maps: full copies written with osmium, change files written by hand."""

import gzip
from datetime import UTC, datetime
from pathlib import Path

import osmium

T1 = datetime(2026, 1, 1, tzinfo=UTC)
T2 = datetime(2026, 2, 1, tzinfo=UTC)


def write_copy(path: Path, sequence: int, objects: dict) -> Path:
    header = osmium.io.Header()
    header.set("osmosis_replication_sequence_number", str(sequence))
    header.set("osmosis_replication_timestamp", f"2026-02-{sequence - 9:02d}T00:00:00Z")
    mutable = osmium.osm.mutable
    with osmium.SimpleWriter(str(path), header=header) as writer:
        for id, version, at, lon, lat, tags in objects["nodes"]:
            writer.add_node(
                mutable.Node(
                    id=id, version=version, timestamp=at, location=osmium.osm.Location(lon, lat), tags=tags
                )
            )
        for id, version, at, refs, tags in objects["ways"]:
            writer.add_way(mutable.Way(id=id, version=version, timestamp=at, nodes=refs, tags=tags))
        for id, version, at, members, tags in objects["relations"]:
            writer.add_relation(
                mutable.Relation(id=id, version=version, timestamp=at, members=members, tags=tags)
            )
    return path


def write_change(path: Path, text: str) -> Path:
    path.write_bytes(gzip.compress(text.encode()))
    return path
