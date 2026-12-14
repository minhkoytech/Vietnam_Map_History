"""The map as a history: every version of every object, built from one full copy and the change files.

Each of the tables node, way and relation keeps one row per version of an object:

    id, version, changed_at   which object, which version, and when it was edited in OpenStreetMap (UTC)
    valid_from, valid_to      the change file that brought this version into the copy of Vietnam, and
                              the one that replaced or removed it; valid_to is null while it is current

So the map as it was after change file N is every row with valid_from <= N < coalesce(valid_to, N + 1).

The table `applied` lists everything that went in, in order: first the full copy, then each change file.
A change file goes in only if it is the next number, all of it in one transaction. A run that stops
halfway leaves nothing behind, and the next run starts that file again.

The labels in a change file come from the version number, not from the copy: osmium writes a new object
under <create> if it is version 1 and under <modify> otherwise. So a <modify> for an object the history
does not hold is fine; it is an object edited more than once since the last copy, or one that has
just come into Vietnam.
"""

import tempfile
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import osmium
import pyarrow as pa

from maphist import geofabrik

KINDS = ("node", "way", "relation")

SCHEMA = """
create table if not exists node (
    id bigint not null, version integer not null, changed_at timestamp not null,
    lat decimal(10, 7) not null, lon decimal(10, 7) not null, tags map(varchar, varchar) not null,
    valid_from integer not null, valid_to integer
);
create table if not exists way (
    id bigint not null, version integer not null, changed_at timestamp not null,
    tags map(varchar, varchar) not null, refs bigint[] not null,
    valid_from integer not null, valid_to integer
);
create table if not exists relation (
    id bigint not null, version integer not null, changed_at timestamp not null,
    tags map(varchar, varchar) not null, members struct(type varchar, ref bigint, role varchar)[] not null,
    valid_from integer not null, valid_to integer
);
create table if not exists applied (
    sequence integer primary key, data_until timestamp not null, source varchar not null,
    applied_at timestamp not null, created integer not null, modified integer not null,
    deleted integer not null
);
"""

# What each kind holds besides id, version and changed_at. Two versions with the same content are equal.
CONTENT = {"node": ("lat", "lon", "tags"), "way": ("tags", "refs"), "relation": ("tags", "members")}

TAGS = pa.map_(pa.string(), pa.string())
INCOMING = {
    "node": [("lat", pa.string()), ("lon", pa.string())],
    "way": [("refs", pa.list_(pa.int64()))],
    "relation": [
        ("members", pa.list_(pa.struct([("type", pa.string()), ("ref", pa.int64()), ("role", pa.string())])))
    ],
}


class GapError(RuntimeError):
    """A change file is missing between the history and the next file."""


class ConflictError(RuntimeError):
    """A change file does not fit the history, so one of them is wrong."""


def connect(path: Path | str = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path))
    con.execute("install spatial; load spatial")
    con.execute(SCHEMA)
    # Tags are kept sorted by key, so the same tags compare equal whichever file they came from. DuckDB's
    # reader gives no tags as null, the change files as an empty list; both become an empty map.
    con.execute(
        "create or replace macro sorted_tags(t) as "
        "coalesce(map_from_entries(list_sort(map_entries(t))), map()::map(varchar, varchar))"
    )
    return con


def last_applied(con: duckdb.DuckDBPyConnection) -> int | None:
    return con.execute("select max(sequence) from applied").fetchone()[0]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@contextmanager
def scratch(con: duckdb.DuckDBPyConnection, path: Path | None = None) -> Iterator[str]:
    """Attach a database named `copy` to read a full copy into, and remove it afterwards.

    A full copy of Vietnam is over 40 million rows, so outside tests it goes to a file on disk, which
    DuckDB can spill, rather than into memory.
    """
    con.execute(f"attach '{path or ':memory:'}' as copy")
    try:
        yield "copy"
    finally:
        con.execute("detach copy")
        if path is not None:
            path.unlink(missing_ok=True)
            path.with_name(path.name + ".wal").unlink(missing_ok=True)


def _read_versions(con: duckdb.DuckDBPyConnection, path: Path, table: str) -> None:
    """Read the kind, id, version and edit time of every object in a full copy into `table`.

    DuckDB's own reader skips the version and the edit time. Reading them object by object in Python
    took about 8 minutes for Vietnam, so osmium's C++ code writes the copy out as text (OPL, one line per
    object), about 12 seconds and 4 GB, and DuckDB reads the first four fields of each line, about 8
    seconds. A line starts like this: `n74099711 v27 dV t2026-06-21T12:20:19Z Tname=...`.
    """
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        text = Path(folder) / "copy.opl"
        # The reader is opened and closed here: given a file name, osmium.apply leaves a thread behind
        # and Python never exits.
        reader = osmium.io.Reader(str(path))
        writer = osmium.SimpleWriter(osmium.io.File(str(text), "opl,add_metadata=version+timestamp"))
        try:
            osmium.apply(reader, writer)
        finally:
            writer.close()
            reader.close()
        source = str(text).replace("'", "''")
        con.execute(f"""
            create or replace table {table} as
            select left(f1, 1) as kind, substr(f1, 2)::bigint as id, substr(f2, 2)::integer as version,
                   strptime(substr(f4, 2), '%Y-%m-%dT%H:%M:%SZ') as changed_at,
                   left(f2, 1) = 'v' and f3 = 'dV' and left(f4, 1) = 't' as well_formed
            from read_csv('{source}', delim = ' ', header = false, quote = '', escape = '',
                          columns = {{'f1': 'varchar', 'f2': 'varchar', 'f3': 'varchar', 'f4': 'varchar'}},
                          strict_mode = false, null_padding = true, auto_detect = false)
        """)
    bad = con.execute(f"select count(*) from {table} where not well_formed").fetchone()[0]
    if bad:
        raise RuntimeError(f"{path.name}: {bad} lines of osmium's text do not start with id, v, dV and t")


def read_copy(con: duckdb.DuckDBPyConnection, path: Path, schema: str) -> None:
    """Read a full copy into `schema`.node, .way and .relation, without valid_from and valid_to.

    DuckDB reads positions, tags, node lists and members; the versions and edit times come from
    `_read_versions` and are joined on kind and id. Both must find the same number of each kind.
    """
    _read_versions(con, path, f"{schema}.meta")

    source = str(path).replace("'", "''")
    con.execute(f"""
        create or replace table {schema}.node as
        select o.id, m.version, m.changed_at, round(o.lat, 7)::decimal(10, 7) as lat,
               round(o.lon, 7)::decimal(10, 7) as lon, sorted_tags(o.tags) as tags
        from st_readosm('{source}') o join {schema}.meta m on m.kind = 'n' and m.id = o.id
        where o.kind = 'node'
    """)
    con.execute(f"""
        create or replace table {schema}.way as
        select o.id, m.version, m.changed_at, sorted_tags(o.tags) as tags, o.refs
        from st_readosm('{source}') o join {schema}.meta m on m.kind = 'w' and m.id = o.id
        where o.kind = 'way'
    """)
    con.execute(f"""
        create or replace table {schema}.relation as
        select o.id, m.version, m.changed_at, sorted_tags(o.tags) as tags,
               -- DuckDB gives an empty role as null, change files as "": both are kept as "".
               list_transform(generate_series(1, len(o.refs)), lambda i: struct_pack(
                   type := o.ref_types[i]::varchar, ref := o.refs[i], role := coalesce(o.ref_roles[i], '')
               )) as members
        from st_readosm('{source}') o join {schema}.meta m on m.kind = 'r' and m.id = o.id
        where o.kind = 'relation'
    """)
    counts = dict(con.execute(f"select kind, count(*) from {schema}.meta group by kind").fetchall())
    for kind in KINDS:
        read = con.execute(f"select count(*) from {schema}.{kind}").fetchone()[0]
        if read != counts.get(kind[0], 0):
            raise RuntimeError(f"{path.name}: osmium read {counts.get(kind[0], 0)} {kind}s, DuckDB {read}")
    con.execute(f"drop table {schema}.meta")


def start(con: duckdb.DuckDBPyConnection, path: Path, scratch_file: Path | None = None) -> int:
    """Start an empty history from a full copy. Returns the copy's change file number."""
    if last_applied(con) is not None:
        raise RuntimeError("the history has already started; a full copy can only start an empty one")
    sequence, until = geofabrik.snapshot_sequence(path)
    with scratch(con, scratch_file):
        read_copy(con, path, "copy")
        _insert_copy(con, path, sequence, until)
    return sequence


def _insert_copy(con: duckdb.DuckDBPyConnection, path: Path, sequence: int, until: datetime) -> None:
    con.begin()
    for kind in KINDS:
        columns = ", ".join(("id", "version", "changed_at", *CONTENT[kind]))
        con.execute(f"insert into {kind} select {columns}, ?, null from copy.{kind}", [sequence])
    created = con.execute(
        "select (select count(*) from copy.node) + (select count(*) from copy.way)"
        " + (select count(*) from copy.relation)"
    ).fetchone()[0]
    con.execute(
        "insert into applied values (?, ?, ?, ?, ?, 0, 0)",
        [sequence, until.replace(tzinfo=None), path.name, _now(), created],
    )
    con.commit()


def _incoming(kind: str, rows: list[dict]) -> pa.Table:
    fields = [
        ("action", pa.string()),
        ("id", pa.int64()),
        ("version", pa.int32()),
        ("changed_at", pa.timestamp("s")),
        ("tags", TAGS),
        *INCOMING[kind],
    ]
    data = {name: [] for name, _ in fields}
    for row in rows:
        data["action"].append(row["action"])
        data["id"].append(row["id"])
        data["version"].append(row["version"])
        data["changed_at"].append(row["changed_at"].replace(tzinfo=None))
        data["tags"].append(list(row["tags"].items()))
        if kind == "node":
            # Kept as text until DuckDB turns it into a decimal, so 10.7748513 stays exactly that.
            data["lat"].append(repr(row["lat"]))
            data["lon"].append(repr(row["lon"]))
        elif kind == "way":
            data["refs"].append(row["refs"])
        else:
            data["members"].append(row["members"])
    return pa.table({name: pa.array(data[name], type) for name, type in fields})


def _conflicts(con: duckdb.DuckDBPyConnection, kind: str) -> dict[str, int]:
    """Count the rows of a change file that do not fit the current history."""
    names = ("repeated", "created_but_present", "deleted_but_absent", "not_newer", "deleted_other_version")
    counts = con.execute(f"""
        with present as (
            select id, version from {kind} where valid_to is null and id in (select id from incoming)
        )
        select
            (select count(*) - count(distinct id) from incoming),
            count(*) filter (where i.action = 'create' and p.id is not null),
            count(*) filter (where i.action = 'delete' and p.id is null),
            count(*) filter (where i.action = 'modify' and p.version >= i.version),
            count(*) filter (where i.action = 'delete' and p.version <> i.version)
        from incoming i left join present p using (id)
    """).fetchone()
    return {name: count for name, count in zip(names, counts, strict=True) if count}


def apply(
    con: duckdb.DuckDBPyConnection, sequence: int, until: datetime, rows: dict[str, list[dict]], source: str
) -> bool:
    """Put one change file into the history. Returns False if it was already in."""
    last = last_applied(con)
    if last is None:
        raise RuntimeError("the history has not started: load a full copy first")
    if sequence <= last:
        return False
    if sequence != last + 1:
        raise GapError(f"the history ends at change file {last}, so {sequence} cannot go in yet")
    actions: Counter = Counter()
    con.begin()
    try:
        for kind in KINDS:
            incoming = _incoming(kind, rows[kind])  # noqa: F841 - DuckDB reads the variable by its name
            con.register("incoming", incoming)
            conflicts = _conflicts(con, kind)
            if conflicts:
                raise ConflictError(f"change file {sequence} does not fit the {kind}s: {conflicts}")
            con.execute(
                f"update {kind} set valid_to = ? "
                "where valid_to is null and id in (select id from incoming where action <> 'create')",
                [sequence],
            )
            content = {
                "node": "lat::decimal(10, 7), lon::decimal(10, 7), sorted_tags(tags)",
                "way": "sorted_tags(tags), refs",
                "relation": "sorted_tags(tags), members",
            }[kind]
            con.execute(
                f"insert into {kind} select id, version, changed_at, {content}, ?, null "
                "from incoming where action <> 'delete'",
                [sequence],
            )
            con.unregister("incoming")
            actions.update(row["action"] for row in rows[kind])
        con.execute(
            "insert into applied values (?, ?, ?, ?, ?, ?, ?)",
            [
                sequence,
                until.replace(tzinfo=None),
                source,
                _now(),
                actions["create"],
                actions["modify"],
                actions["delete"],
            ],
        )
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return True


def compare(con: duckdb.DuckDBPyConnection, sequence: int, schema: str = "copy") -> dict[str, dict[str, int]]:
    """Compare the history as it was after change file `sequence` with a full copy read into `schema`.

    Returns, for each kind, how many objects only the history has, only the copy has, have another
    version, or have the same version with other content. A history that is right gives all zeros.
    """
    result = {}
    for kind in KINDS:
        differs = " or ".join(f"h.{column} is distinct from c.{column}" for column in CONTENT[kind])
        row = con.execute(f"""
            with history as (
                select * from {kind}
                where valid_from <= {sequence} and coalesce(valid_to, {sequence} + 1) > {sequence}
            )
            select
                count(*) filter (where c.id is null),
                count(*) filter (where h.id is null),
                count(*) filter (where h.version <> c.version),
                count(*) filter (where h.version = c.version and (h.changed_at <> c.changed_at or {differs})),
                count(*) filter (where h.id is not null and c.id is not null)
            from history h full join {schema}.{kind} c using (id)
        """).fetchone()
        result[kind] = dict(
            zip(("only_history", "only_copy", "other_version", "other_content", "same"), row, strict=True)
        )
    return result
