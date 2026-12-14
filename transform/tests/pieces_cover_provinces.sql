-- The pieces of a province must add up to the whole province, or some points would find no province.
select p.code, st_area(p.geom) as whole, sum(st_area(piece.geom)) as pieces
from {{ ref('province') }} as p
inner join {{ ref('province_piece') }} as piece using (code)
group by p.code, p.geom
having abs(sum(st_area(piece.geom)) - st_area(p.geom)) > 1e-9 * st_area(p.geom)
