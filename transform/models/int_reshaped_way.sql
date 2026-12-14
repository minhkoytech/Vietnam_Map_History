-- Ways whose shape changed without a new version of their own: a node they pass through moved. A way
-- stores only the ids of its nodes, so moving a node redraws every way that uses it, and the change file
-- lists only the node.
--
-- A way that has a new version in the same change file, or leaves the copy in it, is already counted in
-- int_version_change and is left out here.

with moved as (
    select sequence, id as node_id
    from {{ ref('int_version_change') }}
    where kind = 'node' and what = 'changed' and shape_changed
),

way_node as (
    select id as way_id, version, valid_from, valid_to, tags, refs, unnest(refs) as node_id
    from {{ source('history', 'way') }}
)

select
    m.sequence,
    w.way_id as id,
    any_value(w.version) as version,
    count(distinct m.node_id) as moved_nodes,
    any_value(w.tags) as tags,
    any_value(w.refs) as refs
from moved as m
inner join way_node as w
    on w.node_id = m.node_id
    and w.valid_from < m.sequence
    and coalesce(w.valid_to, m.sequence + 1) > m.sequence
group by m.sequence, w.way_id
