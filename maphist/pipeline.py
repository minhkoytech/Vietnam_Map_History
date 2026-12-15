"""The steps of the pipeline, on the files under MAPHIST_DATA (`data` if it is not set).

data/history.duckdb        the history; the daily job keeps it in GitHub's cache
data/raw/changes           every change file read, kept because Geofabrik drops them after four months
data/raw/snapshots         full copies, downloaded for a start or a check
data/published             what the page has shown so far, kept even if the history is started again,
                           and the counts of each full copy of 1 January
"""

import csv
import logging
import os
import time
from datetime import UTC, date, datetime
from pathlib import Path

from maphist import changes, geofabrik, store
from maphist.web import StatusError, get

log = logging.getLogger("maphist")
DATA = Path(os.environ.get("MAPHIST_DATA", "data"))
HISTORY = DATA / "history.duckdb"
SCRATCH = DATA / "copy.tmp.duckdb"
SNAPSHOTS = DATA / "raw" / "snapshots"
CHANGES = DATA / "raw" / "changes"
PUBLISHED = DATA / "published"
CHECKS = PUBLISHED / "checks.csv"
YEARS = PUBLISHED / "years.csv"
CHECK_COLUMNS = ["checked_at", "copy_day", "sequence", "nodes", "ways", "relations", "differences", "seconds"]


def snapshot(day: date) -> Path:
    return geofabrik.download(geofabrik.snapshot_url(day), SNAPSHOTS / f"vietnam-{day:%y%m%d}.osm.pbf")


def drop_copy(day: date) -> None:
    """A full copy is up to 340 MB and is not needed again once read."""
    try:
        (SNAPSHOTS / f"vietnam-{day:%y%m%d}.osm.pbf").unlink(missing_ok=True)
    except PermissionError:
        # Windows keeps a file that is still open, here after osmium failed to read it. Linux does not.
        log.warning("could not delete the copy of %s yet", day)


def keep(url: str, path: Path) -> Path:
    """Download `url` to `path` once; a file that is there is never fetched again."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_bytes(get(url))
        os.replace(part, path)
    return path


def change_file(sequence: int) -> tuple[Path, datetime]:
    """The change file `sequence` and the time its data runs up to, from disk or from Geofabrik."""
    path = keep(geofabrik.change_url(sequence), CHANGES / f"{sequence:09d}.osc.gz")
    state = keep(geofabrik.change_url(sequence, ".state.txt"), CHANGES / f"{sequence:09d}.state.txt")
    number, until = geofabrik.parse_state(state.read_text())
    if number != sequence:
        raise RuntimeError(f"{state.name} is for change file {number}")
    return path, until


def has_change_file(sequence: int) -> bool:
    """Whether change file `sequence` is on disk or still on Geofabrik."""
    if (CHANGES / f"{sequence:09d}.osc.gz").exists():
        return True
    try:
        change_file(sequence)
    except StatusError as error:
        if error.status == 404:
            return False
        raise
    return True


def started() -> bool:
    """Whether there is a history with at least its full copy in it."""
    if not HISTORY.exists():
        return False
    con = store.connect(HISTORY)
    last = store.last_applied(con)
    con.close()
    return last is not None


def first_copy() -> date:
    """The oldest full copy Geofabrik has that can still be brought up to date.

    That is the oldest copy whose next change file is at hand. On the first run it is the copy of the first
    day of the month three months back; once change files are kept, a copy of 1 January can be used.
    """
    newest = geofabrik.latest()
    for day in geofabrik.copies():
        if has_change_file(geofabrik.sequence_of(day, newest) + 1):
            return day
    raise RuntimeError("Geofabrik has no full copy that its change files follow on from")


def newest_copy_in_history() -> date:
    """The newest full copy Geofabrik has that the history already covers."""
    con = store.connect(HISTORY)
    last = store.last_applied(con)
    con.close()
    newest = geofabrik.latest()
    return max(day for day in geofabrik.copies() if geofabrik.sequence_of(day, newest) <= last)


def start(day: date) -> int:
    began = time.monotonic()
    con = store.connect(HISTORY)
    sequence = store.start(con, snapshot(day), SCRATCH)
    counts = {kind: con.execute(f"select count(*) from {kind}").fetchone()[0] for kind in store.KINDS}
    con.close()
    seconds = time.monotonic() - began
    print(f"started from the copy of {day} at change file {sequence} in {seconds:.0f} s: {counts}")
    return sequence


def update(until: int | None = None) -> int:
    """Put in every change file published since the last one. Returns how many went in."""
    con = store.connect(HISTORY)
    last = store.last_applied(con)
    if last is None:
        raise RuntimeError("the history has not started: run `python -m maphist start <day>` first")
    newest, _ = geofabrik.latest()
    newest = min(newest, until) if until else newest
    for sequence in range(last + 1, newest + 1):
        began = time.monotonic()
        try:
            path, data_until = change_file(sequence)
        except StatusError as error:
            if error.status == 404:
                raise store.GapError(
                    f"Geofabrik no longer has change file {sequence}; start again from a newer full copy"
                ) from error
            raise
        rows = changes.read(path)
        store.apply(con, sequence, data_until, rows, path.name)
        sizes = {kind: len(rows[kind]) for kind in store.KINDS}
        print(f"{sequence} ({data_until:%Y-%m-%d}) in {time.monotonic() - began:.1f} s: {sizes}")
    con.close()
    return max(0, newest - last)


def check(day: date) -> dict:
    """Compare the history with the full copy of `day`, print the result and add it to checks.csv."""
    began = time.monotonic()
    path = snapshot(day)
    sequence, _ = geofabrik.snapshot_sequence(path)
    con = store.connect(HISTORY)
    first = con.execute("select min(sequence) from applied").fetchone()[0]
    last = store.last_applied(con)
    if first is None or not first <= sequence <= last:
        raise RuntimeError(
            f"the copy of {day} is at change file {sequence}; the history covers {first} to {last}"
        )
    with store.scratch(con, SCRATCH) as copy:
        store.read_copy(con, path, copy)
        result = store.compare(con, sequence, copy)
    con.close()
    for kind, counts in result.items():
        print(f"{kind:9} {counts}")
    differences = sum(
        counts["only_history"] + counts["only_copy"] + counts["other_version"] + counts["other_content"]
        for counts in result.values()
    )
    row = {
        "checked_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "copy_day": day.isoformat(),
        "sequence": sequence,
        "nodes": result["node"]["same"],
        "ways": result["way"]["same"],
        "relations": result["relation"]["same"],
        "differences": differences,
        "seconds": round(time.monotonic() - began),
    }
    verdict = "differs from" if differences else "matches"
    print(f"the history at change file {sequence} {verdict} the copy of {day} ({row['seconds']} s)")
    CHECKS.parent.mkdir(parents=True, exist_ok=True)
    new = not CHECKS.exists()
    with open(CHECKS, "a", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, CHECK_COLUMNS, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow(row)
    return row


def last_check() -> datetime | None:
    if not CHECKS.exists():
        return None
    with open(CHECKS, encoding="utf-8") as rows:
        times = [datetime.strptime(r["checked_at"], "%Y-%m-%dT%H:%M:%SZ") for r in csv.DictReader(rows)]
    return max(times).replace(tzinfo=UTC) if times else None
