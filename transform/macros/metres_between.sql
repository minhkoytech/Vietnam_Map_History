{#
  The distance in metres between two points on a sphere the size of the Earth (haversine). On 20,000
  roads in Vietnam it came out 0.17% longer than DuckDB's ST_Length_Spheroid, which follows the Earth's
  flattened shape: far less than the roads still missing from the map.
#}
{% macro metres_between(lat1, lon1, lat2, lon2) %}
2 * 6371008.8 * asin(sqrt(
    pow(sin(radians({{ lat2 }} - {{ lat1 }}) / 2), 2)
    + cos(radians({{ lat1 }})) * cos(radians({{ lat2 }})) * pow(sin(radians({{ lon2 }} - {{ lon1 }}) / 2), 2)
))
{% endmacro %}
