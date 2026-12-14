-- What each change file said it did, against what the history shows it did. The file's <create> and
-- <modify> are versions that came in (added or changed here); its <delete> are objects that left.
with counted as (
    select sequence,
        count(*) filter (where what in ('added', 'changed')) as came_in,
        count(*) filter (where what = 'removed') as went_out
    from {{ ref('int_version_change') }}
    group by sequence
)
select a.sequence, a.created + a.modified as file_came_in, c.came_in, a.deleted as file_went_out, c.went_out
from {{ source('history', 'applied') }} as a
left join counted as c using (sequence)
where a.sequence > (select min(sequence) from {{ source('history', 'applied') }})
    and (coalesce(c.came_in, 0) <> a.created + a.modified or coalesce(c.went_out, 0) <> a.deleted)
