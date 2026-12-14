-- The provinces cut along a grid into small pieces. A province outline has up to 24,000 corners, and
-- testing 1.5 million points against whole outlines took 229 seconds; against pieces of at most a few
-- thousand corners it takes 2.
--
-- The cutting is done twice, first into 1 degree squares and then into the final grid: cutting whole
-- outlines thousands of times took close to a minute.

{% set size = var('grid_degrees') %}
{% set per_degree = (1 / size) | round | int %}

with coarse_cell as (
    select x, y, st_makeenvelope(x, y, x + 1, y + 1) as box
    from range(100, 120) as columns (x), range(0, 26) as rows (y)
),

coarse as (
    select p.code, c.x, c.y, st_intersection(p.geom, c.box) as geom
    from {{ ref('province') }} as p
    inner join coarse_cell as c on st_intersects_extent(p.geom, c.box)
),

fine_cell as (
    select
        x,
        y,
        st_makeenvelope(
            x + i * {{ size }}, y + j * {{ size }}, x + (i + 1) * {{ size }}, y + (j + 1) * {{ size }}
        ) as box
    from coarse_cell, range(0, {{ per_degree }}) as across (i), range(0, {{ per_degree }}) as up (j)
)

select code, geom
from (
    select c.code, st_intersection(c.geom, f.box) as geom
    from coarse as c
    inner join fine_cell as f on f.x = c.x and f.y = c.y and st_intersects_extent(c.geom, f.box)
    where not st_isempty(c.geom)
)
where not st_isempty(geom)
