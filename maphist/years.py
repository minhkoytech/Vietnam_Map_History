"""How the map grew: what each full copy of 1 January holds, per province and kind of object.

Geofabrik keeps a full copy of 1 January for every year since 2014. A copy never changes once published,
so each one is counted once, by the dbt model copy_count, and the counts are kept in
data/published/years.csv, on the `data` branch. Geofabrik publishes the copy of a new year on 2 January,
and the daily job counts it then.

Counting a copy again replaces its rows, so a count that broke off is simply done again on the next run.
"""

import csv
import logging
import os
import time
from datetime import date, timedelta

import duckdb

from maphist import build, geofabrik, pipeline

log = logging.getLogger("maphist")
COLUMNS = {
    "copy_day": "date",
    "province_code": "varchar",
    "feature": "varchar",
    "objects": "bigint",
    "road_metres": "bigint",
}


def counted() -> set[date]:
    if not pipeline.YEARS.exists():
        return set()
    with open(pipeline.YEARS, encoding="utf-8") as rows:
        return {date.fromisoformat(row["copy_day"]) for row in csv.DictReader(rows)}


def to_count(listed: list[date]) -> list[date]:
    """The copies of 1 January among `listed` that are not counted yet, oldest first."""
    done = counted()
    return sorted(day for day in listed if (day.month, day.day) == (1, 1) and day not in done)


def count(day: date) -> dict:
    """Count the full copy of `day` and keep the counts in years.csv. Needs the models built."""
    began = time.monotonic()
    models = build.models_of(pipeline.HISTORY)
    if not has_provinces(models):
        raise RuntimeError("the provinces are not built yet: run `python -m maphist build` first")
    path = pipeline.snapshot(day)
    build.build(pipeline.HISTORY, f"{{copy: '{path.resolve().as_posix()}'}}", select="copy_count")
    totals = keep(day, models)
    log.info(
        "counted the copy of %s in %.0f s: %s objects, %s km of road",
        day,
        time.monotonic() - began,
        f"{totals['objects']:,}",
        f"{totals['road_metres'] // 1000:,}",
    )
    return totals


def has_provinces(models) -> bool:
    if not models.exists():
        return False
    con = duckdb.connect(str(models), read_only=True)
    try:
        found = con.execute("select count(*) from duckdb_tables() where table_name = 'province_piece'")
        return found.fetchone()[0] > 0
    finally:
        con.close()


def keep(day: date, models) -> dict:
    """Put the counts of `day` from models.copy_count into years.csv, in place of any made before."""
    years = pipeline.YEARS
    con = duckdb.connect()
    con.execute(f"attach '{models.as_posix()}' as models (read_only)")
    con.execute(f"""
        create table fresh as
        select date '{day}' as copy_day, province_code, feature, objects, road_metres from models.copy_count
    """)
    if years.exists():
        types = ", ".join(f"'{k}': '{v}'" for k, v in COLUMNS.items())
        con.execute(f"""
            create table kept as
            select * from read_csv('{years.as_posix()}', header = true, columns = {{{types}}})
            where copy_day <> date '{day}'
        """)
    else:
        con.execute("create table kept as select * from fresh limit 0")
    years.parent.mkdir(parents=True, exist_ok=True)
    part = years.with_name(years.name + ".part")
    con.execute(f"""
        copy (
            select * from kept union all select * from fresh
            order by copy_day, province_code nulls last, feature
        ) to '{part.as_posix()}' (header)
    """)
    objects, road_metres = con.execute("select sum(objects), sum(road_metres) from fresh").fetchone()
    con.close()
    os.replace(part, years)
    return {"objects": int(objects), "road_metres": int(road_metres or 0)}


def count_missing(budget: timedelta | None = None) -> list[date]:
    """Count every copy of 1 January not counted yet, oldest first. Returns the days counted.

    With a `budget`, no new copy is started once it is spent; the rest wait for the next run.
    """
    began = time.monotonic()
    waiting = to_count(geofabrik.copies())
    done = []
    for day in waiting:
        if budget is not None and time.monotonic() - began > budget.total_seconds():
            log.info("%d copies of 1 January left for the next run", len(waiting) - len(done))
            break
        try:
            count(day)
        finally:
            pipeline.drop_copy(day)
        done.append(day)
    return done
