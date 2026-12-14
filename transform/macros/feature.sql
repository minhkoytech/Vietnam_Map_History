{#
  What an object is on the map, from its tags. The first rule that fits wins, so a school drawn as a
  building outline is a place, and a footpath is a road.

    place       a shop, school, clinic, office, hotel, park and the like
    building    any other building
    road        a way with a highway tag: roads, streets, paths
    land_water  rivers, lakes, forests, fields, land use
    shape       no tags at all: a node that only shapes a way, or a way that is only part of a relation
    other       everything else: boundaries, routes, barriers, crossings, railways, place names
#}
{% macro feature(kind, tags) %}
case
    when {{ tags }}['amenity'] is not null or {{ tags }}['shop'] is not null
        or {{ tags }}['tourism'] is not null or {{ tags }}['office'] is not null
        or {{ tags }}['leisure'] is not null or {{ tags }}['healthcare'] is not null
        or {{ tags }}['craft'] is not null or {{ tags }}['historic'] is not null then 'place'
    when {{ tags }}['building'] is not null then 'building'
    when {{ kind }} = 'way' and {{ tags }}['highway'] is not null then 'road'
    when {{ tags }}['natural'] is not null or {{ tags }}['waterway'] is not null
        or {{ tags }}['landuse'] is not null or {{ tags }}['water'] is not null then 'land_water'
    when cardinality({{ tags }}) = 0 then 'shape'
    else 'other'
end
{% endmacro %}
