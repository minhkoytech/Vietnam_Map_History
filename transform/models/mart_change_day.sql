-- How many objects changed each day, by province, kind of feature and kind of change. Objects with no
-- tags are left out: they only give shape to others, and a way they redraw is counted as 'reshaped'.

select
    c.day,
    c.sequence,
    c.province_code,
    p.name as province,
    c.feature,
    c.what,
    count(*) as objects
from {{ ref('fct_change') }} as c
left join {{ ref('province') }} as p on p.code = c.province_code
where c.feature <> 'shape'
group by all
