# Vietnam Map History

A history of the map of Vietnam in [OpenStreetMap](https://www.openstreetmap.org): every version of every
road, building and place, built from one full copy and the daily change files after it, and checked
against Geofabrik's own full copies.

## The data

[Geofabrik](https://download.geofabrik.de/asia/vietnam.html) cuts Vietnam out of OpenStreetMap once a day
and publishes two kinds of file:

| File | What it is | How long it is kept |
|---|---|---|
| `vietnam-YYMMDD.osm.pbf` | The whole map of Vietnam on that day, about 330 MB | 1 January of every year since 2014, the first of the last three months, the last seven days |
| `updates/000/004/999.osc.gz` | Change file 4999: every object that differs from the day before, in full | About four months |

A full copy names in its header the last change file it contains. That number ties the two together: the
copy at file N, plus files N+1 and N+2, should give exactly the copy at file N+2.

Geofabrik makes the change files with `osmium derive-changes`, by comparing two copies of Vietnam, and
the files carry no user names. Two things follow that are easy to get wrong:

- `<create>` and `<modify>` both mean "this version is new in the copy". osmium writes version 1 under
  `<create>` and any later version under `<modify>`, even for an object the copy did not have. The first
  change file after 1 October has 180 such nodes: created and edited again on the same day.
- `<delete>` means "no longer in the copy", which also happens when an object leaves Vietnam. A deleted
  object keeps the version it had, instead of getting a new one.

## How the history is kept

Each of the tables `node`, `way` and `relation` keeps one row per version of an object:

| Column | Meaning |
|---|---|
| `id`, `version`, `changed_at` | Which object, which version, and when it was edited in OpenStreetMap |
| `valid_from` | The change file that brought this version into the copy of Vietnam |
| `valid_to` | The change file that replaced or removed it; empty while it is current |

The map as it was after change file N is every row with `valid_from <= N < coalesce(valid_to, N + 1)`.

A change file goes in only if it is the next number, and all of it in one transaction. A run that stops
halfway leaves nothing behind, and the next run starts the same file again. A file that skips a number
is refused, and so is a file that does not fit the history: a `<create>` for an object already there, a
`<delete>` for one that is not, or a `<modify>` that is not newer than the version held.

## Is the history right?

The history was started from the copy of 1 October 2026 (change file 4926) and moved on through 73
change files, to 13 December. Read as it was at each point in time below, it was compared object by
object with Geofabrik's own copy of that day: every object must be there, with the same version, edit
time, position, tags, node list and members.

| Copy | Change file | Nodes | Ways | Relations | Differences |
|---|---|---|---|---|---|
| 1 Nov 2026 | 4957 | 46,550,072 | 4,765,300 | 31,278 | 0 |
| 1 Dec 2026 | 4987 | 46,955,043 | 4,814,524 | 27,520 | 0 |
| 13 Dec 2026 | 4999 | 47,045,456 | 4,822,466 | 28,132 | 0 |

The first comparison was not clean: 1,085 relations differed. DuckDB's reader gives a member without a
role as null, while the change files give an empty string, so every relation edited after 1 October
looked different. Both are now kept as an empty string, and the tests edit a relation so that this
cannot come back unseen.

## How fast it is

| Step | Time on a laptop | Notes |
|---|---|---|
| Start from a full copy | 63 s | 51 million objects; was 12.6 minutes while osmium read versions in Python |
| One change file | 3 s (median), 20 s at most | 1.9 to 20.5 s over 73 files |
| Compare with a full copy | 68 s | Reads the copy again and joins 51 million objects |

DuckDB's OSM reader is fast but leaves out the version and the edit time. Reading those two object by
object in Python ran at about 90,000 objects a second, so osmium's C++ code now writes the copy out as
text (12 s, 4 GB, deleted afterwards) and DuckDB reads the first four fields of each line (8 s).

The history file is 880 MB for 47.8 million node versions, 5.0 million way versions and 45,399 relation
versions.

## Run it

```
python -m venv .venv
.venv/Scripts/python -m pip install -e . --group dev
.venv/Scripts/python -m maphist start 2026-10-01
.venv/Scripts/python -m maphist update
.venv/Scripts/python -m maphist check 2026-12-01
.venv/Scripts/python -m pytest
```

## Licence

Code: MIT. Map data © OpenStreetMap contributors, available under the
[Open Database License](https://www.openstreetmap.org/copyright), through Geofabrik.
