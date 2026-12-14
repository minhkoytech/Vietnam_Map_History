-- One row for each thing a change file did to an object:
--
--   added     a version came in and the object was not in the copy before
--   changed   a version came in and replaced the one before it
--   removed   the object left the copy
--
-- The full copy the history started from is not a change, so its rows are left out. For a changed
-- object, tags_changed and shape_changed say what is different from the version before: the shape is
-- the position of a node, the node list of a way, or the members of a relation.

{% set start %}(select min(sequence) from {{ source('history', 'applied') }}){% endset %}

with version as (
    select 'node' as kind, id, version, valid_from, valid_to, tags, lat, lon,
        null::bigint[] as refs, null::varchar as members
    from {{ source('history', 'node') }}
    where valid_from > {{ start }} or valid_to is not null
    union all
    select 'way', id, version, valid_from, valid_to, tags, null, null, refs, null
    from {{ source('history', 'way') }}
    where valid_from > {{ start }} or valid_to is not null
    union all
    select 'relation', id, version, valid_from, valid_to, tags, null, null, null, members::varchar
    from {{ source('history', 'relation') }}
    where valid_from > {{ start }} or valid_to is not null
),

came_in as (
    select * from version where valid_from > {{ start }}
),

went_out as (
    select * from version where valid_to is not null
)

select
    n.valid_from as sequence,
    n.kind,
    n.id,
    n.version,
    p.version as previous_version,
    if(p.id is null, 'added', 'changed') as what,
    p.id is not null and n.tags <> p.tags as tags_changed,
    p.id is not null and (
        n.lat is distinct from p.lat or n.lon is distinct from p.lon
        or n.refs is distinct from p.refs or n.members is distinct from p.members
    ) as shape_changed,
    n.tags,
    n.lat,
    n.lon,
    n.refs
from came_in as n
left join went_out as p on p.kind = n.kind and p.id = n.id and p.valid_to = n.valid_from

union all

select
    p.valid_to,
    p.kind,
    p.id,
    null,
    p.version,
    'removed',
    false,
    false,
    p.tags,
    p.lat,
    p.lon,
    p.refs
from went_out as p
anti join came_in as n on n.kind = p.kind and n.id = p.id and n.valid_from = p.valid_to
