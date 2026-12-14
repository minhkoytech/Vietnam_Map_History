-- Vietnam has had 34 provinces since 1 July 2025. Fewer means a boundary relation is broken or renamed.
select count(*) as provinces from {{ ref('province') }} having count(*) <> {{ var('provinces') }}
