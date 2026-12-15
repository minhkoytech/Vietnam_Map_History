"""Which full copies of 1 January get counted, and how their counts are kept."""

import csv
from datetime import date, timedelta

import duckdb
import pytest

from maphist import build, geofabrik, pipeline, years

LISTED = [date(2014, 1, 1), date(2015, 1, 1), date(2026, 1, 1), date(2026, 10, 1), date(2026, 12, 14)]


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "HISTORY", tmp_path / "history.duckdb")
    monkeypatch.setattr(pipeline, "SNAPSHOTS", tmp_path / "snapshots")
    monkeypatch.setattr(pipeline, "YEARS", tmp_path / "published" / "years.csv")
    monkeypatch.setattr(geofabrik, "copies", lambda: LISTED)
    return tmp_path


def write_counts(models, rows) -> None:
    """Stands in for `dbt build --select copy_count`."""
    con = duckdb.connect(str(models))
    con.execute("create or replace table province_piece as select 'VN-HN' as code")
    con.execute(
        "create or replace table copy_count "
        "(province_code varchar, feature varchar, objects bigint, road_metres bigint)"
    )
    con.executemany("insert into copy_count values (?, ?, ?, ?)", rows)
    con.close()


def kept_rows() -> list[dict]:
    with open(pipeline.YEARS, encoding="utf-8") as rows:
        return list(csv.DictReader(rows))


def test_only_copies_of_1_january_not_counted_yet_are_counted(folder):
    assert years.to_count(LISTED) == [date(2014, 1, 1), date(2015, 1, 1), date(2026, 1, 1)]
    write_counts(folder / "models.duckdb", [("VN-HN", "road", 3, 2076)])
    years.keep(date(2015, 1, 1), folder / "models.duckdb")
    assert years.to_count(list(reversed(LISTED))) == [date(2014, 1, 1), date(2026, 1, 1)]


def test_counting_a_copy_again_replaces_its_rows_and_keeps_the_other_years(folder):
    models = folder / "models.duckdb"
    write_counts(models, [("VN-HN", "road", 3, 2076), (None, "other", 1, None)])
    years.keep(date(2014, 1, 1), models)
    write_counts(models, [("VN-HN", "road", 5, 4000), ("outside", "place", 2, None)])
    years.keep(date(2015, 1, 1), models)
    write_counts(models, [("VN-HN", "road", 4, 3000), ("VN-HN", "building", 7, None)])
    assert years.keep(date(2015, 1, 1), models) == {"objects": 11, "road_metres": 3000}
    assert [
        (r["copy_day"], r["province_code"], r["feature"], r["objects"], r["road_metres"]) for r in kept_rows()
    ] == [
        ("2014-01-01", "VN-HN", "road", "3", "2076"),
        ("2014-01-01", "", "other", "1", ""),
        ("2015-01-01", "VN-HN", "building", "7", ""),
        ("2015-01-01", "VN-HN", "road", "4", "3000"),
    ]


def test_no_copy_is_started_once_the_time_is_spent_and_every_copy_is_deleted(folder, monkeypatch):
    clock = iter([0, 100, 1000])  # started, before 2014, before 2015
    monkeypatch.setattr(years.time, "monotonic", lambda: next(clock))
    counted, dropped = [], []
    monkeypatch.setattr(years, "count", counted.append)
    monkeypatch.setattr(pipeline, "drop_copy", dropped.append)
    assert years.count_missing(timedelta(minutes=15)) == [date(2014, 1, 1)]
    assert counted == dropped == [date(2014, 1, 1)]


def test_a_copy_that_cannot_be_counted_is_deleted_and_stops_the_rest(folder, monkeypatch):
    dropped = []

    def count(day):
        raise RuntimeError("PBF error: unexpected EOF")

    monkeypatch.setattr(years, "count", count)
    monkeypatch.setattr(pipeline, "drop_copy", dropped.append)
    with pytest.raises(RuntimeError, match="unexpected EOF"):
        years.count_missing()
    assert dropped == [date(2014, 1, 1)]


def test_counting_needs_the_provinces(folder, monkeypatch):
    monkeypatch.setattr(pipeline, "snapshot", lambda day: pytest.fail("downloaded before checking"))
    monkeypatch.setattr(build, "build", lambda *args, **kwargs: pytest.fail("dbt ran"))
    with pytest.raises(RuntimeError, match="maphist build"):
        years.count(date(2014, 1, 1))
