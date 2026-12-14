"""The history against small invented maps: a full copy at file 10, change file 11, and the copy at 11."""

import gzip
from datetime import UTC, datetime
from pathlib import Path

import osmium
import pytest

from maphist import changes, store

T1 = datetime(2026, 1, 1, tzinfo=UTC)
T2 = datetime(2026, 2, 1, tzinfo=UTC)

# The copy at file 10: a road on three nodes, a shop, and a relation holding the road.
COPY_10 = {
    "nodes": [
        (1, 1, T1, 105.8000001, 21.0, {}),
        (2, 1, T1, 105.8100000, 21.0, {}),
        (3, 1, T1, 105.8200000, 21.0, {}),
        (4, 3, T1, 105.8300000, 21.01, {"shop": "bakery", "name": "Bánh mì"}),
    ],
    "ways": [(10, 2, T1, [1, 2, 3], {"highway": "residential", "name": "Phố Huế"})],
    "relations": [(20, 1, T1, [("w", 10, "")], {"type": "route", "route": "bus"})],
}

# Change file 11: node 2 moves, node 5 is added and joins the road, the shop is gone, the bus route
# gets a name.
CHANGE_11 = """<?xml version='1.0' encoding='UTF-8'?>
<osmChange version="0.6" generator="test">
  <modify>
    <node id="2" version="2" timestamp="2026-02-01T00:00:00Z" lat="21.0005" lon="105.81"/>
  </modify>
  <create>
    <node id="5" version="1" timestamp="2026-02-01T00:00:00Z" lat="21.0" lon="105.8400000"/>
  </create>
  <modify>
    <way id="10" version="3" timestamp="2026-02-01T00:00:00Z">
      <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="5"/>
      <tag k="name" v="Phố Huế"/>
      <tag k="highway" v="tertiary"/>
    </way>
  </modify>
  <delete>
    <node id="4" version="3" timestamp="2026-01-01T00:00:00Z" lat="21.01" lon="105.83"/>
  </delete>
  <modify>
    <relation id="20" version="2" timestamp="2026-02-01T00:00:00Z">
      <member type="way" ref="10" role=""/>
      <tag k="name" v="Tuyến 09"/>
      <tag k="route" v="bus"/>
      <tag k="type" v="route"/>
    </relation>
  </modify>
</osmChange>
"""

COPY_11 = {
    "nodes": [
        (1, 1, T1, 105.8000001, 21.0, {}),
        (2, 2, T2, 105.8100000, 21.0005, {}),
        (3, 1, T1, 105.8200000, 21.0, {}),
        (5, 1, T2, 105.8400000, 21.0, {}),
    ],
    "ways": [(10, 3, T2, [1, 2, 3, 5], {"highway": "tertiary", "name": "Phố Huế"})],
    "relations": [(20, 2, T2, [("w", 10, "")], {"type": "route", "route": "bus", "name": "Tuyến 09"})],
}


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


@pytest.fixture
def history(tmp_path):
    con = store.connect()
    store.start(con, write_copy(tmp_path / "copy10.osm.pbf", 10, COPY_10))
    return con


def current(con, kind):
    return con.execute(f"select id, version from {kind} where valid_to is null order by id").fetchall()


def matches(con, tmp_path, sequence, objects) -> dict:
    with store.scratch(con) as copy:
        store.read_copy(con, write_copy(tmp_path / f"check{sequence}.osm.pbf", sequence, objects), copy)
        return store.compare(con, sequence, copy)


def test_a_full_copy_starts_the_history(history):
    assert current(history, "node") == [(1, 1), (2, 1), (3, 1), (4, 3)]
    assert history.execute("select sequence, created from applied").fetchall() == [(10, 6)]
    tags = history.execute("select tags['name'] from node where id = 4").fetchone()[0]
    assert tags == "Bánh mì"
    with pytest.raises(RuntimeError, match="already started"):
        store.start(history, Path("unused"))


def test_a_change_file_moves_the_history_on_and_matches_the_next_copy(history, tmp_path):
    rows = changes.read(write_change(tmp_path / "11.osc.gz", CHANGE_11))
    assert store.apply(history, 11, T2, rows, "11.osc.gz")
    assert current(history, "node") == [(1, 1), (2, 2), (3, 1), (5, 1)]
    assert history.execute("select refs from way where valid_to is null").fetchone()[0] == [1, 2, 3, 5]
    counts = history.execute("select created, modified, deleted from applied where sequence = 11").fetchone()
    assert counts == (1, 3, 1)

    for kind, counts in matches(history, tmp_path, 11, COPY_11).items():
        assert counts["only_history"] == counts["only_copy"] == 0, kind
        assert counts["other_version"] == counts["other_content"] == 0, kind


def test_the_history_still_knows_the_map_before_the_change(history, tmp_path):
    rows = changes.read(write_change(tmp_path / "11.osc.gz", CHANGE_11))
    store.apply(history, 11, T2, rows, "11.osc.gz")
    result = matches(history, tmp_path, 10, COPY_10)
    assert result["node"] == {
        "only_history": 0,
        "only_copy": 0,
        "other_version": 0,
        "other_content": 0,
        "same": 4,
    }


def test_a_differing_copy_is_reported(history, tmp_path):
    wrong = {**COPY_10, "nodes": [*COPY_10["nodes"][:3], (4, 3, T1, 105.83, 21.02, {"shop": "bakery"})]}
    result = matches(history, tmp_path, 10, wrong)
    assert result["node"]["other_content"] == 1


def test_a_file_already_in_is_skipped_and_a_gap_is_refused(history, tmp_path):
    rows = changes.read(write_change(tmp_path / "11.osc.gz", CHANGE_11))
    assert store.apply(history, 11, T2, rows, "11.osc.gz")
    assert not store.apply(history, 11, T2, rows, "11.osc.gz")
    assert history.execute("select count(*) from node").fetchone()[0] == 6
    with pytest.raises(store.GapError):
        store.apply(history, 13, T2, rows, "13.osc.gz")


def test_a_later_version_can_come_in_as_modify(history, tmp_path):
    # Node 9 was created and edited again on the same day, so its first version in the copy is 2.
    text = CHANGE_11.replace(
        "</osmChange>",
        """  <modify>
    <node id="9" version="2" timestamp="2026-02-01T00:00:00Z" lat="21.0" lon="105.9"/>
  </modify>
</osmChange>""",
    )
    store.apply(history, 11, T2, changes.read(write_change(tmp_path / "11.osc.gz", text)), "11.osc.gz")
    assert current(history, "node")[-1] == (9, 2)


def test_a_file_that_does_not_fit_changes_nothing(history, tmp_path):
    # Node 9 was never in the copy, so it cannot leave it. The good rows before it must not stay.
    text = CHANGE_11.replace(
        "</osmChange>",
        """  <delete>
    <node id="9" version="2" timestamp="2026-01-01T00:00:00Z" lat="21.0" lon="105.9"/>
  </delete>
</osmChange>""",
    )
    rows = changes.read(write_change(tmp_path / "11.osc.gz", text))
    with pytest.raises(store.ConflictError, match="deleted_but_absent"):
        store.apply(history, 11, T2, rows, "11.osc.gz")
    assert current(history, "node") == [(1, 1), (2, 1), (3, 1), (4, 3)]
    assert store.last_applied(history) == 10
