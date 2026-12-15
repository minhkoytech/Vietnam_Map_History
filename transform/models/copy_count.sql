-- What one full copy of the map holds: how many objects of each kind are in each province, and how long
-- the roads are. Built only when a copy is given, by `python -m maphist years`, which keeps the result:
--
--     dbt build --select copy_count --vars "{copy: data/raw/snapshots/vietnam-140101.osm.pbf}"
--
-- Objects are placed as in fct_change: a node at its position, a way at its middle node, a relation
-- nowhere. Objects with no tags only give shape to others and are left out. A road's whole length counts
-- in the province of its middle node; most roads are a few hundred metres long.
--
-- Lengths are summed in whole centimetres, so the totals do not depend on the order the rows are added
-- in, and are the same on every machine.

{{ config(enabled=var('copy', '') != '') }}

{% set copy = var('copy', '') %}

with position as (
    select id, lat, lon from st_readosm('{{ copy }}') where kind = 'node'
),

object as (
    select kind::varchar as kind, id, refs, lat, lon, {{ feature('kind', 'tags') }} as feature
    from st_readosm('{{ copy }}')
    where kind in ('node', 'way', 'relation') and cardinality(tags) > 0
),

road_node as (
    select id, unnest(refs) as node_id, unnest(range(len(refs))) as step
    from object
    where feature = 'road'
),

road as (
    select id, sum(centimetres) as centimetres
    from (
        select
            r.id,
            round(100 * {{ metres_between('lag(p.lat) over w', 'lag(p.lon) over w', 'p.lat', 'p.lon') }})::bigint
                as centimetres
        from road_node as r
        -- A node the copy does not have leaves a gap, which is not counted.
        left join position as p on p.id = r.node_id
        window w as (partition by r.id order by r.step)
    )
    group by id
),

positioned as (
    select
        o.kind,
        o.id,
        o.feature,
        coalesce(o.lat, p.lat) as lat,
        coalesce(o.lon, p.lon) as lon
    from object as o
    left join position as p on o.kind = 'way' and p.id = o.refs[len(o.refs) // 2 + 1]
),

placed as (
    select o.*, piece.code
    from positioned as o
    left join {{ ref('province_piece') }} as piece
        on st_intersects(piece.geom, st_point(o.lon, o.lat))
    -- A point on the line between two pieces is in both; it goes to the first province code.
    qualify row_number() over (partition by o.kind, o.id order by piece.code) = 1
)

select
    case when o.lat is null then null else coalesce(o.code, 'outside') end as province_code,
    o.feature,
    count(*) as objects,
    case when o.feature = 'road' then coalesce(round(sum(r.centimetres) / 100)::bigint, 0) end as road_metres
from placed as o
left join road as r on o.kind = 'way' and r.id = o.id
group by 1, 2
