"""Write the numbers the page shows into site/data.json, and keep those already published.

The daily job keeps the history in GitHub's cache, which can be lost. The history is then started again
from a newer full copy and no longer has the days before it. So every count the page shows is also kept in
data/published/change_day.csv, on the `data` branch: a new export replaces the change files the history
covers and keeps the older ones as they were.

The counts of the full copies of 1 January are made by `years` and only read here.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from maphist.build import models_of
from maphist.pipeline import CHECK_COLUMNS
from maphist.years import COLUMNS as YEAR_COLUMNS

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site" / "data.json"
COUNTS = {
    "day": "date",
    "sequence": "integer",
    "province_code": "varchar",
    "feature": "varchar",
    "what": "varchar",
    "objects": "integer",
}


def table(con: duckdb.DuckDBPyConnection, query: str) -> dict:
    """A table as column names and rows of plain values, half the size of a list of objects."""
    result = con.execute(query)
    columns = [d[0] for d in result.description]
    rows = [[v.isoformat() if hasattr(v, "isoformat") else v for v in row] for row in result.fetchall()]
    return {"columns": columns, "rows": rows}


def export(history: Path, published: Path, target: Path = SITE) -> dict:
    con = duckdb.connect()
    con.execute(f"attach '{history.as_posix()}' as history (read_only)")
    con.execute(f"attach '{models_of(history).as_posix()}' as models (read_only)")
    start, last, data_until = con.execute(
        "select min(sequence), max(sequence), max(data_until) from history.applied"
    ).fetchone()

    counts = published / "change_day.csv"
    columns = ", ".join(COUNTS)
    con.execute(f"create table fresh as select {columns} from models.mart_change_day")
    if counts.exists():
        types = ", ".join(f"'{k}': '{v}'" for k, v in COUNTS.items())
        # The first change file after the start is the first one the history knows the effects of.
        con.execute(f"""
            create table kept as
            select * from read_csv('{counts.as_posix()}', header = true, columns = {{{types}}})
            where sequence <= {start}
        """)
    else:
        con.execute("create table kept as select * from fresh limit 0")
    con.execute("""
        create table merged as
        select * from kept union all select * from fresh
        order by sequence, province_code nulls last, feature, what
    """)
    published.mkdir(parents=True, exist_ok=True)
    con.execute(f"copy merged to '{counts.as_posix()}' (header)")

    checks = published / "checks.csv"
    # Read as text, as written: DuckDB would turn the times into the local time zone.
    check_types = ", ".join(f"'{c}': 'varchar'" for c in CHECK_COLUMNS[:2])
    check_numbers = ", ".join(f"{c}::bigint as {c}" for c in CHECK_COLUMNS[2:])
    check_rows = (
        f"""select checked_at, copy_day, {check_numbers}
        from read_csv('{checks.as_posix()}', header = true, types = {{{check_types}}}) order by checked_at"""
        if checks.exists()
        else "select " + ", ".join(f"null as {c}" for c in CHECK_COLUMNS) + " limit 0"
    )
    years = published / "years.csv"
    year_types = ", ".join(f"'{k}': '{v}'" for k, v in YEAR_COLUMNS.items())
    # Every copy is of 1 January, so the page needs only the year.
    year_rows = (
        f"""select year(copy_day) as year, province_code, feature, objects, road_metres
        from read_csv('{years.as_posix()}', header = true, columns = {{{year_types}}})
        order by year, province_code nulls last, feature"""
        if years.exists()
        else "select null::integer as year, null as province_code, null as feature, null as objects, "
        "null as road_metres limit 0"
    )
    data = {
        "built_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "history": {
            "first_sequence": start,
            "last_sequence": last,
            "data_until": f"{data_until:%Y-%m-%dT%H:%M:%SZ}",
        },
        "provinces": table(con, "select code, name from models.province order by code"),
        # One change file a day, so the page needs only the day.
        "change_day": table(con, "select day, province_code, feature, what, objects from merged"),
        "checks": table(con, check_rows),
        "years": table(con, year_rows),
    }
    con.close()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return data
