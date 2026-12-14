-- Every change to the map since the history started, with where it happened and what it was.
--
-- A node is placed at its position. A way is placed at its middle node as it was at that moment: after
-- the change file, or just before it for a way that left the copy. A relation has no single place.
--
-- province_code is a VN- code, 'outside' for a place beyond the 34 provinces (the copy of Vietnam keeps
-- whole ways and relations that cross the border), or null when there is no place.
--
-- day is the date, in UTC, up to which the change file runs: a file holds about the 24 hours before
-- 20:20 UTC, which is 03:20 the next morning in Vietnam.

with change as (
    select sequence, kind, id, version, previous_version, what, tags_changed, shape_changed, tags, lat, lon, refs,
        null::integer as moved_nodes
    from {{ ref('int_version_change') }}
    union all
    select sequence, 'way', id, version, version, 'reshaped', false, true, tags, null, null, refs, moved_nodes
    from {{ ref('int_reshaped_way') }}
),

seen as (
    select
        *,
        if(what = 'removed', sequence - 1, sequence) as seen_at,
        refs[len(refs) // 2 + 1] as middle_node
    from change
),

way_position as (
    select s.sequence, s.id, s.what, n.lat, n.lon
    from seen as s
    inner join {{ source('history', 'node') }} as n
        on n.id = s.middle_node
        and n.valid_from <= s.seen_at
        and coalesce(n.valid_to, s.seen_at + 1) > s.seen_at
    where s.kind = 'way'
),

positioned as (
    select
        s.* exclude (lat, lon),
        coalesce(s.lat, w.lat) as lat,
        coalesce(s.lon, w.lon) as lon
    from seen as s
    left join way_position as w on s.kind = 'way' and w.sequence = s.sequence and w.id = s.id and w.what = s.what
),

placed as (
    select p.*, piece.code
    from positioned as p
    left join {{ ref('province_piece') }} as piece
        on st_intersects(piece.geom, st_point(p.lon::double, p.lat::double))
    -- A point on the line between two pieces is in both; it goes to the first province code.
    qualify row_number() over (partition by p.sequence, p.kind, p.id, p.what order by piece.code) = 1
)

select
    a.data_until::date as day,
    p.sequence,
    p.kind,
    p.id,
    p.version,
    p.previous_version,
    p.what,
    {{ feature('p.kind', 'p.tags') }} as feature,
    p.tags_changed,
    p.shape_changed,
    p.moved_nodes,
    p.tags['name'] as name,
    p.lat,
    p.lon,
    case when p.lat is null then null else coalesce(p.code, 'outside') end as province_code
from placed as p
inner join {{ source('history', 'applied') }} as a on a.sequence = p.sequence
