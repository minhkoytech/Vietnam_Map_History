"""The dbt models against an invented map: one province, a road, a building, a shop, one day of changes."""

import csv
import json
from datetime import date

import duckdb
import pytest

from maphist import build, changes, export, pipeline, store, years
from tests.maps import T1, T2, write_change, write_copy

# Copy 10. The province is a square from 105.7 to 105.9 east and 20.9 to 21.1 north.
COPY_10 = {
    "nodes": [
        (101, 1, T1, 105.70, 20.90, {}),
        (102, 1, T1, 105.90, 20.90, {}),
        (103, 1, T1, 105.90, 21.10, {}),
        (104, 1, T1, 105.70, 21.10, {}),
        (1, 1, T1, 105.80, 21.00, {}),
        (2, 1, T1, 105.81, 21.00, {}),
        (3, 1, T1, 105.82, 21.00, {}),
        (4, 1, T1, 105.83, 21.01, {"shop": "bakery"}),
        (6, 1, T1, 105.75, 20.95, {}),
        (7, 1, T1, 105.76, 20.95, {}),
        (8, 1, T1, 105.76, 20.96, {}),
        (9, 1, T1, 105.75, 20.96, {}),
    ],
    "ways": [
        (100, 1, T1, [101, 102, 103, 104, 101], {}),
        (10, 1, T1, [1, 2, 3], {"highway": "residential"}),
        (11, 1, T1, [6, 7, 8, 9, 6], {"building": "yes"}),
    ],
    "relations": [
        (
            200,
            1,
            T1,
            [("w", 100, "outer")],
            {
                "type": "boundary",
                "boundary": "administrative",
                "admin_level": "4",
                "ISO3166-2": "VN-HN",
                "name": "Thành phố Hà Nội",
            },
        )
    ],
}

# Change file 11: a corner of the building moves, the road gets a fourth node, a crossing is tagged on
# the road, the bakery closes, and two cafés open, one of them across the border.
CHANGE_11 = """<?xml version='1.0' encoding='UTF-8'?>
<osmChange version="0.6" generator="test">
  <modify>
    <node id="6" version="2" timestamp="2026-02-01T00:00:00Z" lat="20.9505" lon="105.7505"/>
    <node id="3" version="2" timestamp="2026-02-01T00:00:00Z" lat="21.0" lon="105.82">
      <tag k="highway" v="crossing"/>
    </node>
  </modify>
  <create>
    <node id="5" version="1" timestamp="2026-02-01T00:00:00Z" lat="21.0" lon="105.84"/>
    <node id="12" version="1" timestamp="2026-02-01T00:00:00Z" lat="21.05" lon="105.85">
      <tag k="amenity" v="cafe"/>
    </node>
    <node id="13" version="1" timestamp="2026-02-01T00:00:00Z" lat="21.0" lon="106.5">
      <tag k="amenity" v="cafe"/>
    </node>
  </create>
  <modify>
    <way id="10" version="2" timestamp="2026-02-01T00:00:00Z">
      <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="5"/>
      <tag k="highway" v="residential"/>
    </way>
  </modify>
  <delete>
    <node id="4" version="1" timestamp="2026-01-01T00:00:00Z" lat="21.01" lon="105.83"/>
  </delete>
</osmChange>
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("transform")
    path = folder / "history.duckdb"
    con = store.connect(path)
    store.start(con, write_copy(folder / "copy10.osm.pbf", 10, COPY_10))
    store.apply(con, 11, T2, changes.read(write_change(folder / "11.osc.gz", CHANGE_11)), "11.osc.gz")
    con.close()
    build.build(path, "{provinces: 1}")
    return path


def query(history, sql: str) -> list[tuple]:
    con = duckdb.connect(str(build.models_of(history)), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_the_province_is_drawn_from_its_boundary_relation(built):
    [(code, name, area)] = query(built, "load spatial; select code, name, st_area(geom) from province")
    assert (code, name) == ("VN-HN", "Hà Nội")
    assert area == pytest.approx(0.2 * 0.2)


def test_every_change_is_placed_and_sorted(built):
    rows = query(
        built,
        """
        select kind, id, what, feature, province_code, tags_changed, shape_changed, moved_nodes
        from fct_change order by kind, id
        """,
    )
    assert rows == [
        ("node", 3, "changed", "other", "VN-HN", True, False, None),
        ("node", 4, "removed", "place", "VN-HN", False, False, None),
        ("node", 5, "added", "shape", "VN-HN", False, False, None),
        ("node", 6, "changed", "shape", "VN-HN", False, True, None),
        ("node", 12, "added", "place", "VN-HN", False, False, None),
        ("node", 13, "added", "place", "outside", False, False, None),
        # The building has no new version, but its corner moved.
        ("way", 10, "changed", "road", "VN-HN", False, True, None),
        ("way", 11, "reshaped", "building", "VN-HN", False, True, 1),
    ]


def test_the_daily_counts_leave_out_shapes(built):
    rows = query(
        built,
        """
        select day::varchar, province, feature, what, objects from mart_change_day
        order by province nulls last, feature, what
        """,
    )
    assert rows == [
        ("2026-02-01", "Hà Nội", "building", "reshaped", 1),
        ("2026-02-01", "Hà Nội", "other", "changed", 1),
        ("2026-02-01", "Hà Nội", "place", "added", 1),
        ("2026-02-01", "Hà Nội", "place", "removed", 1),
        ("2026-02-01", "Hà Nội", "road", "changed", 1),
        ("2026-02-01", None, "place", "added", 1),
    ]


def published_rows(folder) -> list[dict]:
    with open(folder / "change_day.csv", encoding="utf-8") as rows:
        return list(csv.DictReader(rows))


def test_the_page_gets_every_count(built, tmp_path):
    data = export.export(built, tmp_path / "published", tmp_path / "data.json")
    assert data["history"] == {
        "first_sequence": 10,
        "last_sequence": 11,
        "data_until": "2026-02-01T00:00:00Z",
    }
    assert data["provinces"] == {"columns": ["code", "name"], "rows": [["VN-HN", "Hà Nội"]]}
    assert data["change_day"]["columns"] == ["day", "province_code", "feature", "what", "objects"]
    assert ["2026-02-01", "VN-HN", "building", "reshaped", 1] in data["change_day"]["rows"]
    assert ["2026-02-01", "outside", "place", "added", 1] in data["change_day"]["rows"]
    assert len(data["change_day"]["rows"]) == 6
    assert json.loads((tmp_path / "data.json").read_text(encoding="utf-8")) == data
    assert len(published_rows(tmp_path / "published")) == 6


def test_counts_from_before_the_start_are_kept_and_the_rest_replaced(built, tmp_path):
    # As if the history had been lost and started again from copy 10: file 9 is no longer in it, and the
    # count for file 11 was made by an older version of the models.
    published = tmp_path / "published"
    published.mkdir()
    (published / "change_day.csv").write_text(
        "day,sequence,province_code,feature,what,objects\n"
        "2026-01-31,9,VN-HN,road,added,7\n"
        "2026-01-31,9,,other,changed,2\n"
        "2026-02-01,11,VN-HN,road,changed,99\n",
        encoding="utf-8",
    )
    export.export(built, published, tmp_path / "data.json")
    rows = published_rows(published)
    assert rows[:2] == [
        {
            "day": "2026-01-31",
            "sequence": "9",
            "province_code": "VN-HN",
            "feature": "road",
            "what": "added",
            "objects": "7",
        },
        {
            "day": "2026-01-31",
            "sequence": "9",
            "province_code": "",
            "feature": "other",
            "what": "changed",
            "objects": "2",
        },
    ]
    eleven = [r for r in rows if r["sequence"] == "11"]
    assert len(eleven) == 6
    assert {"feature": "road", "what": "changed", "objects": "1"}.items() <= next(
        r for r in eleven if r["feature"] == "road"
    ).items()


def test_the_checks_go_to_the_page(built, tmp_path):
    published = tmp_path / "published"
    published.mkdir()
    (published / "checks.csv").write_text(
        "checked_at,copy_day,sequence,nodes,ways,relations,differences,seconds\n"
        "2026-02-02T00:00:00Z,2026-02-01,11,16,3,1,0,1\n",
        encoding="utf-8",
    )
    data = export.export(built, published, tmp_path / "data.json")
    assert data["checks"]["rows"] == [["2026-02-02T00:00:00Z", "2026-02-01", 11, 16, 3, 1, 0, 1]]


def test_a_full_copy_is_counted_by_province_and_kind(built, tmp_path, monkeypatch):
    copy = write_copy(tmp_path / "vietnam-260101.osm.pbf", 10, COPY_10)
    monkeypatch.setattr(pipeline, "HISTORY", built)
    monkeypatch.setattr(pipeline, "YEARS", tmp_path / "published" / "years.csv")
    monkeypatch.setattr(pipeline, "snapshot", lambda day: copy)
    # The road runs 0.02 degrees east along 21 degrees north: twice 1,038 metres. The province's outline
    # has no tags and is left out; the boundary relation has no place.
    assert years.count(date(2026, 1, 1)) == {"objects": 4, "road_metres": 2076}
    assert query(
        built, "select province_code, feature, objects, road_metres from copy_count order by all"
    ) == [
        ("VN-HN", "building", 1, None),
        ("VN-HN", "place", 1, None),
        ("VN-HN", "road", 1, 2076),
        (None, "other", 1, None),
    ]
    data = export.export(built, tmp_path / "published", tmp_path / "data.json")
    assert data["years"] == {
        "columns": ["year", "province_code", "feature", "objects", "road_metres"],
        "rows": [
            [2026, "VN-HN", "building", 1, None],
            [2026, "VN-HN", "place", 1, None],
            [2026, "VN-HN", "road", 1, 2076],
            [2026, None, "other", 1, None],
        ],
    }
