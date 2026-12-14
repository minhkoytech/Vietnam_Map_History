"""Build and check the history of the map of Vietnam.

    python -m maphist start 2026-10-01   start the history from Geofabrik's full copy of that day
    python -m maphist update             put in every change file published since, in order
    python -m maphist check 2026-11-01   compare the history with the full copy of that day
    python -m maphist build              build the dbt models on the history and run their tests

Change files are kept under data/raw/changes once read, because Geofabrik drops them after about four
months, and with them the history can be built again from its first full copy.
"""

import argparse
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

from maphist import build, changes, geofabrik, store
from maphist.web import StatusError, get

DATA = Path(os.environ.get("MAPHIST_DATA", "data"))
HISTORY = DATA / "history.duckdb"
SCRATCH = DATA / "copy.tmp.duckdb"
SNAPSHOTS = DATA / "raw" / "snapshots"
CHANGES = DATA / "raw" / "changes"


def snapshot(day: date) -> Path:
    return geofabrik.download(geofabrik.snapshot_url(day), SNAPSHOTS / f"vietnam-{day:%y%m%d}.osm.pbf")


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


def start(day: date) -> None:
    began = time.monotonic()
    con = store.connect(HISTORY)
    sequence = store.start(con, snapshot(day), SCRATCH)
    counts = {kind: con.execute(f"select count(*) from {kind}").fetchone()[0] for kind in store.KINDS}
    print(f"started at change file {sequence} in {time.monotonic() - began:.0f} s: {counts}")


def update(until: int | None = None) -> None:
    con = store.connect(HISTORY)
    last = store.last_applied(con)
    if last is None:
        sys.exit("the history has not started: run `python -m maphist start <day>` first")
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


def check(day: date) -> int:
    """Compare the history with the full copy of `day`. Returns 1 if they differ."""
    began = time.monotonic()
    path = snapshot(day)
    sequence, _ = geofabrik.snapshot_sequence(path)
    con = store.connect(HISTORY)
    first = con.execute("select min(sequence) from applied").fetchone()[0]
    last = store.last_applied(con)
    if first is None or not first <= sequence <= last:
        sys.exit(f"the copy of {day} is at change file {sequence}; the history covers {first} to {last}")
    with store.scratch(con, SCRATCH) as copy:
        store.read_copy(con, path, copy)
        result = store.compare(con, sequence, copy)
    differs = False
    for kind, counts in result.items():
        wrong = (
            counts["only_history"] + counts["only_copy"] + counts["other_version"] + counts["other_content"]
        )
        differs |= wrong > 0
        print(f"{kind:9} {counts}")
    verdict = "differs from" if differs else "matches"
    seconds = time.monotonic() - began
    print(f"the history at change file {sequence} {verdict} the copy of {day} ({seconds:.0f} s)")
    return 1 if differs else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m maphist")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start").add_argument("day", type=date.fromisoformat)
    commands.add_parser("update").add_argument("--until", type=int)
    commands.add_parser("check").add_argument("day", type=date.fromisoformat)
    commands.add_parser("build")
    args = parser.parse_args(argv)
    if args.command == "start":
        start(args.day)
    elif args.command == "update":
        update(args.until)
    elif args.command == "build":
        build.build(HISTORY)
    else:
        return check(args.day)
    return 0


if __name__ == "__main__":
    sys.exit(main())
