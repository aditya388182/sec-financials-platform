{# Use the configured schema name as-is (staging, intermediate, marts, seeds, snapshots), so the publisher
   and the API docs can name tables without a target prefix. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
