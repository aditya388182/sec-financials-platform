{#- The only adapter-specific SQL in the project. Each macro has a DuckDB (default) implementation and, where the
    dialect differs, a Snowflake and a BigQuery one. dbt tests run them on DuckDB; the other branches are only
    proven once `make snowflake` / `make bigquery` have run. -#}

{#- A raw column whose name is a reserved word ("start", "end"). The pipeline writes lowercase names; DuckDB keeps
    them, Snowflake's COPY ... MATCH_BY_COLUMN_NAME loads into unquoted (upper-case) columns. -#}
{% macro raw_col(name) -%}
  {{ return(adapter.dispatch('raw_col', 'secfin')(name)) }}
{%- endmacro %}
{% macro default__raw_col(name) -%}"{{ name }}"{%- endmacro %}
{% macro snowflake__raw_col(name) -%}"{{ name | upper }}"{%- endmacro %}
{% macro bigquery__raw_col(name) -%}`{{ name }}`{%- endmacro %}

{#- Build a DATE from integer year, month, day expressions. -#}
{% macro date_from_parts(y, m, d) -%}
  {{ return(adapter.dispatch('date_from_parts', 'secfin')(y, m, d)) }}
{%- endmacro %}
{% macro default__date_from_parts(y, m, d) -%}make_date(cast({{ y }} as integer), cast({{ m }} as integer), cast({{ d }} as integer)){%- endmacro %}
{% macro snowflake__date_from_parts(y, m, d) -%}date_from_parts({{ y }}, {{ m }}, {{ d }}){%- endmacro %}
{% macro bigquery__date_from_parts(y, m, d) -%}date(cast({{ y }} as int64), cast({{ m }} as int64), cast({{ d }} as int64)){%- endmacro %}

{#- date +/- n days. dbt.dateadd returns a DATETIME on BigQuery, which does not compare with a DATE. -#}
{% macro add_days(n, date_expr) -%}
  {{ return(adapter.dispatch('add_days', 'secfin')(n, date_expr)) }}
{%- endmacro %}
{% macro default__add_days(n, date_expr) -%}{{ dbt.dateadd('day', n, date_expr) }}{%- endmacro %}
{% macro bigquery__add_days(n, date_expr) -%}date_add({{ date_expr }}, interval {{ n }} day){%- endmacro %}

{#- Exact decimal with s decimal places. BigQuery's CAST takes no precision or scale, so round, then NUMERIC. -#}
{% macro to_decimal(expr, p, s) -%}
  {{ return(adapter.dispatch('to_decimal', 'secfin')(expr, p, s)) }}
{%- endmacro %}
{% macro default__to_decimal(expr, p, s) -%}cast({{ expr }} as decimal({{ p }}, {{ s }})){%- endmacro %}
{% macro bigquery__to_decimal(expr, p, s) -%}cast(round({{ expr }}, {{ s }}) as numeric){%- endmacro %}

{#- 64-bit float. Ratios (margins, growth) divide in float64 on every warehouse so the rounded results agree;
    financial values themselves stay exact decimals. -#}
{% macro double_type() -%}
  {{ return(adapter.dispatch('double_type', 'secfin')()) }}
{%- endmacro %}
{% macro default__double_type() -%}double{%- endmacro %}
{% macro snowflake__double_type() -%}float{%- endmacro %}
{% macro bigquery__double_type() -%}float64{%- endmacro %}

{#- numerator / denominator rounded to 6 places; null when the denominator is zero. -#}
{% macro ratio(num, den) -%}
{{ to_decimal('round(cast(' ~ num ~ ' as ' ~ double_type() ~ ') / nullif(cast(' ~ den ~ ' as ' ~ double_type() ~ '), 0), 6)', 18, 6) }}
{%- endmacro %}
