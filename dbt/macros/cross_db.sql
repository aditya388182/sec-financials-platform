{#- The only adapter-specific SQL in the project. Each macro has a DuckDB (default) and a Snowflake implementation,
    and each is exercised by models whose dbt tests run on DuckDB (and on Snowflake in Phase 7a). -#}

{#- A raw column whose name is a reserved word ("start", "end"). The pipeline writes lowercase names; DuckDB keeps
    them, Snowflake's COPY ... MATCH_BY_COLUMN_NAME loads into unquoted (upper-case) columns. -#}
{% macro raw_col(name) -%}
  {{ return(adapter.dispatch('raw_col', 'secfin')(name)) }}
{%- endmacro %}
{% macro default__raw_col(name) -%}"{{ name }}"{%- endmacro %}
{% macro snowflake__raw_col(name) -%}"{{ name | upper }}"{%- endmacro %}

{#- Build a DATE from integer year, month, day expressions. -#}
{% macro date_from_parts(y, m, d) -%}
  {{ return(adapter.dispatch('date_from_parts', 'secfin')(y, m, d)) }}
{%- endmacro %}
{% macro default__date_from_parts(y, m, d) -%}make_date(cast({{ y }} as integer), cast({{ m }} as integer), cast({{ d }} as integer)){%- endmacro %}
{% macro snowflake__date_from_parts(y, m, d) -%}date_from_parts({{ y }}, {{ m }}, {{ d }}){%- endmacro %}
