# Vietnam Map History

A history of the map of Vietnam in [OpenStreetMap](https://www.openstreetmap.org): every version of every
road, building and place, built from one full copy and the daily change files after it, and checked
against Geofabrik's own full copies. It updates itself every day, and a page in Vietnamese shows what
changed where:
[minhkoytech.github.io/Vietnam_Map_History](https://minhkoytech.github.io/Vietnam_Map_History/).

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

## What changed where

dbt turns the history into one row per change (`fct_change`) and daily counts (`mart_change_day`). From
2 October to 13 December 2026, leaving out objects with no tags:

| | Added | Changed | Removed | Reshaped |
|---|---|---|---|---|
| Roads | 43,273 | 86,737 | 10,582 | 25,361 |
| Land and water | 44,074 | 9,495 | 5,384 | 957 |
| Buildings | 14,502 | 3,231 | 3,075 | 2,623 |
| Places (shops, schools, clinics...) | 6,562 | 4,261 | 1,294 | 444 |
| Other (barriers, boundaries, routes...) | 32,861 | 29,617 | 8,997 | 1,835 |

A typical day has about 3,900 such changes, between 1,565 and 17,805. Hanoi has a quarter of them,
Ho Chi Minh City 16% and Phú Thọ 10%; Điện Biên had 298 in ten weeks and Lai Châu 353.

**Reshaped** is a way that changed shape without a new version of its own. A way stores only the ids of
its nodes, so moving a node redraws every way that passes through it, while the change file lists only
the node. 25,361 roads changed shape this way: 15% of all road changes, invisible if only ways are read.

**Where** comes from the map itself. Its 34 province boundaries (admin level 4, ISO codes `VN-..`) are
closed into polygons from their outline ways, in a second. They reach out to sea, so a pier or an island
counts for its province; a change across the border is `outside`, and a relation, which has no single
place, has no province. Testing 1.5 million points against whole outlines of up to 24,000 corners took
229 seconds, so the provinces are cut into 5,634 pieces along a 0.1 degree grid, and the test takes 2.
6,716 of the changed nodes sit exactly on a grid line such as 105.8000000 east, and fell between two
pieces until a point on an edge was allowed into either.

**21 November** had the most changes with tags: 4,289 road surface areas in Hanoi, drawn as
multipolygon relations, were redrawn as plain closed ways. The relations went out and their tags moved to
the ways, which is why Vietnam had 31,278 relations on 1 November and 27,520 on 1 December.

**22 to 24 November** were the busiest days in the change files: 105,000 to 173,000 objects came in
and 109,000 to 152,000 went out each day, 96% of them nodes with no tags, in Phú Thọ, Tuyên Quang and
Thái Nguyên. Someone redrew the land cover: 7,589 woods, 7,036 fields and 4,192 residential areas came
in, 12,876 of the new areas in Phú Thọ, and 1,897 old forest areas went out. Of the 389,000 nodes that
went out, 72% had last been edited earlier in 2026.

The checks dbt runs include one that matches, for every change file, the versions that came in and the
objects that went out against the counts the file itself gives, and one that the 5,634 pieces add up to
the area of their 34 provinces.

## How the map grew

Geofabrik keeps a full copy of 1 January for every year since 2014, from 18 MB in 2014 to 303 MB in
2026. `python -m maphist years` counts each one with the dbt model `copy_count`: the objects of each kind
in each province, placed the same way as the changes, and the length of the roads. DuckDB reads a copy
straight from its file; the copy of 1 December 2026, with 47 million nodes, takes 32 seconds.

A copy never changes once it is published, so each one is counted once and its counts are kept in
`published/years.csv` on the `data` branch. Counting a copy again replaces its rows, so a count that
broke off is simply done again. The daily job counts every copy of 1 January that is not counted yet,
and so the copy of each new year on 2 January.

Each count runs two checks of its own: every object with tags in the copy is counted exactly once, and
roads have a length and nothing else does. A road's length is the sum of the great-circle distances
between its nodes, added up in whole centimetres so that the totals do not depend on the order the rows
are added in. On 20,000 roads it came out 0.17% longer than DuckDB's `ST_Length_Spheroid`, which follows
the Earth's flattened shape. The provinces are those of today, for every year.

## Every day

The workflow `daily` runs `python -m maphist daily` twice a day on GitHub Actions:

1. Put in the change files published since the last run.
2. Once a week, compare the history with Geofabrik's newest full copy, as above. The result is on the
   page, and a difference turns the run red.
3. Build the dbt models and run their tests.
4. Count the full copies of 1 January not counted yet. No new copy is started after 15 minutes, so a
   new job spreads the 13 copies over its first runs.
5. Write the page's numbers, only if every test passed. Otherwise the last correct page stays online.

The run keeps three things, each where it fits:

| What | Where | If it is lost |
|---|---|---|
| The history, 860 MB | GitHub's cache, the two newest copies | The next run starts again from a full copy |
| The change files read so far | The `data` branch, as a single commit | Geofabrik has the last four months |
| The counts already published, the checks and the counts of each 1 January | The `data` branch | Nothing can bring the daily counts back; Geofabrik still has the copies of 1 January |

The cache is the only place that holds a file this size for free, but GitHub may empty it. So the history
is treated as something that can be rebuilt: with no history, or one that has fallen so far behind that
Geofabrik no longer has the change files it needs, the run starts from the oldest full copy whose next
change file is still at hand, on the `data` branch or on Geofabrik. A copy of 1 January is kept for
good, so once the change files from then on are kept, the history can always be built again from it.

A history started again no longer holds the days before its start, so the page's counts are kept apart,
in `published/change_day.csv`. Each run replaces the counts of the change files its history covers and
keeps the older ones as they were.

dbt writes its tables into `models.duckdb`, not into the history: they are made again on every run, and
the cache only has to keep the history itself.

## How fast it is

| Step | Time on a laptop | Notes |
|---|---|---|
| Start from a full copy | 63 s | 51 million objects; was 12.6 minutes while osmium read versions in Python |
| One change file | 3 s (median), 20 s at most | 1.9 to 20.5 s over 73 files |
| Compare with a full copy | 68 s | Reads the copy again and joins 51 million objects |
| Build the dbt models and run their tests | 40 s | Cutting the provinces into pieces takes about 6 of them |
| A daily run with one new change file | 45 s | On 15 December 2026, with no check due |
| The weekly check, with the download | 128 s | The copy is deleted afterwards |
| Count a full copy of 1 January | 8 s (2014) to 41 s (December 2026) | With its checks, once downloaded; 18 to 335 MB |

DuckDB's OSM reader is fast but leaves out the version and the edit time. Reading those two object by
object in Python ran at about 90,000 objects a second, so osmium's C++ code now writes the copy out as
text (12 s, 4 GB, deleted afterwards) and DuckDB reads the first four fields of each line (8 s).

At change file 4999 the history file was 880 MB, for 47.8 million node versions, 5.0 million way
versions and 45,399 relation versions.

## Run it

```
python -m venv .venv
.venv/Scripts/python -m pip install -e . --group dev
.venv/Scripts/python -m maphist start 2026-10-01
.venv/Scripts/python -m maphist update
.venv/Scripts/python -m maphist check 2026-12-01
.venv/Scripts/python -m maphist build
.venv/Scripts/python -m maphist years      # after build; downloads 1.8 GB the first time
.venv/Scripts/python -m maphist export     # writes site/data.json; open site/ with any web server
.venv/Scripts/python -m pytest

.venv/Scripts/python -m maphist daily      # all of it, as the daily job runs it
```

## Licence

Code: MIT. Map data © OpenStreetMap contributors, available under the
[Open Database License](https://www.openstreetmap.org/copyright), through Geofabrik. The province outlines
drawn on the page are from [geoBoundaries](https://www.geoboundaries.org), CC BY 4.0: the 63 old provinces
merged into the 34 of today and simplified, with Hoàng Sa and Trường Sa drawn as points. Geofabrik's
extract of Vietnam does not include Hoàng Sa, so the page has no numbers there.
