-- Every object with tags in the copy is counted once: none is lost or placed in two provinces.
{{ config(enabled=var('copy', '') != '') }}

with copy as (
    select count(*) as objects
    from st_readosm('{{ var("copy", "") }}')
    where kind in ('node', 'way', 'relation') and cardinality(tags) > 0
)

select copy.objects as in_copy, counted.objects as counted
from copy, (select sum(objects) as objects from {{ ref('copy_count') }}) as counted
where copy.objects <> counted.objects
