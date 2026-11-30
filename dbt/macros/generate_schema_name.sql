{# Use the schema names from dbt_project.yml as-is (STAGING, MARTS) instead of
   dbt's default of prefixing them with the target schema. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
