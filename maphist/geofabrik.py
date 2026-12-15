"""Where Geofabrik keeps the map of Vietnam, and how its change files are numbered.

Geofabrik cuts Vietnam out of OpenStreetMap once a day and publishes two kinds of file:

- Full copies, `vietnam-YYMMDD.osm.pbf`. It keeps the copy of 1 January of every year since 2014, the
  copies of the first day of the last three months, and the copies of the last seven days, and lists
  them on the page of Vietnam.
- Change files, one a day, numbered in order. File N holds every object that differs between copy N-1
  and copy N, each in its full new form. They are kept for about four months.

A full copy records in its header the number of the last change file it contains. That number is what
ties the two kinds together: a copy with number N plus change files N+1, N+2 ... gives copy N+2.
"""

import os
import re
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path

import osmium

from maphist.web import USER_AGENT, get

BASE = "https://download.geofabrik.de/asia"
COPIES = f"{BASE}/vietnam/"
CHANGES = f"{BASE}/vietnam/updates"


def snapshot_url(day: date) -> str:
    return f"{COPIES}vietnam-{day:%y%m%d}.osm.pbf"


def copies(fetch=get) -> list[date]:
    """The days of the full copies Geofabrik has now, oldest first."""
    page = fetch(COPIES).decode()
    return sorted(
        {datetime.strptime(d, "%y%m%d").date() for d in re.findall(r"vietnam-(\d{6})\.osm\.pbf", page)}
    )


def sequence_of(day: date, newest: tuple[int, datetime]) -> int:
    """The last change file in the copy of `day`, counted back from the newest one: there is one a day.

    Only a guess until the copy is downloaded and its header read, but it has been right for every copy
    of the last four months, which are the only ones that still have their change files.
    """
    number, until = newest
    return number - (until.date() - day).days


def change_url(sequence: int, suffix: str = ".osc.gz") -> str:
    """File 4999 is at 000/004/999: the number in three groups of three digits."""
    digits = f"{sequence:09d}"
    return f"{CHANGES}/{digits[0:3]}/{digits[3:6]}/{digits[6:9]}{suffix}"


def parse_state(text: str) -> tuple[int, datetime]:
    """Read a state.txt: the number of a change file and the time its data runs up to."""
    fields = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            fields[key.strip()] = value.strip().replace("\\:", ":")
    stamp = datetime.strptime(fields["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return int(fields["sequenceNumber"]), stamp


def latest(fetch=get) -> tuple[int, datetime]:
    """The newest change file Geofabrik has published."""
    return parse_state(fetch(f"{CHANGES}/state.txt").decode())


def snapshot_sequence(path: Path) -> tuple[int, datetime]:
    """The number of the last change file a full copy contains, and the time its data runs up to."""
    reader = osmium.io.Reader(str(path), osmium.osm.osm_entity_bits.NOTHING)
    try:
        header = reader.header()
    finally:
        reader.close()
    sequence = header.get("osmosis_replication_sequence_number")
    stamp = header.get("osmosis_replication_timestamp")
    if not sequence or not stamp:
        raise ValueError(f"{path.name} has no replication number in its header")
    return int(sequence), datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def download(url: str, path: Path, chunk: int = 1 << 20) -> Path:
    """Save `url` to `path`, going on from where an earlier attempt stopped.

    A full copy is over 300 MB and Geofabrik can be slow, so a broken download is kept as `.part` and
    resumed with a Range request. The file only gets its real name once it has every byte the server
    said it would send: a connection that drops can look like the end of the file.
    """
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    done = part.stat().st_size if part.exists() else 0
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if done:
        request.add_header("Range", f"bytes={done}-")
    with urllib.request.urlopen(request, timeout=120) as response:
        resumed = bool(done) and response.status == 206
        total = _total_size(response.headers, resumed)
        with open(part, "ab" if resumed else "wb") as out:
            while block := response.read(chunk):
                out.write(block)
    size = part.stat().st_size
    if total is not None and size != total:
        raise RuntimeError(f"{url}: the download stopped at {size} of {total} bytes; running again goes on")
    os.replace(part, path)
    return path


def _total_size(headers, resumed: bool) -> int | None:
    """The size of the whole file: on a resumed download the end of `Content-Range: bytes 10-99/100`."""
    if resumed:
        total = (headers.get("Content-Range") or "").rpartition("/")[2]
        return int(total) if total.isdigit() else None
    length = headers.get("Content-Length")
    return int(length) if length is not None else None
