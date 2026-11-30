{# A small stand-in for dbt_utils.unique_combination_of_columns, so the project has no
   package dependencies. Fails when any combination of the given columns appears twice. #}
{% test unique_combination(model, columns) %}
select {{ columns | join(', ') }}, count(*) as row_count
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}
