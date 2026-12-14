-- The 34 provinces of Vietnam, drawn from the map itself: the boundary relations with admin level 4 and
-- an ISO code starting with VN-, as they are after the last change file. Each relation lists the ways
-- of its outline; their nodes, in order, give lines, and the lines close into polygons.
--
-- OpenStreetMap draws coastal provinces out to sea, so their areas are larger than the official ones,
-- and a pier or an island counts for its province.

with boundary as (
    select
        id as relation_id,
        version,
        tags['ISO3166-2'] as code,
        regexp_replace(tags['name'], '^(Tỉnh|Thành phố) ', '') as name,
        members
    from {{ source('history', 'relation') }}
    where valid_to is null
        and tags['boundary'] = 'administrative'
        and tags['admin_level'] = '4'
        and tags['ISO3166-2'] like 'VN-%'
),

member as (
    select code, name, unnest(members, recursive := true)
    from boundary
),

line_node as (
    select m.code, w.id as way_id, unnest(w.refs) as node_id, unnest(range(len(w.refs))) as position
    from member as m
    inner join {{ source('history', 'way') }} as w on w.id = m.ref and w.valid_to is null
    where m.type = 'way' and m.role = 'outer'
),

line as (
    select
        l.code,
        l.way_id,
        st_makeline(list(st_point(n.lon::double, n.lat::double) order by l.position)) as geom
    from line_node as l
    inner join {{ source('history', 'node') }} as n on n.id = l.node_id and n.valid_to is null
    group by l.code, l.way_id
)

select
    b.code,
    b.name,
    b.relation_id,
    b.version,
    st_collectionextract(st_polygonize(list(l.geom)), 3) as geom
from boundary as b
inner join line as l using (code)
group by b.code, b.name, b.relation_id, b.version
